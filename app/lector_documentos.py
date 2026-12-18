import os
from typing import List, Dict, Any
from pathlib import Path
from threading import Lock
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

import docx
import pymupdf
from defusedxml.common import DefusedXmlException
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from app.Config.rutas import RAIZ

_BLOQUEO_PDF = Lock()
_MAX_EXPANSION_EXCEL = 50 * 1024 * 1024
_MAX_FILAS_EXCEL = 10000
_MAX_COLUMNAS_EXCEL = 512


class DocumentoInvalido(ValueError):
    """Documento que el usuario puede corregir antes de volver a cargarlo."""


def _celda_markdown(valor) -> str:
    return _texto_celda(valor).replace("|", r"\|")


def _texto_celda(valor) -> str:
    lineas = (" ".join(linea.split()) for linea in str(valor if valor is not None else "").splitlines())
    return " <br> ".join(filter(None, lineas))


def _leer_pagina_pdf(pagina) -> str:
    texto = pagina.get_text("text", sort=True).strip()
    if sum(caracter.isalpha() for caracter in texto) < 12:
        if not pagina.get_image_info():
            return texto
        tessdata = os.getenv("TESSDATA_PREFIX")
        datos_locales = RAIZ / "salidas" / "tessdata"
        if not tessdata and datos_locales.is_dir():
            tessdata = str(datos_locales)
        try:
            pagina_ocr = pagina.get_textpage_ocr(
                language=os.getenv("OCR_PDF_LANG", "spa+eng"), dpi=150, full=True, tessdata=tessdata,
            )
            return pagina.get_text("text", textpage=pagina_ocr, sort=True).strip()
        except (RuntimeError, ValueError) as error:
            raise DocumentoInvalido(
                "El PDF contiene páginas escaneadas que no se pudieron leer con el OCR local. "
                "Carga una copia con texto seleccionable o revisa los datos de Tesseract."
            ) from error

    # Los trazos vectoriales permiten detectar tablas con bordes.
    if not pagina.get_cdrawings():
        return texto
    tablas = []
    try:
        for tabla in pagina.find_tables().tables:
            filas = tabla.extract()
            if len(filas) > 1:
                celdas = [[_celda_markdown(celda) for celda in fila] for fila in filas]
                columnas = [columna for columna in zip(*celdas, strict=True) if any(columna)]
                if len(columnas) < 2:
                    continue
                filas = list(zip(*columnas, strict=True))
                encabezado = "| " + " | ".join(filas[0]) + " |"
                separador = "| " + " | ".join(["---"] * len(filas[0])) + " |"
                lineas = ["| " + " | ".join(fila) + " |" for fila in filas[1:]]
                tablas.append((pymupdf.Rect(tabla.bbox), "\n".join([encabezado, separador, *lineas])))
    except (RuntimeError, ValueError, IndexError):
        return texto
    if not tablas:
        return texto

    partes = list(tablas)
    for bloque in pagina.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]:
        for linea in bloque.get("lines", ()):
            rect = pymupdf.Rect(linea["bbox"])
            centro = (rect.tl + rect.br) * 0.5
            if any(centro in area for area, _ in tablas):
                continue
            partes.append((rect, "".join(tramo["text"] for tramo in linea["spans"])))
    return "\n".join(contenido for _, contenido in sorted(partes, key=lambda parte: (parte[0].y0, parte[0].x0)))


class LectorDocumentos:
    """
    Limpieza y preparación de PDF, Excel, Word y texto.
    Convierte el documento desordenado en Markdown limpio y estructurado página por página,
    preservando tablas y estructura de filas/columnas.
    """

    @classmethod
    def extraer_a_markdown_por_paginas(cls, ruta_archivo: str | Path) -> List[Dict[str, Any]]:
        ruta = Path(ruta_archivo)
        if not ruta.exists():
            raise FileNotFoundError(f"No se encontró el archivo: {ruta_archivo}")

        extension = ruta.suffix.lower()
        if extension == ".pdf":
            return cls._procesar_pdf(ruta)
        elif extension == ".xlsx":
            return cls._procesar_excel(ruta)
        elif extension in [".docx", ".doc"]:
            return cls._procesar_docx(ruta)
        elif extension in [".txt", ".md"]:
            return cls._procesar_texto(ruta)
        else:
            raise DocumentoInvalido(f"Formato no soportado: {extension}. Usa PDF, Excel .xlsx, Word o texto.")

    @classmethod
    def _procesar_pdf(cls, ruta: Path) -> List[Dict[str, Any]]:
        # PyMuPDF no admite llamadas concurrentes desde distintos hilos.
        try:
            with _BLOQUEO_PDF, pymupdf.open(ruta, filetype="pdf") as doc:
                if doc.needs_pass:
                    raise DocumentoInvalido("El PDF está protegido con contraseña. Carga una copia sin protección.")
                paginas_md = [
                    {"pagina": numero, "contenido": _leer_pagina_pdf(pagina)}
                    for numero, pagina in enumerate(doc, start=1)
                ]
        except pymupdf.FileDataError as error:
            raise DocumentoInvalido("El archivo PDF está dañado o no es válido.") from error
        if not any(char.isalnum() for pagina in paginas_md for char in pagina["contenido"]):
            raise DocumentoInvalido("El PDF no contiene texto legible.")
        return paginas_md

    @classmethod
    def _procesar_excel(cls, ruta: Path) -> List[Dict[str, Any]]:
        try:
            with ZipFile(ruta) as contenedor:
                entradas = contenedor.infolist()
                if len(entradas) > 4000 or sum(archivo.file_size for archivo in entradas) > _MAX_EXPANSION_EXCEL:
                    raise DocumentoInvalido("El Excel es demasiado grande al descomprimirlo. Divide el libro antes de cargarlo.")
            libro = load_workbook(ruta, read_only=True, data_only=True, keep_links=False)
            try:
                hojas = (hoja for hoja in libro.worksheets if hoja.sheet_state == "visible")
                paginas = [
                    {"pagina": numero, "contenido": cls._leer_hoja_excel(hoja)}
                    for numero, hoja in enumerate(hojas, start=1)
                ]
            finally:
                libro.close()
        except (BadZipFile, DefusedXmlException, InvalidFileException, KeyError, ParseError) as error:
            raise DocumentoInvalido("El Excel está dañado, protegido o no es un libro .xlsx válido.") from error
        if not any(pagina["contenido"] for pagina in paginas):
            raise DocumentoInvalido("El Excel no contiene datos en las hojas visibles.")
        return paginas

    @staticmethod
    def _leer_hoja_excel(hoja) -> str:
        if (hoja.max_row or 0) > _MAX_FILAS_EXCEL or (hoja.max_column or 0) > _MAX_COLUMNAS_EXCEL:
            raise DocumentoInvalido(f"La hoja «{hoja.title}» es demasiado extensa. Carga una copia con el rango de datos del proyecto.")

        filas = []
        columnas = set()
        for valores in hoja.iter_rows(
            values_only=True, max_row=hoja.max_row or _MAX_FILAS_EXCEL, max_col=hoja.max_column or _MAX_COLUMNAS_EXCEL,
        ):
            fila = {
                indice: texto for indice, valor in enumerate(valores)
                if valor is not None and (texto := _texto_celda(valor))
            }
            if fila:
                filas.append(fila)
                columnas.update(fila)
        if not filas:
            return ""

        columnas_usadas = sorted(columnas)
        lineas = ["\t".join(fila.get(columna, "") for columna in columnas_usadas).rstrip("\t") for fila in filas]
        return f"### Hoja: {hoja.title}\n" + "\n".join(lineas)

    @classmethod
    def _procesar_docx(cls, ruta: Path) -> List[Dict[str, Any]]:
        doc = docx.Document(ruta)
        paginas_md = []
        pagina_actual = 1
        contenido_pagina = []
        palabras_pagina = 0

        for bloque in doc.iter_inner_content():
            if isinstance(bloque, docx.table.Table):
                filas_md = []
                for row in bloque.rows:
                    celdas = [_celda_markdown(cell.text) for cell in row.cells]
                    filas_md.append("| " + " | ".join(celdas) + " |")
                    if len(filas_md) == 1:
                        filas_md.append("| " + " | ".join(["---"] * len(celdas)) + " |")
                if filas_md:
                    contenido_pagina.append("\n".join(filas_md))
                continue
            p = bloque
            txt = p.text.strip()
            if not txt:
                continue

            # Detectar si hay salto de página explícito
            tiene_salto = False
            for run in p.runs:
                if "w:br" in run._r.xml and 'w:type="page"' in run._r.xml:
                    tiene_salto = True
                    break

            palabras = len(txt.split())
            # En documentos Word típicos, una página tiene ~280 - 350 palabras
            if tiene_salto or (palabras_pagina + palabras > 320 and len(contenido_pagina) > 3):
                if contenido_pagina:
                    paginas_md.append({
                        "pagina": pagina_actual,
                        "contenido": "\n\n".join(contenido_pagina)
                    })
                    pagina_actual += 1
                    contenido_pagina = []
                    palabras_pagina = 0

            if p.style and p.style.name.startswith("List Bullet"):
                txt = "- " + txt
            contenido_pagina.append(txt)
            palabras_pagina += palabras

        if contenido_pagina:
            paginas_md.append({
                "pagina": pagina_actual,
                "contenido": "\n\n".join(contenido_pagina)
            })

        return paginas_md or [{"pagina": 1, "contenido": "Documento vacío o sin texto legible."}]

    @classmethod
    def _procesar_texto(cls, ruta: Path) -> List[Dict[str, Any]]:
        with open(ruta, "r", encoding="utf-8", errors="ignore") as f:
            texto = f.read()
        return [{"pagina": 1, "contenido": texto}]
