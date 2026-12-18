"""Proyecta los datos extraídos al contrato estructurado de integración."""
import re

from app.Schemas.esquema_estimacion import DatosDocumento
from app.Services.consideraciones_documento import leer_consideraciones


_VINETA = re.compile(r"^(?:[-*•·▪]|\d+[.)])\s+")
_CAMPOS_NECESIDAD = re.compile(
    r"^(Nombre de la necesidad|Detalle|Entregables|Aplicaciones involucradas|Criterios de aceptación):[ \t]*",
    re.MULTILINE,
)


def _lista(texto: str, *, separar_comas: bool = False) -> list[str]:
    lineas = [linea.strip() for linea in texto.splitlines() if linea.strip()]
    if lineas and all(_VINETA.match(linea) for linea in lineas):
        enumeracion = re.split(r";[ \t]*(?=\d+[.)][ \t]+)", texto) if len(lineas) == 1 else lineas
        return [_VINETA.sub("", linea.strip()) for linea in enumeracion]

    separador = r";|,(?!\s*\d)(?![^()]*\))" if separar_comas else ";"
    elementos = (_VINETA.sub("", parte.strip()) for linea in lineas for parte in re.split(separador, linea))
    return [elemento for elemento in elementos if elemento]


def _necesidades(texto: str) -> list[dict]:
    partes = _CAMPOS_NECESIDAD.split(texto.strip())
    necesidades = []
    campos: dict[str, str] = {}

    if partes[0].strip():
        # También hay documentos con requisitos libres sin los encabezados del extractor.
        for parrafo in re.split(r"\n\s*\n|\n(?=[ \t]*(?:[-*•·▪]|\d+[.)])\s+)", partes[0].strip()):
            detalle = _VINETA.sub("", parrafo.strip())
            if detalle:
                necesidades.append({
                    "nombre": detalle.splitlines()[0],
                    "detalle": detalle,
                    "entregables": [],
                    "aplicaciones": [],
                    "criterios": [],
                })

    for etiqueta, valor in zip(partes[1::2], partes[2::2]):
        if etiqueta == "Nombre de la necesidad" and campos:
            necesidades.append(_necesidad(campos))
            campos = {}
        campos[etiqueta] = valor.strip()

    if campos:
        necesidades.append(_necesidad(campos))
    return necesidades


def _necesidad(campos: dict[str, str]) -> dict:
    detalle = campos.get("Detalle", "")
    return {
        "nombre": campos.get("Nombre de la necesidad") or detalle.split("\n", 1)[0],
        "detalle": detalle,
        "entregables": _lista(campos.get("Entregables", "")),
        "aplicaciones": _lista(campos.get("Aplicaciones involucradas", "")),
        "criterios": _lista(campos.get("Criterios de aceptación", "")),
    }


def estructurar_extraccion(datos: dict) -> dict:
    documento = DatosDocumento.model_validate(datos)
    consideraciones = leer_consideraciones([{"contenido": "Restricciones:\n" + documento.restricciones}])
    necesidades = [
        {"id": f"NEC-{indice:03d}", **necesidad}
        for indice, necesidad in enumerate(_necesidades(documento.funcionales), start=1)
    ]
    return {
        "nombre": documento.nombre,
        "descripcion": documento.descripcion,
        "objetivo": documento.objetivo,
        "problema": documento.problema,
        "alcance": documento.alcance,
        "restricciones": consideraciones.get("restricciones", []),
        "entregables": _lista(documento.entregables),
        "exclusiones": _lista(documento.exclusiones),
        "necesidades": necesidades,
        "requisitosNoFuncionales": _lista(documento.no_funcionales),
        "lenguaje": documento.lenguajes,
        "frameworks": _lista(documento.frameworks, separar_comas=True),
        "basesDatos": _lista(documento.base_datos, separar_comas=True),
        "herramientas": _lista(documento.herramientas, separar_comas=True),
        "integraciones": _lista(documento.integraciones),
        "riesgos": consideraciones.get("riesgos", []),
        "observaciones": documento.observaciones,
    }
