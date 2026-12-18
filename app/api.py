"""API local de A1: uvicorn app.api:app --host 127.0.0.1 --port 8002.
Un worker por base SQLite; los trabajos se recuperan como interrumpidos al arrancar.
"""
import json
import logging
import os
from contextlib import asynccontextmanager
from threading import RLock
from uuid import UUID
from pydantic import ValidationError
from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from app.Services.proyectos import Repositorio, ServicioProyectos, Conflicto
from app.Schemas.esquema_analisis import GuardarProyecto
from app.Schemas.esquema_web import Formulario, GuardarEntrada, AnalizarEntrada, ConfirmarEntrada, RespuestaProyecto
from app.api_estimacion import crear_router_estimacion
from app.api_documentos import router as router_documentos
from app.api_factores import router as router_factores

DEFAULT_CORS_ORIGINS = ",".join([
    "http://127.0.0.1:5175",
    "http://localhost:5175",
    "http://127.0.0.1:4175",
    "http://localhost:4175",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
])


log = logging.getLogger('orquestador.api')
consola = logging.getLogger('uvicorn.error')
def fabrica():
    from app.Services.servicio_ollama import ServicioOllama
    from app.Agents.agente_analisis import AgenteAnalisis
    proveedor = ServicioOllama()
    return proveedor, AgenteAnalisis(proveedor)

def crear_app(servicio=None, servicio_estimacion=None):
    servicio = servicio or ServicioProyectos(Repositorio(os.getenv('A1_DATABASE') or None), fabrica)
    repo = servicio.repo
    mutex = RLock()
    with repo.conectar() as db:
        db.execute('CREATE TABLE IF NOT EXISTS trabajos_a1 (proyecto TEXT PRIMARY KEY, solicitud TEXT NOT NULL, estado TEXT NOT NULL, error TEXT)')

    @asynccontextmanager
    async def lifespan(app):
        with repo.conectar() as db:
            db.execute("UPDATE trabajos_a1 SET estado='error', error='El servidor se reinició. Puedes reanudar el análisis.' WHERE estado='en_curso'")
        try:
            # Calentamiento: carga el modelo antes de la primera petición real.
            await asyncio.to_thread(calentar_modelo)
        except Exception:
            consola.warning("No se pudo calentar el modelo; se cargará en la primera petición.")
        yield

    app = FastAPI(title='Orquestador de estimaciones', version='2.0', lifespan=lifespan)
    app.include_router(crear_router_estimacion(servicio_estimacion))
    app.include_router(router_documentos)
    app.include_router(router_factores)

    origins = [
        o.strip()
        for o in os.getenv("A1_CORS_ORIGINS", DEFAULT_CORS_ORIGINS).split(",")
        if o.strip()
    ]

    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "PUT", "POST", "OPTIONS"],
        allow_headers=["*"],
    )

    @app.get('/api/health', tags=['Sistema'])
    def salud():
        return {'status': 'ok'}

    @app.exception_handler(Conflicto)
    async def conflicto(request, error):
        return JSONResponse(status_code=409, content={'detail':str(error)})

    @app.exception_handler(KeyError)
    async def no_encontrado(request, error):
        return JSONResponse(status_code=404, content={'detail':'Proyecto no encontrado'})

    @app.exception_handler(RequestValidationError)
    async def invalido(request, error):
        # No devuelve input ni contexto: pueden contener información sensible.
        return JSONResponse(status_code=422, content={'detail':'Revisa los campos enviados.', 'campos':['.'.join(map(str,e['loc'])) for e in error.errors()]})

    def trabajo(id):
        with repo.conectar() as db:
            fila = db.execute('SELECT solicitud,estado,error FROM trabajos_a1 WHERE proyecto=?',(str(id),)).fetchone()
        return dict(zip(('solicitud_id','estado','error'), fila)) if fila else None

    def libre(id):
        t = trabajo(id)
        if t and t['estado']=='en_curso':
            raise Conflicto('Ya hay un análisis en curso para este proyecto.')

    def respuesta(id):
        return RespuestaProyecto(proyecto_id=id, sesion_id=id, proyecto=repo.leer(id), trabajo=trabajo(id))

    @app.get('/api/a1/projects/{id}', response_model=RespuestaProyecto, tags=['A1 - Proyectos (Legacy)'])
    def obtener(id: UUID):
        return respuesta(id)

    @app.put('/api/a1/projects/{id}', response_model=RespuestaProyecto, tags=['A1 - Proyectos (Legacy)'])
    def guardar(id: UUID, entrada: GuardarEntrada):
        with mutex:
            libre(id)
            try:
                p = repo.leer(id)
            except KeyError:
                if entrada.revision is not None:
                    raise
                p = repo.crear(id)
            datos = entrada.formulario.datos()
            # PUT reintentado después de perder la respuesta: misma identidad y contenido.
            if p.datos == datos:
                if entrada.revision is not None and entrada.revision != p.revision:
                    raise Conflicto('La revisión cambió. Recupera el proyecto antes de guardar.')
                return respuesta(id)
            if entrada.revision is not None and entrada.revision != p.revision:
                raise Conflicto('La revisión cambió. Recupera el proyecto antes de guardar.')
            if entrada.revision is None and p.revision:
                raise Conflicto('El proyecto ya existe. Recupera su revisión.')
            servicio.guardar(id, GuardarProyecto(revision=p.revision, datos=datos, ficha=p.ficha))
            return respuesta(id)

    def ejecutar(id, revision, reiniciar):
        try:
            proyecto = servicio.analizar(id, revision, reiniciar=reiniciar)
        except Exception as error:
            # Registra clase e identidad; nunca prompts, credenciales ni texto del proveedor.
            log.error('Fallo A1 proyecto=%s tipo=%s', id, type(error).__name__)
            with repo.conectar() as db:
                db.execute("UPDATE trabajos_a1 SET estado='error',error=? WHERE proyecto=?", ('No se pudo completar el análisis. Verifica Ollama y reanuda; se conservaron los bloques guardados.', str(id)))
        else:
            with repo.conectar() as db:
                db.execute("UPDATE trabajos_a1 SET estado='completo',error=NULL WHERE proyecto=?", (str(id),))
            consola.info('[Analista A1 %s] JSON final\n%s', id, proyecto.ficha.model_dump_json(indent=2))

    @app.post('/api/a1/projects/{id}/analyze', response_model=RespuestaProyecto, status_code=202, tags=['A1 - Proyectos (Legacy)'])
    def analizar(id: UUID, entrada: AnalizarEntrada, background: BackgroundTasks):
        with mutex:
            t = trabajo(id)
            if t and t['solicitud_id']==str(entrada.solicitud_id):
                return respuesta(id)
            libre(id)
            p = servicio.vigente(id, entrada.revision)
            try:
                contexto = json.loads(p.datos.contexto_formulario)
                Formulario.model_validate({**contexto, 'nombre':p.datos.nombre,
                    'descripcion':p.datos.descripcion, 'objetivo':p.datos.objetivo,
                    'necesidades':p.datos.necesidades, 'dentro_alcance':p.datos.dentro_alcance,
                    'fuera_alcance':p.datos.fuera_alcance})
            except (ValidationError, ValueError, TypeError):
                raise HTTPException(422, 'Completa y guarda el formulario web antes de analizar.') from None
            if p.ficha and not p.analisis_parcial and not entrada.reiniciar:
                raise Conflicto('Confirma explícitamente la regeneración de resultados.')
            p.revision_humana, p.confirmado_utc = 'pendiente', None
            p = repo.escribir(p, p.revision)
            with repo.conectar() as db:
                db.execute('INSERT OR REPLACE INTO trabajos_a1 VALUES (?, ?, ?, NULL)', (str(id), str(entrada.solicitud_id), 'en_curso'))
            background.add_task(ejecutar, id, p.revision, entrada.reiniciar)
            return respuesta(id)

    @app.post('/api/a1/projects/{id}/confirm', response_model=RespuestaProyecto, tags=['A1 - Proyectos (Legacy)'])
    def confirmar(id: UUID, entrada: ConfirmarEntrada):
        with mutex:
            libre(id)
            p = servicio.vigente(id, entrada.revision)
            if not p.ficha or p.analisis_parcial or p.datos != p.datos_analizados:
                raise HTTPException(422, 'Completa o actualiza el análisis antes de confirmar.')
            try:
                p = servicio.guardar(id, GuardarProyecto(revision=p.revision, datos=p.datos, ficha=entrada.ficha))
                servicio.confirmar(id, p.revision)
            except ValueError as error:
                raise HTTPException(422, str(error)) from None
            return respuesta(id)

    @app.get('/api/a1/projects/{id}/handoff', tags=['A1 - Proyectos (Legacy)'])
    def entregar(id: UUID):
        with mutex:
            libre(id)
            try:
                resultado = servicio.entregar_a2(id)
            except ValueError:
                raise HTTPException(409, 'Confirma el análisis antes de continuar.') from None
            return {**resultado, 'proyecto_id':str(id), 'sesion_id':str(id)}

    return app

app = crear_app()
