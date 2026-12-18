import logging
import sqlite3
import time
from datetime import datetime, timezone
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4, UUID
from app.Schemas.esquema_analisis import Proyecto, DatosProyecto, EntradaAnalisis
from app.Graphs.grafo_analisis import crear_grafo_analisis

log = logging.getLogger(__name__)

def ahora(): return datetime.now(timezone.utc).isoformat()
class Conflicto(ValueError): pass
class Repositorio:
    def __init__(self, archivo=None):
        self.archivo = Path(archivo) if archivo else Path(__file__).resolve().parents[2] / 'salidas' / 'proyectos.sqlite3'
        self.archivo.parent.mkdir(parents=True, exist_ok=True)
        with self.conectar() as db:
            db.execute('CREATE TABLE IF NOT EXISTS proyectos (id TEXT PRIMARY KEY, revision INTEGER NOT NULL, documento TEXT NOT NULL)')
    @contextmanager
    def conectar(self):
        db = sqlite3.connect(self.archivo, timeout=15)
        try:
            with db:
                yield db
        finally:
            db.close()
    def listar(self):
        with self.conectar() as db:
            return [Proyecto.model_validate_json(r[0]) for r in db.execute('SELECT documento FROM proyectos ORDER BY rowid DESC')]
    def crear(self, identificador=None):
        proyecto = Proyecto(id=UUID(str(identificador)) if identificador else uuid4(), actualizado_utc=ahora())
        with self.conectar() as db:
            db.execute('INSERT INTO proyectos VALUES (?, ?, ?)', (str(proyecto.id), 0, proyecto.model_dump_json()))
        return proyecto
    def leer(self, identificador):
        identificador = str(UUID(str(identificador)))
        with self.conectar() as db:
            fila = db.execute('SELECT documento FROM proyectos WHERE id=?', (identificador,)).fetchone()
        if fila is None: raise KeyError('Proyecto no encontrado')
        return Proyecto.model_validate_json(fila[0])
    def escribir(self, proyecto, revision):
        proyecto = proyecto.model_copy(deep=True)
        proyecto.revision = revision + 1
        proyecto.actualizado_utc = ahora()
        with self.conectar() as db:
            cursor = db.execute('UPDATE proyectos SET revision=?, documento=? WHERE id=? AND revision=?',
                                (proyecto.revision, proyecto.model_dump_json(), str(proyecto.id), revision))
            if cursor.rowcount != 1: raise Conflicto('El proyecto cambió en otra sesión. Recarga antes de guardar.')
        return proyecto
class ServicioProyectos:
    def __init__(self, repositorio, fabrica_agente):
        self.repo, self.fabrica = repositorio, fabrica_agente
    def vigente(self, identificador, revision):
        proyecto = self.repo.leer(identificador)
        if proyecto.revision != revision: raise Conflicto('El proyecto cambió. Recarga antes de continuar.')
        return proyecto
    def guardar(self, identificador, entrada):
        proyecto = self.vigente(identificador, entrada.revision)
        if proyecto.datos != entrada.datos or proyecto.ficha != entrada.ficha:
            proyecto.revision_humana = 'pendiente'
            proyecto.confirmado_utc = None
        if entrada.ficha:
            for nombre, prefijo in [('requisitos_funcionales', 'RF'), ('requisitos_no_funcionales', 'RNF'), ('sugerencias', 'SUG'), ('informacion_pendiente', 'INF'), ('contradicciones', 'CON'), ('supuestos', 'SUP')]:
                elementos = getattr(entrada.ficha, nombre)
                anteriores = getattr(proyecto.ficha, nombre) if proyecto.ficha else []
                maximo = max([int(e.id.split('-')[-1]) for e in elementos + anteriores if e.id.startswith(prefijo+'-') and e.id.split('-')[-1].isdigit()] or [0])
                vistos, ids, unicos = set(), set(), []
                for e in elementos:
                    clave = ' '.join(e.descripcion.casefold().split())
                    if clave in vistos: continue
                    vistos.add(clave)
                    if not e.id:
                        maximo += 1
                        e.id = f'{prefijo}-{maximo:03d}'
                    if not e.id.startswith(prefijo+'-') or not e.id.split('-')[-1].isdigit() or e.id in ids:
                        raise ValueError('Identificadores de ficha inválidos o repetidos')
                    ids.add(e.id)
                    unicos.append(e)
                setattr(entrada.ficha, nombre, unicos)
        proyecto.datos, proyecto.ficha = entrada.datos, entrada.ficha
        return self.repo.escribir(proyecto, entrada.revision)
    def analizar(self, identificador, revision, progreso=None, reiniciar=False):
        from app.Schemas.esquema_analisis import FichaProyecto, BLOQUES
        proyecto = self.vigente(identificador, revision)
        if not proyecto.datos.completo():
            raise ValueError('Completa los campos obligatorios antes de analizar')
        reanudar = (not reiniciar and proyecto.analisis_parcial and
                    proyecto.datos == proyecto.datos_analizados and proyecto.ficha is not None)
        if not reanudar and proyecto.ficha and not proyecto.analisis_parcial:
            proyecto.ficha_anterior = proyecto.ficha.model_copy(deep=True)
        completados = list(proyecto.bloques_completados) if reanudar else []
        estado = {'proyecto': proyecto.datos.model_dump(),
                  'ficha_previa': (proyecto.ficha_anterior or proyecto.ficha).model_dump() if proyecto.ficha else None,
                  'bloques_completados': completados}
        if reanudar: estado['ficha'] = proyecto.ficha.model_dump()
        inicio_analisis = time.perf_counter()
        proveedor, agente = self.fabrica()
        try:
            for evento in crear_grafo_analisis(agente).stream(estado, stream_mode='updates'):
                for nombre, resultado in evento.items():
                    if not resultado: continue
                    proyecto.ficha = FichaProyecto.model_validate(resultado['ficha'])
                    proyecto.bloques_completados = resultado['bloques_completados']
                    proyecto.analisis_parcial = len(proyecto.bloques_completados) < len(BLOQUES)
                    proyecto.datos_analizados = proyecto.datos.model_copy(deep=True)
                    proyecto.revision_humana, proyecto.confirmado_utc = 'pendiente', None
                    proyecto = self.repo.escribir(proyecto, proyecto.revision)
                    if progreso: progreso(nombre, proyecto.model_copy(deep=True))
        finally:
            proveedor.cerrar()
            log.info(f'Tiempo total del análisis (esta ejecución): {time.perf_counter()-inicio_analisis:.2f} s.')
        return proyecto
    def confirmar(self, identificador, revision):
        proyecto = self.vigente(identificador, revision)
        if not proyecto.ficha: raise ValueError('Genera el análisis antes de confirmarlo')
        if proyecto.analisis_parcial:
            raise ValueError('El análisis está incompleto. Usa Analizar proyecto con IA para continuar los bloques pendientes.')
        if proyecto.datos != proyecto.datos_analizados:
            raise ValueError('La información cambió. Regenera el análisis antes de confirmar.')
        proyecto.revision_humana = 'confirmada'
        proyecto.confirmado_utc = ahora()
        return self.repo.escribir(proyecto, revision)
    def entregar_a2(self, identificador):
        proyecto = self.repo.leer(identificador)
        if proyecto.revision_humana != 'confirmada': raise ValueError('Se requiere revisión humana explícita')
        return {'agente_origen': 'A1', 'agente_destino': 'A2', 'puede_continuar': True,
                'advertencia': 'La confirmación humana no resuelve pendientes ni confirma automáticamente elementos.',
                'proyecto': proyecto.model_dump(mode='json')}
