import logging
import time
from typing import Protocol
from httpx import RequestError
from ollama import ResponseError
from app.Schemas.esquema_analisis import EntradaAnalisis, EstadoAnalisis, FichaProyecto
from app.Agents.validacion_analisis import normalizar, validar, asignar_ids, detectar_problemas, pendiente, validar_final, recuperar_capacidades_explicitas
from app.Config.configuracion import obtener_max_correcciones

class ServicioAnalisis(Protocol):
    def analizar_bloque(self, entrada, nombre, ficha): ...

log = logging.getLogger(__name__)

def preparar_ficha(ficha, entrada):
    return asignar_ids(validar(ficha, entrada), entrada.ficha_previa)

class AgenteAnalisis:
    def __init__(self, servicio: ServicioAnalisis): self.servicio = servicio

    def ejecutar_bloque(self, entrada, nombre, ficha):
        from app.Schemas.esquema_analisis import BLOQUES
        if not entrada.proyecto.completo():
            raise ValueError('Completa los campos obligatorios antes de analizar')
        inicio = time.perf_counter()
        modelo = dict(BLOQUES)[nombre]
        bloque = modelo.model_validate(self.servicio.analizar_bloque(entrada, nombre, ficha).model_dump())
        tiempo_servicio = time.perf_counter()-inicio
        # La identidad de la salida IA no es confiable; se recupera desde la ficha previa.
        for campo in modelo.model_fields:
            valor = getattr(bloque, campo)
            if isinstance(valor, list):
                for elemento in valor:
                    if hasattr(elemento, 'id'): elemento.id = ''
        def combinar(bloque):
            combinada = FichaProyecto.model_validate({**ficha.model_dump(), **bloque.model_dump()})
            if nombre == 'incertidumbre':
                combinada.informacion_pendiente.extend(ficha.informacion_pendiente)
            return validar(combinada, entrada)
        combinada = combinar(bloque)
        problemas = detectar_problemas(combinada, entrada, nombre)
        correcciones = 0
        corregir = getattr(self.servicio, 'corregir_bloque', None)
        while problemas and callable(corregir) and correcciones < obtener_max_correcciones():
            correcciones += 1
            try:
                inicio_correccion = time.perf_counter()
                corregido = modelo.model_validate(corregir(entrada, nombre, ficha, bloque, problemas).model_dump())
            except (ValueError, RequestError, ResponseError) as error:
                problemas.append('Corrección no completada: ' + str(error))
                break
            tiempo_servicio += time.perf_counter()-inicio_correccion
            bloque = corregido
            for campo in modelo.model_fields:
                valor = getattr(bloque, campo)
                if isinstance(valor, list):
                    for elemento in valor:
                        if hasattr(elemento, 'id'): elemento.id = ''
            combinada = combinar(bloque)
            problemas = detectar_problemas(combinada, entrada, nombre)
        if nombre == 'requisitos':
            combinada = recuperar_capacidades_explicitas(combinada, entrada)
        combinada = preparar_ficha(combinada, entrada)
        for problema in problemas:
            pendiente(combinada, 'Revisión de ' + nombre, problema)
        combinada = asignar_ids(combinada, entrada.ficha_previa)
        log.info(f'Bloque {nombre}: {time.perf_counter()-inicio:.2f} s totales | '
              f'{1+correcciones} intentos ({correcciones} correcciones).')
        log.info(f'Procesamiento local {nombre} (validación semántica e integración): {time.perf_counter()-inicio-tiempo_servicio:.3f} s')
        return combinada

    def finalizar(self, ficha, entrada):
        ficha = asignar_ids(validar_final(ficha, entrada), entrada.ficha_previa)
        from datetime import date
        c = ficha.caracteristicas
        original = ' '.join(entrada.proyecto.model_dump().values())
        try:
            if c.fecha_objetivo:
                date.fromisoformat(c.fecha_objetivo)
                if not c.evidencia_fecha.strip() or c.evidencia_fecha not in original or c.fecha_objetivo not in c.evidencia_fecha:
                    raise ValueError('Fecha sin evidencia')
        except ValueError:
            c.fecha_objetivo, c.evidencia_fecha = None, ''
        import re
        cantidades = re.findall(r'(?<![\w.])\d+(?:[.,]\d+)?(?![\w.])', c.evidencia_presupuesto)
        importe_citado = any(float(n.replace(',', '.')) == c.presupuesto for n in cantidades)
        if c.presupuesto is not None and (not c.moneda or c.moneda not in c.evidencia_presupuesto or not importe_citado or not c.evidencia_presupuesto.strip() or c.evidencia_presupuesto not in original):
            c.presupuesto, c.moneda, c.evidencia_presupuesto = None, None, ''
        exclusiones = normalizar(entrada.proyecto.fuera_alcance)
        plataformas = {'Web':r'\b(?:web|navegador)\b', 'App móvil nativa':r'\b(?:movil|moviles|android|ios)\b', 'Escritorio':r'\bescritorio\b', 'API / Microservicios':r'\b(?:apis?|microservicios)\b'}
        for plataforma, patron in plataformas.items():
            # A partial exclusion (e.g. external APIs) does not exclude the whole platform.
            exclusion_total = re.search(patron, exclusiones) and not re.search(r'\b(?:extern|tercer|solo|excepto|unicamente)', exclusiones)
            if plataforma in c.plataformas and exclusion_total:
                c.plataformas.remove(plataforma)
                pendiente(ficha, 'Plataformas', f'Se descartó {plataforma} por estar expresamente fuera del alcance.')
        if c.migracion is not None and not re.search(r'\b(?:migra\w*|importa\w*|traslad\w*|transfer\w*)', normalizar(original)):
            c.migracion = None
            c.descripcion_migracion = 'Pendiente de confirmar si se trasladarán datos de un sistema o fuente existente.'
        return asignar_ids(ficha, entrada.ficha_previa)

    def ejecutar(self, entrada: EntradaAnalisis) -> EstadoAnalisis:
        from app.Schemas.esquema_analisis import BLOQUES, ficha_vacia
        inicio = time.perf_counter()
        ficha = ficha_vacia()
        try:
            for nombre, _ in BLOQUES:
                ficha = self.ejecutar_bloque(entrada, nombre, ficha)
            return EstadoAnalisis(ficha=self.finalizar(ficha,entrada))
        finally:
            log.info(f'Tiempo total del análisis: {time.perf_counter()-inicio:.2f} s.')
