"""Servicio de extracción inteligente de información de proyecto desde documentos (PDF, Excel, Word, texto)
usando Ollama para rellenar los 16 campos de Entrada de la Fase A1.
"""
import json
import logging
import re
from pathlib import Path
from typing import Dict, Any
from ollama import ResponseError

from app.Config.configuracion import (
    obtener_modelo_documentos, obtener_timeout_segundos, opciones_inferencia
)
from app.Schemas.esquema_estimacion import DatosDocumento
from app.Services.calculo_estimacion import normalizar
from app.Services.cliente_ollama import MODELO_KEEP_ALIVE, obtener_cliente_ollama, solicitar_json
from app.Services.consideraciones_documento import formatear_consideraciones, leer_consideraciones
from app.Services.ficha_documento import leer_ficha, leer_ficha_word, leer_necesidades_excel, leer_necesidades_texto
from app.Services.preparacion_documentos import preparar_documento
from app.lector_documentos import DocumentoInvalido, LectorDocumentos

log = logging.getLogger(__name__)

_CAMPOS_NECESIDAD = ("nombre", "detalle", "entregables", "aplicaciones", "criterios")
_FORMATO_EXTRACCION: dict[str, Any] = DatosDocumento().model_dump()
_FORMATO_EXTRACCION["entregables"] = ["<entregable principal 1>", "<entregable principal 2>"]
_FORMATO_EXTRACCION["integraciones"] = ["<sistema o servicio externo>"]
_FORMATO_EXTRACCION["funcionales"] = [
    ["<nombre 1>", "<conducta 1>", "<entregable 1>", "", ""],
    ["<nombre 2>", "<conducta 2>", "<entregable 2>", "", ""],
]
_FORMATO_EXTRACCION["restricciones"] = {"restricciones": ["<una restricción>"], "riesgos": ["<un riesgo>"]}
_INSTRUCCIONES_CONSIDERACIONES = (
    "Busca restricciones y riesgos documentados en todo el archivo, incluidos anexos, tablas y celdas. "
    "En la clave restricciones devuelve un objeto con las listas restricciones y riesgos. "
    "Usa un elemento por restricción (límite obligatorio) y un elemento por riesgo (evento adverso posible). "
    "Conserva cada elemento independiente y sus condiciones. Coloca las exclusiones en su propio campo. "
    "Omite contenido de ejemplo, preguntas de plantilla y datos ausentes. <br> indica un salto dentro de una celda.\n"
)

PROMPT_EXTRACCION = (
    """Extrae datos para estimar el proyecto. Devuelve JSON en una sola línea, sin espacios de formato.
Omite las claves que no tengan datos documentados.
Conserva título literal, alcance (canal de uso), lenguajes, librerías y entregables.
En exclusiones anota solo funciones pospuestas o límites expresos. Conserva el sentido de cada regla.
Cada campo general en una frase breve o lista de términos. Una fila por capacidad; agrupa sus subpasos.
Lee todas las secciones. Conserva cada capacidad independiente de la sección funcional y sus entregables.
Evita repetir texto. Funcionales es una lista plana de filas. Sustituye cada marcador por datos del documento.
Cada fila funcional tiene cinco cadenas en orden: nombre legible, conducta de hasta 12 palabras,
entregables concretos, módulos o aplicaciones nombrados y criterios breves. Usa "" si un valor falta.
Separa elementos con punto y coma. Preserva condiciones y fórmulas con expresiones breves, sin duplicar el detalle.
"""
)

PROMPT_EXTRACCION_EXCEL = (
    """Extrae de las hojas visibles del Excel datos del proyecto en JSON compacto. Usa las claves del formato.
Omite datos ausentes. Tecnologías, plataformas y aplicaciones solo si el Excel las menciona explícitamente.
Conserva el título exacto. Descripción, problema, objetivo y alcance: máximo 14 palabras distintas por campo.
Una fila por necesidad funcional declarada. Usa su nombre literal.
Funcionales es una lista plana sin marcadores. Cada fila tiene cinco cadenas: nombre, acción principal (hasta 12 palabras), entregables concretos,
aplicaciones nombradas, criterios de aceptación en frases cortas. Separa elementos con punto y coma.
Evita repetir el detalle en los criterios. Usa "" solo si la celda o el documento omiten un dato.
Conserva condiciones y fórmulas expresas.
"""
)

_ERROR_CONTEXTO = (
    "El documento tiene demasiado texto para analizarlo de una sola vez. "
    "Divide el PDF por secciones o carga solo las hojas de Excel del proyecto."
)
_ETIQUETAS_TITULO_EXCEL = {
    "nombre del proyecto", "nombre de proyecto", "nombre del requerimiento", "nombre de requerimiento",
    "nom. del requerimiento", "nom. de requerimiento",
}

_NOMBRE_NECESIDAD = "Nombre de la necesidad"
_ETIQUETAS_NECESIDAD = {
    "nombre": _NOMBRE_NECESIDAD,
    "nombre de la necesidad": _NOMBRE_NECESIDAD,
    "detalle": "Detalle",
    "descripcion": "Detalle",
    "entregable": "Entregables",
    "entregables": "Entregables",
    "aplicaciones": "Aplicaciones involucradas",
    "aplicaciones involucradas": "Aplicaciones involucradas",
    "criterios": "Criterios de aceptación",
    "criterio de aceptacion": "Criterios de aceptación",
    "criterios de aceptacion": "Criterios de aceptación",
}
_CAMPOS_LISTA = (
    "exclusiones", "entregables", "no_funcionales", "lenguajes", "frameworks",
    "base_datos", "herramientas", "integraciones", "restricciones",
)


_BIBLIOTECAS_ML = {"xgboost": "XGBoost", "lightgbm": "LightGBM"}
_SEPARADOR_TECNOLOGIAS = re.compile(r"[,;\n]|\s+(?:y|e|and|[+/&])\s+", re.IGNORECASE)


def _separar_bibliotecas_de_lenguajes(datos: DatosDocumento) -> DatosDocumento:
    lenguajes = []
    bibliotecas = []
    for elemento in _SEPARADOR_TECNOLOGIAS.split(datos.lenguajes):
        elemento = elemento.strip()
        if nombre := _BIBLIOTECAS_ML.get(elemento.casefold()):
            bibliotecas.append(nombre)
        elif elemento:
            lenguajes.append(elemento)
    if not bibliotecas:
        return datos

    registradas = {item.strip().casefold() for item in _SEPARADOR_TECNOLOGIAS.split(datos.frameworks)}
    nuevas = [nombre for nombre in dict.fromkeys(bibliotecas) if nombre.casefold() not in registradas]
    return datos.model_copy(update={
        "lenguajes": "; ".join(lenguajes),
        "frameworks": "; ".join(filter(None, (datos.frameworks, *nuevas))),
    })


def _prompt_extraccion(es_excel: bool, campos: dict[str, str]) -> str:
    if es_excel:
        prompt = PROMPT_EXTRACCION_EXCEL
    elif "funcionales" in campos:
        prompt = (
            "Extrae los campos pendientes a partir del documento. Devuelve JSON compacto y omite datos ausentes. "
            "Usa frases breves que conserven los límites del alcance. Incluye solo tecnologías mencionadas explícitamente.\n"
        )
    else:
        prompt = PROMPT_EXTRACCION
    prompt += (
        "En lenguajes incluye únicamente lenguajes de programación explícitos. "
        "XGBoost y LightGBM son bibliotecas y corresponden a frameworks. "
        "Si el documento solo menciona bibliotecas, no infieras un lenguaje.\n"
    )
    if "entregables" not in campos:
        prompt += (
            "Entregables principales: devuelve un arreglo de cadenas, una cadena por cada artefacto concreto. "
            "No agrupes entregables en una oración ni repitas artefactos.\n"
        )
    if "integraciones" not in campos:
        prompt += (
            "En integraciones devuelve un arreglo de cadenas, una por sistema o servicio externo documentado. "
            "Copia literalmente cada nombre y conserva las alternativas y los alias que figuren juntos.\n"
        )
    if "restricciones" not in campos:
        prompt += _INSTRUCCIONES_CONSIDERACIONES
    if campos:
        prompt += "Estos campos ya se leyeron literalmente. Omítelos: " + ", ".join(campos) + ".\n"
    formato = {clave: ejemplo for clave, ejemplo in _FORMATO_EXTRACCION.items() if clave not in campos}
    return prompt + "Formato:\n" + json.dumps(formato, ensure_ascii=False, separators=(",", ":"))


def _texto_de_lista(valor: Any, campo: str, *, por_linea: bool = False) -> str:
    if isinstance(valor, str):
        return valor.strip()
    if isinstance(valor, list) and all(isinstance(item, str) for item in valor):
        if por_linea:
            return "\n".join("- " + " ".join(item.split()) for item in valor if item.strip())
        return "; ".join(item.strip() for item in valor if item.strip())
    raise ValueError(f"{campo} debe contener texto.")


def _bloque_necesidad(valor: Any, nombre: str = "") -> str:
    if isinstance(valor, list):
        if not 3 <= len(valor) <= len(_CAMPOS_NECESIDAD) or not all(isinstance(campo, str) for campo in valor[:2]):
            raise ValueError("La fila de una necesidad debe incluir nombre, detalle y entregables.")
        valor = {clave: contenido for clave, contenido in zip(_CAMPOS_NECESIDAD, valor) if contenido is not None}

    if isinstance(valor, str):
        if not nombre:
            texto = valor.strip()
            return f"{_NOMBRE_NECESIDAD}: {texto}" if any(c.isalnum() for c in texto) else ""
        campos = {"Detalle": valor.strip()}
    elif isinstance(valor, dict):
        campos = {}
        observaciones = ""
        for clave, contenido in valor.items():
            clave_normalizada = normalizar(clave)
            if clave_normalizada == "observaciones":
                observaciones = _texto_de_lista(contenido, "Observaciones")
                continue
            etiqueta = _ETIQUETAS_NECESIDAD.get(clave_normalizada)
            if not etiqueta or etiqueta in campos:
                raise ValueError(f"Campo no reconocido o repetido en una necesidad: {clave}.")
            if etiqueta == _NOMBRE_NECESIDAD and not isinstance(contenido, str):
                raise ValueError("El nombre de la necesidad debe ser texto.")
            campos[etiqueta] = _texto_de_lista(contenido, etiqueta)
        if observaciones and observaciones not in campos.get("Detalle", ""):
            campos["Detalle"] = " ".join(filter(None, (campos.get("Detalle"), observaciones)))
    else:
        raise ValueError("La necesidad funcional debe contener texto o campos de texto.")

    nombre = campos.pop(_NOMBRE_NECESIDAD, "") or nombre.strip()
    if not nombre:
        if not any(campos.values()):
            return ""
        raise ValueError("Falta el nombre de una necesidad funcional.")
    etiquetas = ("Detalle", "Entregables", "Aplicaciones involucradas", "Criterios de aceptación")
    lineas = [f"{_NOMBRE_NECESIDAD}: {nombre}"]
    lineas.extend(f"{etiqueta}: {campos[etiqueta]}" for etiqueta in etiquetas if campos.get(etiqueta))
    return "\n".join(lineas)


def _restricciones_como_texto(valor: dict[str, Any]) -> str:
    etiquetas = {"restriccion": "Restricciones", "restricciones": "Restricciones", "riesgo": "Riesgos", "riesgos": "Riesgos"}
    lineas = []
    for clave, contenido in valor.items():
        etiqueta = etiquetas.get(normalizar(clave))
        if not etiqueta:
            raise ValueError(f"Campo no reconocido en restricciones o riesgos: {clave}.")
        if isinstance(contenido, list) and all(isinstance(item, str) for item in contenido):
            entradas = [" ".join(item.split()) for item in contenido if item.strip()]
            if entradas:
                campo = "riesgos" if etiqueta == "Riesgos" else "restricciones"
                lineas.append(formatear_consideraciones({campo: entradas}))
            continue
        texto = _texto_de_lista(contenido, etiqueta)
        if texto:
            lineas.append(f"{etiqueta}: {texto}")
    return "\n".join(lineas)


def _adaptar_json_extraido(datos: Any) -> Any:
    if not isinstance(datos, dict):
        return datos
    resultado = datos.copy()
    for campo in ("funcionales", *_CAMPOS_LISTA):
        for clave in (campo, DatosDocumento.model_fields[campo].alias):
            valor = resultado.get(clave)
            if isinstance(valor, list):
                if campo == "funcionales":
                    bloques = (_bloque_necesidad(necesidad) for necesidad in valor)
                    resultado[clave] = "\n\n".join(filter(None, bloques))
                else:
                    resultado[clave] = _texto_de_lista(valor, clave, por_linea=campo in {"entregables", "integraciones"})
                continue
            if not isinstance(valor, dict) or campo not in ("funcionales", "restricciones"):
                continue
            if campo == "restricciones":
                resultado[clave] = _restricciones_como_texto(valor)
            elif any(_ETIQUETAS_NECESIDAD.get(normalizar(nombre)) == _NOMBRE_NECESIDAD for nombre in valor):
                resultado[clave] = _bloque_necesidad(valor)
            else:
                resultado[clave] = "\n\n".join(_bloque_necesidad(detalle, nombre) for nombre, detalle in valor.items())
    return resultado


def _titulo_explicito_excel(paginas: list[dict]) -> str:
    titulos = set()
    for pagina in paginas:
        for linea in pagina["contenido"].splitlines():
            celdas = [celda.strip() for celda in linea.split("\t") if celda.strip()]
            for etiqueta, valor in zip(celdas, celdas[1:]):
                if normalizar(etiqueta.rstrip(":")) in _ETIQUETAS_TITULO_EXCEL:
                    titulos.add(valor)
    return titulos.pop() if len(titulos) == 1 else ""


def _inferir_documento(documento: str, es_excel: bool, campos: dict[str, str], opciones: dict[str, int]):
    parametros = dict(
        model=obtener_modelo_documentos(),
        format="json",
        think=False,
        keep_alive=MODELO_KEEP_ALIVE,
        messages=[
            {"role": "system", "content": _prompt_extraccion(es_excel, campos)},
            {"role": "user", "content": documento}
        ],
        options=opciones,
    )
    contenido = solicitar_json(obtener_cliente_ollama(), parametros, obtener_timeout_segundos())
    # Limpieza básica por si el modelo incluye bloques de markdown ```json ... ```
    texto_json = contenido.strip()
    if "```" in texto_json:
        match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", texto_json)
        if match:
            texto_json = match.group(1).strip()
    return json.loads(texto_json)


def extraer_desde_documento(ruta_archivo: str | Path) -> Dict[str, Any]:
    paginas = LectorDocumentos.extraer_a_markdown_por_paginas(ruta_archivo)
    total_paginas = len(paginas)
    opciones = opciones_inferencia()
    extension = Path(ruta_archivo).suffix.lower()
    es_pdf_o_excel = extension in {".pdf", ".xlsx"}
    if es_pdf_o_excel:
        # Reserva contexto para el prompt y la respuesta. Evita enviar una
        # extracción parcial que omita los requisitos del final del archivo.
        limite = min(14000, (opciones["num_ctx"] - 2200) * 2)
        documento_markdown = preparar_documento(paginas, limite=limite)
        if len(documento_markdown) > limite:
            raise DocumentoInvalido(_ERROR_CONTEXTO)
    else:
        documento_markdown = preparar_documento(paginas)
    cabecera = "Documento para analizar:" if es_pdf_o_excel else f"Documento analizado ({total_paginas} páginas):"
    es_excel = extension == ".xlsx"
    es_word = extension in {".docx", ".doc"}
    campos, necesidades = leer_ficha(paginas, excel=es_excel)
    # En Word los cortes los crea el lector por longitud y pueden caer en una lista.
    paginas_listas = [{"contenido": "\n\n".join(pagina["contenido"] for pagina in paginas)}] if es_word else paginas
    consideraciones = leer_consideraciones(paginas_listas)
    if exclusiones := consideraciones.pop("exclusiones", []):
        prefijo = "- " if any(";" in item for item in exclusiones) else ""
        campos["exclusiones"] = "\n".join(prefijo + item for item in exclusiones)
    consideraciones_completas = consideraciones.keys() >= {"restricciones", "riesgos"}
    if consideraciones_completas:
        campos["restricciones"] = formatear_consideraciones(consideraciones)
    if es_excel and (bloques_excel := leer_necesidades_excel(paginas)):
        campos["funcionales"] = "\n\n".join(map(_bloque_necesidad, bloques_excel))
    if es_excel and "nombre" not in campos and (titulo := _titulo_explicito_excel(paginas)):
        campos["nombre"] = titulo
    if es_word:
        ficha_word, necesidades_word = leer_ficha_word(paginas)
        if consideraciones_completas:
            ficha_word.pop("restricciones", None)
        campos.update(ficha_word)
        if necesidades_word:
            campos["funcionales"] = "\n\n".join(map(_bloque_necesidad, necesidades_word))
    if not es_excel and campos and "funcionales" not in campos:
        if necesidades_explicitas := leer_necesidades_texto(paginas):
            campos["funcionales"] = "\n\n".join(map(_bloque_necesidad, necesidades_explicitas))

    try:
        datos_entrada = {"funcionales": necesidades} if necesidades else _inferir_documento(
            f"{cabecera}\n\n{documento_markdown}", es_excel, campos, opciones,
        )
        if campos and isinstance(datos_entrada, dict):
            confirmados = {*campos, *(DatosDocumento.model_fields[clave].alias for clave in campos)}
            datos_entrada = {clave: valor for clave, valor in datos_entrada.items() if clave not in confirmados}
        datos_validados = DatosDocumento.model_validate(_adaptar_json_extraido(datos_entrada))
        if consideraciones and not consideraciones_completas:
            texto_modelo = campos.get("restricciones", datos_validados.restricciones)
            extraidas = leer_consideraciones([{"contenido": "Restricciones:\n" + texto_modelo}])
            campos["restricciones"] = formatear_consideraciones({**extraidas, **consideraciones})
        datos_validados = _separar_bibliotecas_de_lenguajes(datos_validados.model_copy(update=campos))

        return {
            "exito": True,
            "total_paginas": total_paginas,
            "nombre_archivo": Path(ruta_archivo).name,
            "datos": datos_validados.model_dump(by_alias=True)
        }
    except Exception as e:
        if es_pdf_o_excel and isinstance(e, ResponseError) and e.status_code == 400 and "context size" in str(e).lower():
            raise DocumentoInvalido(_ERROR_CONTEXTO) from e
        log.error("Error al extraer documento con Ollama: %s", e)
        return {
            "exito": False,
            "error": str(e),
            "total_paginas": total_paginas,
            "nombre_archivo": Path(ruta_archivo).name,
        }
