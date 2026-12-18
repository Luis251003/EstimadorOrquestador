import json
import logging
import time
from ollama import Client
from app.Services.cliente_ollama import solicitar_json
from app.Config.configuracion import obtener_host, obtener_modelo, obtener_timeout_segundos, obtener_contexto_tokens
from app.Prompts.prompt_analisis import PROMPT_BASE, PROMPTS_BLOQUE
from app.Schemas.esquema_analisis import BLOQUES, ficha_vacia

log = logging.getLogger(__name__)

class ServicioOllama:
    def __init__(self):
        self.modelo = obtener_modelo()
        self.contexto = obtener_contexto_tokens()
        self.timeout = obtener_timeout_segundos()
        self.cliente = Client(host=obtener_host(), timeout=self.timeout)

    def analizar_bloque(self, entrada, nombre, ficha, correccion=None):
        inicio = time.perf_counter()
        modelo = dict(BLOQUES)[nombre]
        esquema = modelo.model_json_schema()
        datos = {'proyecto': entrada.proyecto.model_dump()}
        # La primera llamada no necesita arrastrar la ficha anterior completa.
        # Los bloques posteriores reciben solo el análisis de esta ejecución.
        if nombre != 'requisitos':
            campos = ('requisitos_funcionales','requisitos_no_funcionales') if nombre == 'tecnico' else (
                'requisitos_funcionales','requisitos_no_funcionales','tecnologias','integraciones','infraestructura','restricciones')
            datos['analisis_generado_no_confirmado'] = {
                campo: [{k: v for k,v in e.model_dump().items() if k in ('nombre','categoria','descripcion','actor','origen','estado')}
                        for e in getattr(ficha,campo)] for campo in campos if getattr(ficha,campo)}
        if correccion is not None:
            datos['correccion_dirigida'] = correccion
        parametros = dict(
            model=self.modelo,
            messages=[
                {'role': 'system', 'content': PROMPT_BASE + '\n' + PROMPTS_BLOQUE[nombre]},
                {'role': 'user', 'content': json.dumps(datos, ensure_ascii=False, separators=(',', ':'))},
            ],
            format=esquema, think=False, stream=False, keep_alive='10m',
            options={'temperature': 0, 'num_ctx': self.contexto},
        )
        preparado = time.perf_counter()
        contenido = solicitar_json(self.cliente, parametros, self.timeout)
        recibido = time.perf_counter()
        resultado = modelo.model_validate_json(contenido)
        log.info(f'Métricas {nombre}: preparación={preparado-inicio:.3f}s | solicitud/lectura={recibido-preparado:.3f}s | validación JSON={time.perf_counter()-recibido:.3f}s')
        return resultado

    def corregir_bloque(self, entrada, nombre, ficha, bloque, problemas):
        return self.analizar_bloque(entrada, nombre, ficha, correccion={
            'incidencias': problemas,
            'borrador_no_confirmado': bloque.model_dump(),
            'instruccion': 'Devuelve el bloque COMPLETO corregido. Conserva capacidades válidas; '
                           'recupera fuentes y actores del original. Revisa equivalencias semánticas, '
                           'exclusiones y cobertura. Si no hay evidencia suficiente registra la duda '
                           'sin inventar datos ni cambiar hechos explícitos por propuestas.'})

    def analizar_requisitos(self, entrada):
        """Compatibilidad para consumidores que requieren la ficha completa."""
        from app.Schemas.esquema_analisis import FichaProyecto
        ficha = ficha_vacia()
        for nombre, _ in BLOQUES:
            bloque = self.analizar_bloque(entrada, nombre, ficha)
            ficha = FichaProyecto.model_validate({**ficha.model_dump(), **bloque.model_dump()})
        return ficha

    def cerrar(self):
        self.cliente._client.close()
