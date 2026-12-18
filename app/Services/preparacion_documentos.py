"""Preparación ligera del texto de Karim antes de enviarlo a Ollama."""

import re

from app.Services.calculo_estimacion import normalizar

_CABECERA = re.compile(r'^(?:#{1,6}\s+)?(?:\d+(?:\.\d+)*[.)]?\s+)?')
_INDICE = re.compile(r'(?:indice(?: general| de contenidos)?|tabla de contenidos)')
_ADMINISTRACION = re.compile(
    r'(?:(?:control|registro|historial|tabla) de (?:cambios|versiones|revisiones)'
    r'|(?:firmas|registro|acta) de aprobacion)'
)
_AVISO = re.compile(r'(?:aviso de confidencialidad|derechos reservados)')
_REFERENCIAS = re.compile(r'(?:referencias(?: bibliograficas)?|bibliografia)')
_CITA = re.compile(r'.+(?:recuperado|consultado) .+https?://\S+')
_ENTRADA_INDICE = re.compile(r'\S.*(?:\.{3,}|…+|\t+)\s*\d+\s*')
_DATO_ADMINISTRATIVO = re.compile(
    r'(?:version|revision|fecha|autor|responsable|elaborado por|revisado por|aprobado por|firmado por|firma)\s*:\s*\S'
)
_TEXTO_LEGAL = re.compile(
    r'(?:este documento es (?:confidencial|de uso interno)|queda prohibida la reproduccion'
    r'|todos los derechos reservados)\b'
)
_PIE = re.compile(r'(?:pagina \d+(?: de |\s*/\s*)\d+|todos los derechos reservados\.?)')


def _es_tabla_administrativa(linea: str) -> bool:
    if not linea.startswith('|'):
        return False
    columnas = {normalizar(celda) for celda in linea.strip('|').split('|')}
    cambio = bool(columnas & {'version', 'revision', 'firma', 'aprobado por'})
    autoria = bool(columnas & {'autor', 'responsable', 'cambios', 'descripcion de cambios', 'aprobado por', 'firma'})
    return 'fecha' in columnas and cambio and autoria


def _fin_bloque_ruido(lineas: list[str], inicio: int, titulo: str) -> int:
    es_indice = _INDICE.fullmatch(titulo) is not None
    es_admin = _ADMINISTRACION.fullmatch(titulo) is not None
    son_referencias = _REFERENCIAS.fullmatch(titulo) is not None
    if not (es_indice or es_admin or son_referencias or _AVISO.fullmatch(titulo)):
        return inicio

    cursor = inicio + 1
    fin = inicio
    while cursor < len(lineas):
        linea = lineas[cursor].strip()
        if not linea:
            cursor += 1
            continue
        if es_admin and _es_tabla_administrativa(linea):
            while cursor < len(lineas) and lineas[cursor].lstrip().startswith('|'):
                cursor += 1
            fin = cursor
            continue
        clave = normalizar(linea)
        if es_indice:
            reconocida = _ENTRADA_INDICE.fullmatch(linea)
        elif es_admin:
            reconocida = _DATO_ADMINISTRATIVO.match(clave)
        elif son_referencias:
            reconocida = _CITA.fullmatch(clave)
        else:
            reconocida = _TEXTO_LEGAL.match(clave)
        if not reconocida:
            break
        cursor += 1
        fin = cursor
    return fin


def _limpiar_pagina(contenido: str) -> str:
    lineas = contenido.splitlines()
    necesarias = []
    indice = 0
    while indice < len(lineas):
        linea = lineas[indice]
        if _PIE.fullmatch(normalizar(linea)):
            indice += 1
            continue
        titulo = normalizar(_CABECERA.sub('', linea.strip()).strip('* ').rstrip(':'))
        fin = _fin_bloque_ruido(lineas, indice, titulo)
        if fin != indice:
            indice = fin
            continue
        necesarias.append(linea)
        indice += 1
    return '\n'.join(necesarias).strip()


def preparar_documento(paginas: list[dict], limite: int = 35000) -> str:
    secciones = []
    for pagina in paginas:
        contenido = _limpiar_pagina(pagina['contenido'])
        if contenido:
            secciones.append(f"--- PÁGINA {pagina['pagina']} ---\n{contenido}")

    if not secciones:
        secciones = [f"--- PÁGINA {pagina['pagina']} ---\n{pagina['contenido']}" for pagina in paginas]
    resultado = '\n\n'.join(secciones)
    if len(resultado) > limite:
        return resultado[:limite] + '\n\n[Contenido restante truncado por límite de contexto.]'
    return resultado
