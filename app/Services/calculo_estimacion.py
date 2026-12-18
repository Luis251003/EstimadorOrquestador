"""Cálculos deterministas, independientes de consola, HTTP y persistencia."""
import unicodedata
from decimal import Decimal

def normalizar(texto):
    texto = ''.join(c for c in unicodedata.normalize('NFKD', texto.casefold()) if not unicodedata.combining(c))
    return ' '.join(texto.split())


def calcular(generacion, reglas):
    filas, vistos, avisos = [], set(), []
    for req in generacion.requerimientos:
        identidad = (normalizar(req.nombre), normalizar(req.descripcion))
        if identidad in vistos:
            avisos.append('Se omitió un duplicado textual: ' + req.nombre)
            continue
        vistos.add(identidad)
        codigo = f'REQ-{len(filas)+1:03d}'
        tamano = reglas.tamanos[req.codigo][req.funcional]
        filas.append({'Código de requerimiento': codigo, 'Nombre': req.nombre,
            'Descripción': req.descripcion, 'Complejidad de código': req.codigo,
            'Complejidad del requerimiento': req.funcional, 'Usabilidad': req.usabilidad, 'Tamaño': tamano,
            **({'Necesidad de origen': req.necesidad_origen} if req.necesidad_origen is not None else {}),
            **({'Plataforma': req.plataforma} if req.plataforma else {}),
            **({'Tecnologías': req.tecnologias} if req.tecnologias else {})})
    resumen = {'Total de requerimientos identificados': len(filas)}
    return actualizar_calculos({'Requerimientos': filas, 'Resumen del análisis': resumen}, reglas), avisos


def actualizar_calculos(resultado, reglas):
    """Calcula las horas con la misma productividad a partir de los tamaños."""
    total = 0
    for req in resultado['Requerimientos']:
        tamano = req['Usabilidad'] * req['Tamaño']
        req['Tamaño total'] = tamano
        req['Esfuerzo programado (horas)'] = float(Decimal(tamano) / reglas.productividad_uniforme)
        total += tamano
    resumen = resultado['Resumen del análisis']
    resumen['Tamaño total'] = total
    resumen['Esfuerzo total de programación'] = float(Decimal(total) / reglas.productividad_uniforme)
    return resultado
