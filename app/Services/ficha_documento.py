"""Lectura literal de fichas etiquetadas y tablas de necesidades."""
import re

from app.Schemas.esquema_estimacion import DatosDocumento
from app.Services.calculo_estimacion import normalizar
from app.Services.consideraciones_documento import leer_celdas


_CAMPOS_FICHA = {
    normalizar(campo.alias): clave
    for clave, campo in DatosDocumento.model_fields.items()
    if clave not in {"funcionales", "descripcion"}
}
_CAMPOS_FICHA.update({
    "descripcion del proyecto": "descripcion",
    "alcance del proyecto": "alcance",
    "lenguaje de programacion": "lenguajes",
    "integraciones": "integraciones",
})
_OBLIGATORIOS_FICHA = {"nombre", "descripcion", "problema", "objetivo", "alcance", "entregables", "lenguajes"}
_COLUMNAS_NECESIDAD = {
    "nombre": 0,
    "nombre de la necesidad": 0,
    "detalle": 1,
    "entregables": 2,
    "aplicacion": 3,
    "aplicaciones involucradas": 3,
    "aplicaciones impactadas": 3,
    "criterios de aceptacion": 4,
}
_PARRAFOS = re.compile(r"\n[ \t]*\n")
_SECCIONES_FUNCIONALES = {
    "requerimientos funcionales",
    normalizar(DatosDocumento.model_fields["funcionales"].alias),
}
_NECESIDAD_TEXTO = re.compile(r"([^:\n]{2,100}):\s*(.+?)\s+entregables?:\s*(.+)", re.IGNORECASE)
_SECCIONES_WORD = {
    **_CAMPOS_FICHA, "descripcion": "descripcion", "problematica": "problema",
    "objetivo": "objetivo", "alcance": "alcance",
}
_ENCABEZADO_WORD = re.compile(r"^(?:#{1,6}\s+|\d+(?:\.\d+)*[.)]\s+)(.+)$")
_VIÑETA_CELDA = re.compile(r"^(?:[-*•·▪]|\d+[.)])\s+")
_REGLA_TABLA = re.compile(r":?-{2,}:?")


def _filas_excel(contenido: str, *, conservar_saltos: bool = False) -> list[list[str]]:
    encabezado, _, cuerpo = contenido.partition("\n")
    if not encabezado.startswith("### Hoja: "):
        return []
    return [
        [(valor if conservar_saltos else valor.replace(" <br> ", " ")).strip() for valor in linea.split("\t")]
        for linea in cuerpo.splitlines() if linea.strip()
    ]


def _leer_ficha(contenido: str, excel: bool) -> tuple[dict[str, str], bool]:
    if excel:
        filas = [[valor for valor in fila if valor] for fila in _filas_excel(contenido, conservar_saltos=True)]
    else:
        filas = [bloque.strip().split(":", 1) for bloque in _PARRAFOS.split(contenido)]
    campos = {}
    completa = True
    for fila in filas:
        if len(fila) != 2:
            completa = False
            continue
        etiqueta, valor = fila
        clave = _CAMPOS_FICHA.get(normalizar(etiqueta.rstrip(":")))
        if clave == "restricciones":
            completa = False
            continue
        if not clave or not valor.strip() or ("\n" in valor and ":" in valor):
            completa = False
            continue
        if clave in campos:
            return {}, False
        if clave in {"entregables", "integraciones"}:
            campos[clave] = "\n".join(" ".join(linea.split()) for linea in valor.replace(" <br> ", "\n").splitlines())
        else:
            campos[clave] = " ".join(valor.replace(" <br> ", " ").split())
    return campos, completa


def _leer_necesidades(filas: list[list[str]]) -> list[list[str]]:
    if len(filas) < 2:
        return []
    columnas = [_COLUMNAS_NECESIDAD.get(normalizar(valor.rstrip(":")), -1) for valor in filas[0]]
    if sorted(columnas) != [0, 1, 2, 3, 4]:
        return []
    resultado = []
    for fila in filas[1:]:
        if len(fila) > len(columnas):
            return []
        necesidad = [""] * len(columnas)
        for columna, valor in zip(columnas, fila):
            necesidad[columna] = valor
        if not all(necesidad[:3]):
            return []
        resultado.append(necesidad)
    return resultado


def _items_celda(texto: str) -> list[str]:
    return [
        _VIÑETA_CELDA.sub("", item.strip())
        for item in texto.split(" <br> ") if item.strip()
    ]


def leer_ficha_word(paginas: list[dict]) -> tuple[dict[str, str], list[list[str]]]:
    """Reconoce fichas con secciones rotuladas y una matriz funcional explícita."""
    bloques = [
        bloque.strip()
        for pagina in paginas
        for bloque in _PARRAFOS.split(pagina["contenido"])
        if bloque.strip()
    ]
    campos: dict[str, str] = {}
    secciones: dict[str, list[str]] = {}
    matrices = []
    entregables = []
    campo = None
    for bloque in bloques:
        if bloque.startswith("|"):
            filas = [leer_celdas(linea.strip()) for linea in bloque.splitlines()]
            filas = [fila for fila in filas if not all(map(_REGLA_TABLA.fullmatch, fila))]
            if matriz := _leer_necesidades(filas):
                matrices.append(matriz)
                entregables.extend(item for fila in matriz for item in _items_celda(fila[2]))
            else:
                for fila in filas:
                    for etiqueta, valor in zip(fila[::2], fila[1::2]):
                        clave = _SECCIONES_WORD.get(normalizar(etiqueta.rstrip(":")))
                        if clave and clave != "restricciones" and valor:
                            campos.setdefault(clave, valor.replace(" <br> ", "\n"))
            campo = None
        elif encabezado := _ENCABEZADO_WORD.fullmatch(bloque):
            campo = _SECCIONES_WORD.get(normalizar(encabezado[1].rstrip(":")))
            if campo == "restricciones":
                campo = None
        elif campo:
            secciones.setdefault(campo, []).append(bloque)

    if len(matrices) != 1 or "nombre" not in campos:
        return {}, []

    for clave, partes in secciones.items():
        campos.setdefault(clave, "\n".join(partes))
    if not campos.get("entregables"):
        campos["entregables"] = "\n".join(f"- {item}" for item in dict.fromkeys(entregables))
    necesidades = [
        [
            nombre.replace(" <br> ", " "),
            detalle.replace(" <br> ", " "),
            *("; ".join(_items_celda(celda)) for celda in (lista, aplicaciones, criterios)),
        ]
        for nombre, detalle, lista, aplicaciones, criterios in matrices[0]
    ]
    return campos, necesidades


def leer_necesidades_excel(paginas: list[dict]) -> list[list[str]]:
    """Lee fichas donde cada necesidad ocupa un bloque de filas con su propio encabezado."""
    if len(paginas) != 1:
        return []
    filas = _filas_excel(paginas[0]["contenido"], conservar_saltos=True)
    cabeceras = []
    for indice, fila in enumerate(filas):
        etiquetas = [normalizar(celda) for celda in fila]
        if "necesidad funcional" not in etiquetas or "aplicaciones impactadas" not in etiquetas:
            continue
        criterio = next((clave for clave in ("criterio de aceptacion", "criterios de aceptacion") if clave in etiquetas), None)
        if criterio:
            cabeceras.append((indice, etiquetas.index("necesidad funcional"),
                              etiquetas.index("aplicaciones impactadas"), etiquetas.index(criterio)))

    necesidades = []
    limites = [inicio for inicio, *_ in cabeceras[1:]] + [len(filas)]

    def celda(fila: list[str], columna: int) -> str:
        return fila[columna] if columna < len(fila) else ""

    for (inicio, etiqueta, aplicacion, criterio), fin in zip(cabeceras, limites):
        bloque = filas[inicio + 1:fin]
        if not bloque or normalizar(celda(bloque[0], etiqueta)) != "necesidad":
            return []
        nombre = celda(bloque[0], etiqueta + 1)
        detalle, entregables = [], []
        destino = None
        for fila in bloque[1:]:
            clave = normalizar(celda(fila, etiqueta))
            if clave == "detalle":
                destino = detalle
            elif clave in {"entregable", "entregables"}:
                destino = entregables
            elif clave or any(valor for i, valor in enumerate(fila) if i != etiqueta + 1):
                break
            valor = celda(fila, etiqueta + 1)
            if destino is not None and valor:
                destino.append(valor)
        if not (nombre and detalle and entregables):
            return []
        necesidades.append([
            nombre,
            " ".join(detalle).replace(" <br> ", " "),
            "; ".join(entregables).replace(" <br> ", "; "),
            celda(bloque[0], aplicacion).replace(" <br> ", "; "),
            celda(bloque[0], criterio).replace(" <br> ", "; "),
        ])
    return necesidades


def leer_necesidades_texto(paginas: list[dict]) -> list[list[str]]:
    """Lee la sección si cada párrafo declara nombre, detalle y entregable."""
    bloques = [
        bloque.strip()
        for pagina in paginas
        for bloque in _PARRAFOS.split(pagina["contenido"])
        if bloque.strip()
    ]
    comienzos = [
        i for i, bloque in enumerate(bloques)
        if normalizar(bloque.strip("# :")) in _SECCIONES_FUNCIONALES
    ]
    if len(comienzos) != 1:
        return []
    necesidades = []
    for bloque in bloques[comienzos[0] + 1:]:
        fila = _NECESIDAD_TEXTO.fullmatch(" ".join(bloque.split()))
        if not fila:
            return []
        necesidades.append([*map(str.strip, fila.groups()), "", ""])
    return necesidades


def leer_ficha(paginas: list[dict], *, excel: bool) -> tuple[dict[str, str], list[list[str]]]:
    """Usa solo una sección donde el nombre del proyecto esté junto a los datos."""
    fichas = []
    for indice, pagina in enumerate(paginas):
        campos, completa = _leer_ficha(pagina["contenido"], excel)
        if "nombre" in campos and len(campos) >= 3:
            fichas.append((indice, campos, completa))
    if len(fichas) != 1:
        return {}, []
    indice, campos, completa = fichas[0]
    if not (excel and completa and _OBLIGATORIOS_FICHA <= campos.keys()):
        return campos, []
    otras_hojas = [pagina["contenido"] for i, pagina in enumerate(paginas) if i != indice and pagina["contenido"].strip()]
    if len(otras_hojas) != 1:
        return campos, []
    return campos, _leer_necesidades(_filas_excel(otras_hojas[0]))
