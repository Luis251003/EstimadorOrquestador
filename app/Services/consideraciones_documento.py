"""Recupera las listas explícitas antes de que la inferencia resuma el documento."""
import re

from app.Services.calculo_estimacion import normalizar

ETIQUETAS = {"restricciones": "Restricciones", "riesgos": "Riesgos", "exclusiones": "Exclusiones"}
_SECCIONES = {
    "riesgos": r"(?:descripcion del |nombre del )?riesgos?(?: iniciales?| identificados?| conocidos?| del proyecto)?",
    "restricciones": r"(?:descripcion de la )?(?:restricci[oó]n(?:es)?|limitaciones)(?: del proyecto| conocidas?)?",
    "exclusiones": r"exclusiones(?: del alcance| del proyecto)?|fuera de(?:l)? alcance",
}
_MARCA = r"(?:[-*–—]|[•·▪]|\d+[.)])\s+"
_VIÑETA = re.compile(r"^" + _MARCA)
_ENUMERACION = re.compile(r"(?<!\S)(?:[•·▪]|\d+[.)])\s+")
_FIN_SECCION = re.compile(
    r"(?:observaciones|notas|supuestos|dependencias|alcance|objetivos?|entregables|tecnologias|"
    r"requerimientos.*|identificacion de .*|consideraciones.*|plan de .*|"
    r"impacto|probabilidad|mitigacion|responsable|controles)"
)
_SIN_DATO = {"n/a", "no aplica", "ninguno", "ninguna", "sin riesgos", "sin restricciones", "sin exclusiones"}
_METADATOS_RIESGO = {
    "id": "ID", "codigo": "ID", "probabilidad": "Probabilidad",
    "impacto": "Impacto", "nivel": "Impacto", "nivel / impacto": "Impacto",
    "nivel/impacto": "Impacto", "nivel de impacto": "Impacto",
    "mitigacion": "Mitigación", "plan de mitigacion": "Mitigación",
    "responsable": "Responsable", "controles": "Controles",
}


def _limpiar_titulo(texto: str) -> str:
    return _VIÑETA.sub("", texto.strip()).strip("#* ").rstrip(":").strip()


def _seccion(texto: str) -> str | None:
    if "<br>" in texto:
        return None
    clave = normalizar(_limpiar_titulo(texto)).removeprefix("lista de ")
    if len(clave) < 95 and re.match(r"^(?:riesgos?|restricciones)\b", clave):
        if re.search(r"\briesgos?\b", clave) and re.search(r"\brestricciones?\b", clave):
            return "combinada"
    return next((campo for campo, patron in _SECCIONES.items() if re.fullmatch(patron, clave)), None)


def _agregar(lista: list[str], texto: str) -> None:
    texto = " ".join(texto.split())
    if (
        any(letra.isalpha() for letra in texto) and not texto.startswith("¿")
        and normalizar(texto.rstrip(".")) not in _SIN_DATO
    ):
        lista.append(texto)


def _leer_bloque(texto: str, listas: dict[str, list[str]], campo: str | None = None) -> None:
    actual = ""
    en_lista = False

    def guardar():
        if campo in listas and actual:
            _agregar(listas[campo], actual)

    saltos_celda = "<br>" in texto
    for linea in texto.replace("<br>", "\n").splitlines():
        linea = linea.strip()
        titulo, separador, valor = linea.replace("**", "").partition(":")
        seccion = _seccion(titulo)
        if seccion or linea.startswith("#") or (
            (not _VIÑETA.match(linea) and _FIN_SECCION.fullmatch(normalizar(_limpiar_titulo(titulo))))
            or normalizar(_limpiar_titulo(titulo)).startswith("lista de ")
        ):
            guardar()
            actual = ""
            en_lista = False
            campo = seccion
            if not (seccion and separador and valor.strip()):
                continue
            linea = valor.strip()
        if campo not in listas or not linea:
            if not linea and not en_lista:
                guardar()
                actual = ""
            continue
        partes = _ENUMERACION.split(linea)
        if len(partes) > 1 or _VIÑETA.match(linea):
            guardar()
            for parte in partes[1:-1]:
                _agregar(listas[campo], parte)
            if partes[0] and len(partes) > 1:
                _agregar(listas[campo], partes[0])
            actual = _VIÑETA.sub("", partes[-1])
            en_lista = True
        elif en_lista:
            actual += " " + linea
        else:
            if saltos_celda or actual.rstrip().endswith((".", "!", "?")):
                guardar()
                actual = ""
            partes = linea.split(";")
            for parte in partes[:-1]:
                _agregar(listas[campo], f"{actual} {parte}")
                actual = ""
            actual = f"{actual} {partes[-1]}"
    guardar()


def leer_celdas(linea: str) -> list[str]:
    if linea.startswith("|") and linea.endswith("|"):
        return [celda.strip().replace(r"\|", "|") for celda in re.split(r"(?<!\\)\|", linea[1:-1])]
    return [celda.strip() for celda in linea.split("\t")]


def leer_consideraciones(paginas: list[dict]) -> dict[str, list[str]]:
    listas = {campo: [] for campo in ETIQUETAS}
    for pagina in paginas:
        columnas = {}
        metadatos_riesgo = {}
        parrafos = []
        for linea in pagina["contenido"].splitlines():
            celdas = leer_celdas(linea.strip(" \r"))
            if len(celdas) == 1 and not linea.lstrip().startswith("|"):
                if linea.strip():
                    columnas = {}
                    metadatos_riesgo = {}
                parrafos.append(linea)
                continue
            if parrafos:
                _leer_bloque("\n".join(parrafos), listas)
                parrafos.clear()
            if all(re.fullmatch(r":?-{2,}:?", celda) for celda in celdas):
                continue
            indices = {i: campo for i, celda in enumerate(celdas) if (campo := _seccion(celda))}
            if indices:
                primero = next((i for i, celda in enumerate(celdas) if celda), 0)
                metadatos = {i: _METADATOS_RIESGO[clave] for i, celda in enumerate(celdas)
                             if (clave := normalizar(celda)) in _METADATOS_RIESGO}
                metadatos_riesgo = metadatos if "riesgos" in indices.values() else {}
                if len(indices) > 1 or metadatos or (not any(celdas[primero + 1:]) and indices.get(primero) != "combinada"):
                    columnas = {i: campo for i, campo in indices.items() if campo in listas}
                    continue
                columnas = {}
                for indice, campo in indices.items():
                    _leer_bloque("\n\n".join(filter(None, celdas[indice + 1:])), listas, campo)
            else:
                for indice, campo in columnas.items():
                    if indice < len(celdas):
                        if campo == "riesgos" and metadatos_riesgo and celdas[indice]:
                            descripcion = celdas[indice].replace("<br>", " ")
                            detalle = [f"{etiqueta}: {celdas[i].replace('<br>', ' ')}"
                                       for i, etiqueta in metadatos_riesgo.items()
                                       if i < len(celdas) and celdas[i]]
                            _agregar(listas[campo], " | ".join([descripcion, *detalle]))
                        else:
                            _leer_bloque(celdas[indice], listas, campo)
                if not columnas:
                    for celda in celdas:
                        _leer_bloque(celda, listas)
        _leer_bloque("\n".join(parrafos), listas)
    return {campo: list(dict.fromkeys(entradas)) for campo, entradas in listas.items() if entradas}


def formatear_consideraciones(listas: dict[str, list[str]]) -> str:
    return "\n".join(
        f"{etiqueta}:\n" + "\n".join(f"- {entrada}" for entrada in listas[campo])
        for campo, etiqueta in ETIQUETAS.items()
        if listas.get(campo)
    )
