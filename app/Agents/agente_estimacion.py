"""Clasifica los requerimientos de A1 sin conocer consola, API ni SQLite."""
import json
import re
from typing import Annotated, Any, Literal

from ollama import ResponseError
from pydantic import Field, TypeAdapter, ValidationError

from app.Config.configuracion import (
    agentes_comparten_modelo, obtener_modelo_estimacion, obtener_timeout_segundos, opciones_inferencia,
)
from app.Prompts.prompt_estimacion import construir_prompt, construir_prompt_estructurado
from app.Schemas.esquema_estimacion import Generacion, Modelo
from app.Services.cliente_ollama import LimiteRespuestaOllama, MODELO_KEEP_ALIVE, obtener_cliente_ollama, solicitar_json


_Complejidad = Literal["S", "P", "C"]
_Usabilidad = Annotated[int, Field(strict=True, ge=1, le=3)]
_Nivel = {"S": "Simple", "P": "Promedio", "C": "Completo"}
_FILA_BASE = TypeAdapter(tuple[str, str, _Complejidad, _Complejidad, _Usabilidad])
_PLATAFORMAS = {"W": "Web", "A": "API", "C": "Consola", "M": "Móvil", "I": "Proceso interno"}
_REFERENCIA = re.compile(r"^Necesidad #([1-9]\d*)\n([^\n]*)", re.MULTILINE)
_CODIGO_DOCUMENTO = re.compile(r"^([A-Za-z][A-Za-z0-9]*-\d+)\s*:")
_NUMERO_ORIGEN = re.compile(r"(?:necesidad\s*)?#?([1-9]\d*)", re.IGNORECASE)
_CONTEXTO_CORTO = 4096
_CONTEXTO_MINIMO = 2048
# Selección conservadora para solicitudes breves. La respuesta puede crecer
# con los componentes, por eso el contexto completo queda disponible.
_MAX_BYTES_SOLICITUD_CORTA = 6000
_MAX_BYTES_SOLICITUD_MINIMA = 4800


_BLOQUE_NECESIDAD = re.compile(r"^Necesidad #([1-9]\d*)\n", re.MULTILINE)
_ENCABEZADOS_NECESIDAD = ("Entregables:", "Aplicaciones:", "Criterios de aceptación:")


def _aplicaciones_por_necesidad(funcionales: str) -> dict[int, str]:
    """Lee las aplicaciones (p. ej. IBS) declaradas en cada bloque «Necesidad #N»."""
    partes = _BLOQUE_NECESIDAD.split(funcionales)
    aplicaciones = {}
    for numero, texto in zip(partes[1::2], partes[2::2]):
        lineas = texto.split("\n")
        if "Aplicaciones:" not in lineas:
            continue
        valores = []
        for linea in lineas[lineas.index("Aplicaciones:") + 1:]:
            if linea in _ENCABEZADOS_NECESIDAD:
                break
            if linea.strip():
                valores.append(linea.strip())
        if valores:
            aplicaciones[int(numero)] = ", ".join(valores)
    return aplicaciones


def _con_aplicaciones(generacion, funcionales):
    """La plataforma es la aplicación de su necesidad; si no la tiene, queda la que dedujo el modelo."""
    aplicaciones = _aplicaciones_por_necesidad(funcionales)
    for fila in generacion.requerimientos:
        if fila.necesidad_origen in aplicaciones:
            fila.plataforma = aplicaciones[fila.necesidad_origen]
    return generacion


class _SalidaCompacta(Modelo):
    r: list[list[Any]] = Field(min_length=1)


def _validar_salida(contenido, referencias):
    datos = json.loads(contenido)
    if not isinstance(datos, dict) or "r" not in datos:
        return Generacion.model_validate(datos)
    salida = _SalidaCompacta.model_validate(datos)
    requerimientos = []
    for fila in salida.r:
        nombre, descripcion, codigo, funcional, usabilidad = _FILA_BASE.validate_python(fila[:5])
        requerimiento = {
            "nombre": nombre,
            "descripcion": descripcion,
            "codigo": _Nivel[codigo],
            "funcional": _Nivel[funcional],
            "usabilidad": usabilidad,
        }
        if len(fila) > 5 and type(fila[5]) in (int, str):
            referencia = str(fila[5]).strip()
            numero = _NUMERO_ORIGEN.fullmatch(referencia)
            clave = numero[1] if numero else referencia.upper()
            if origen := referencias.get(clave):
                requerimiento["necesidad_origen"] = origen
        if len(fila) > 6 and isinstance(fila[6], str):
            plataforma = fila[6].strip()
            if plataforma in _PLATAFORMAS.values() or plataforma in _PLATAFORMAS:
                requerimiento["plataforma"] = _PLATAFORMAS.get(plataforma, plataforma)
        if len(fila) > 7 and isinstance(fila[7], list):
            requerimiento["tecnologias"] = list(dict.fromkeys(
                tecnologia.strip() for tecnologia in fila[7] if isinstance(tecnologia, str) and tecnologia.strip()
            ))
        requerimientos.append(requerimiento)
    return Generacion.model_validate({"requerimientos": requerimientos})


def generar(entrada, reglas, *, al_fragmento=None, al_respuesta=None):
    referencias = {}
    codigos_fuente = {}
    for numero, nombre in _REFERENCIA.findall(entrada.funcionales):
        referencias[numero] = int(numero)
        if codigo := _CODIGO_DOCUMENTO.match(nombre):
            codigos_fuente.setdefault(codigo[1].upper(), []).append(int(numero))
    referencias.update({codigo: ids[0] for codigo, ids in codigos_fuente.items() if len(ids) == 1})
    sistema = construir_prompt(reglas.usabilidad, con_origen=bool(referencias))
    usuario = entrada.model_dump_json(exclude_defaults=True, exclude={'ids_necesidades'})
    opciones = opciones_inferencia()
    contexto_original = opciones["num_ctx"]
    contexto = contexto_original
    bytes_solicitud = len(sistema.encode("utf-8")) + len(usuario.encode("utf-8"))
    if not agentes_comparten_modelo():
        if bytes_solicitud <= _MAX_BYTES_SOLICITUD_MINIMA:
            contexto = min(_CONTEXTO_MINIMO, contexto_original)
        elif bytes_solicitud <= _MAX_BYTES_SOLICITUD_CORTA:
            contexto = min(_CONTEXTO_CORTO, contexto_original)
    parametros = dict(
        model=obtener_modelo_estimacion(), think=False, keep_alive=MODELO_KEEP_ALIVE,
        format='json',
        messages=[
            {'role': 'system', 'content': sistema},
            {'role': 'user', 'content': usuario},
        ],
    )
    cliente = obtener_cliente_ollama()
    timeout = obtener_timeout_segundos()

    def solicitar(num_ctx, **ajustes):
        return solicitar_json(
            cliente, {**parametros, **ajustes, "options": {**opciones, "num_ctx": num_ctx}}, timeout,
            al_fragmento=al_fragmento, al_respuesta=al_respuesta,
        )

    try:
        contenido = solicitar(contexto)
    except (LimiteRespuestaOllama, ResponseError) as error:
        agotado = isinstance(error, LimiteRespuestaOllama) or (
            error.status_code == 400 and "context size" in str(error).lower()
        )
        # Los consumidores de streaming ya pueden haber recibido fragmentos.
        if not agotado or contexto == contexto_original or al_fragmento is not None:
            raise
        contenido = solicitar(contexto_original)
    try:
        return _con_aplicaciones(_validar_salida(contenido, referencias), entrada.funcionales)
    except (json.JSONDecodeError, ValidationError):
        # Una respuesta ya transmitida no se puede reemplazar en la consola.
        if al_fragmento is not None:
            raise
        sistema = construir_prompt_estructurado(reglas.usabilidad, con_origen=bool(referencias))
        contenido = solicitar(
            contexto_original,
            format=Generacion.model_json_schema(by_alias=False),
            messages=[
                {"role": "system", "content": sistema},
                {"role": "user", "content": usuario},
            ],
        )
        generacion = Generacion.model_validate_json(contenido)
        origenes_validos = set(referencias.values())
        for fila in generacion.requerimientos:
            if fila.necesidad_origen not in origenes_validos:
                fila.necesidad_origen = None
        return _con_aplicaciones(generacion, entrada.funcionales)