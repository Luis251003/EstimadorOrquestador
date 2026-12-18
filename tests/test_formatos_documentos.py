import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf
from docx import Document
from docx.enum.text import WD_BREAK
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.api import app
from app.lector_documentos import LectorDocumentos


class FormatosDocumentosTest(unittest.TestCase):
    def setUp(self):
        directorio = tempfile.TemporaryDirectory()
        self.addCleanup(directorio.cleanup)
        self.ruta = Path(directorio.name)

    def test_excel_conserva_columnas_y_omite_hojas_ocultas(self):
        archivo = self.ruta / "requisitos.xlsx"
        libro = Workbook()
        hoja = libro.active
        hoja.title = "Requisitos"
        hoja.append(["Necesidad", "Aplicación", "Entregable"])
        hoja.append(["Cargar CSV", None, "Archivo validado"])
        hoja.append(["Calcular diferencia", "Consola", 0])
        auxiliar = libro.create_sheet("Ejemplo")
        auxiliar.sheet_state = "hidden"
        auxiliar.append(["Este ejemplo no es un requisito"])
        libro.save(archivo)

        paginas = LectorDocumentos.extraer_a_markdown_por_paginas(archivo)
        self.assertEqual(len(paginas), 1)
        self.assertEqual(paginas[0]["contenido"], (
            "### Hoja: Requisitos\n"
            "Necesidad\tAplicación\tEntregable\n"
            "Cargar CSV\t\tArchivo validado\n"
            "Calcular diferencia\tConsola\t0"
        ))

    def test_pdf_preserva_tabla_sin_repetir_el_texto(self):
        archivo = self.ruta / "requisitos.pdf"
        with pymupdf.open() as documento:
            pagina = documento.new_page()
            pagina.insert_text((50, 40), "Portal de clientes")
            for y in (65, 90, 115):
                pagina.draw_line((50, y), (250, y))
            for x in (50, 150, 250):
                pagina.draw_line((x, 65), (x, 115))
            for x, y, texto in (
                (55, 82, "Necesidad"), (155, 82, "Entregable"),
                (55, 107, "Consultar saldo"), (155, 107, "Vista de saldo"),
            ):
                pagina.insert_text((x, y), texto)
            documento.save(archivo)

        paginas = LectorDocumentos.extraer_a_markdown_por_paginas(archivo)
        texto = paginas[0]["contenido"]
        self.assertIn("Portal de clientes", texto)
        self.assertIn("| Consultar saldo | Vista de saldo |", texto)
        self.assertEqual(texto.count("Consultar saldo"), 1)

    def test_admite_una_lista_de_nombres_y_descarta_las_filas_vacias_del_modelo(self):
        archivo = self.ruta / "proyecto.xlsx"
        libro = Workbook()
        libro.active.append(["Nom. De Requerimiento", None, "Portal de clientes"])
        libro.active.append(["Objetivo", "Consultar el saldo"])
        libro.save(archivo)
        salida = '{"funcionales": ["Consultar saldo", ["", "", "", "", ""], ""]}'
        with TestClient(app) as cliente, patch(
            "app.Services.extractor_documentos.solicitar_json", return_value=salida,
        ) as inferencia:
            respuesta = cliente.post(
                "/api/a1/documentos/extraer", params={"formato": "actual"},
                files={"archivo": (archivo.name, archivo.read_bytes())},
            )
        self.assertEqual(respuesta.status_code, 200)
        resultado = respuesta.json()
        self.assertTrue(resultado["exito"])
        self.assertEqual(resultado["total_paginas"], 1)
        self.assertIn("hojas visibles", inferencia.call_args.args[1]["messages"][0]["content"])
        self.assertEqual(resultado["datos"]["Nombre del proyecto"], "Portal de clientes")
        self.assertEqual(
            resultado["datos"]["Requerimientos funcionales (¿qué hará el sistema?)"],
            "Nombre de la necesidad: Consultar saldo",
        )

    def test_api_devuelve_formato_estructurado_por_defecto(self):
        salida = (
            '{"nombre":"Portal","funcionales":[["Consultar saldo","Mostrar el saldo disponible",'
            '["Vista de saldo","API de consulta"],["IBS"],"1. Validar la cuenta; 2. Mostrar el saldo"],'
            '["Descargar movimientos","Exportar movimientos",[]]],'
            '"lenguajes":"Python","base_datos":["PostgreSQL"],"entregables":["Portal web"],'
            '"no_funcionales":["Cifrar la conexión"],"frameworks":["FastAPI","React"],'
            '"restricciones":{"restricciones":["Solo cuentas activas."],'
            '"riesgos":["Demoras del proveedor; conservar la solicitud."]}}'
        )
        with TestClient(app) as cliente, patch(
            "app.Services.extractor_documentos.solicitar_json", return_value=salida,
        ):
            respuesta = cliente.post(
                "/api/a1/documentos/extraer",
                files={"archivo": ("proyecto.txt", b"Documento del proyecto")},
            )

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json(), {
            "nombre": "Portal",
            "descripcion": "",
            "objetivo": "",
            "problema": "",
            "alcance": "",
            "restricciones": ["Solo cuentas activas."],
            "entregables": ["Portal web"],
            "exclusiones": [],
            "necesidades": [{
                "id": "NEC-001",
                "nombre": "Consultar saldo",
                "detalle": "Mostrar el saldo disponible",
                "entregables": ["Vista de saldo", "API de consulta"],
                "aplicaciones": ["IBS"],
                "criterios": ["Validar la cuenta", "Mostrar el saldo"],
            }, {
                "id": "NEC-002",
                "nombre": "Descargar movimientos",
                "detalle": "Exportar movimientos",
                "entregables": [],
                "aplicaciones": [],
                "criterios": [],
            }],
            "requisitosNoFuncionales": ["Cifrar la conexión"],
            "lenguaje": "Python",
            "frameworks": ["FastAPI", "React"],
            "basesDatos": ["PostgreSQL"],
            "herramientas": [],
            "integraciones": [],
            "riesgos": ["Demoras del proveedor; conservar la solicitud."],
            "observaciones": "",
        })

    def test_api_reporta_excel_danado_o_exceso_de_contexto_sin_inferencia(self):
        archivo = self.ruta / "largo.xlsx"
        libro = Workbook()
        libro.active.append(["Requerimientos", "Detalle verificable. " * 1000])
        libro.save(archivo)
        with TestClient(app) as cliente, patch("app.Services.extractor_documentos.solicitar_json") as inferencia:
            for contenido, mensaje in (
                (b"archivo danado", "no es un libro .xlsx válido"),
                (archivo.read_bytes(), "demasiado texto"),
            ):
                with self.subTest(mensaje=mensaje):
                    respuesta = cliente.post(
                        "/api/a1/documentos/extraer", files={"archivo": ("requisitos.xlsx", contenido)},
                    )
                    self.assertEqual(respuesta.status_code, 422)
                    self.assertIn(mensaje, respuesta.json()["detail"])
            inferencia.assert_not_called()

    def test_api_conserva_riesgos_y_restricciones_explicitos_en_cada_formato(self):
        lineas = [
            "Riesgos:", "1. Cargos duplicados; se requiere conciliación.", "2. Demora de proveedores.",
            "Restricciones:", "1. Solo cuentas activas.", "2. Solo aplicación móvil.",
            "Exclusiones:", "1. Pagos en efectivo.",
        ]
        archivos = {ext: self.ruta / f"proyecto.{ext}" for ext in ("xlsx", "docx", "pdf", "txt")}
        libro = Workbook()
        libro.active.append(["Riesgos Iniciales, Restricciones, Exclusiones u otros", None, "\n".join(lineas)])
        libro.save(archivos["xlsx"])
        word = Document()
        celdas = word.add_table(rows=1, cols=2).rows[0].cells
        celdas[0].text = "Riesgos Iniciales, Restricciones, Exclusiones u otros"
        celdas[1].text = "\n".join(lineas)
        word.save(archivos["docx"])
        with pymupdf.open() as documento:
            pagina = documento.new_page()
            pagina.insert_text((50, 40), "\n".join(lineas))
            documento.save(archivos["pdf"])
        archivos["txt"].write_text("\n".join(lineas), encoding="utf-8")

        with TestClient(app) as cliente, patch(
            "app.Services.extractor_documentos.solicitar_json",
            return_value='{"restricciones":{"restricciones":["Resumen del modelo"]}}',
        ):
            for extension, archivo in archivos.items():
                with self.subTest(formato=extension):
                    respuesta = cliente.post(
                        "/api/a1/documentos/extraer", params={"formato": "actual"},
                        files={"archivo": (archivo.name, archivo.read_bytes())},
                    )
                    self.assertEqual(respuesta.status_code, 200)
                    resultado = respuesta.json()
                    self.assertTrue(resultado["exito"], resultado)
                    self.assertEqual(resultado["datos"]["Restricciones o riesgos conocidos"], (
                        "Restricciones:\n- Solo cuentas activas.\n- Solo aplicación móvil.\n"
                        "Riesgos:\n- Cargos duplicados; se requiere conciliación.\n- Demora de proveedores."
                    ))
                    self.assertEqual(resultado["datos"]["Límites o exclusiones (¿qué no incluirá?)"], "Pagos en efectivo.")

    def test_extrae_riesgo_y_sus_metadatos_de_una_matriz_excel(self):
        archivo = self.ruta / "matriz.xlsx"
        libro = Workbook()
        libro.active.append(["ID", "Descripción del riesgo", "Impacto", "Mitigación"])
        libro.active.append(["R1", "Interrupción de la API", "Alto", "Añadir reintentos"])
        libro.active.append(["R2", "Pérdida de registros", "Medio", "Respaldar diariamente"])
        libro.save(archivo)
        with TestClient(app) as cliente, patch("app.Services.extractor_documentos.solicitar_json", return_value="{}"):
            respuesta = cliente.post(
                "/api/a1/documentos/extraer", params={"formato": "actual"},
                files={"archivo": (archivo.name, archivo.read_bytes())},
            )
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["datos"]["Restricciones o riesgos conocidos"], (
            "Riesgos:\n- Interrupción de la API | ID: R1 | Impacto: Alto | Mitigación: Añadir reintentos"
            "\n- Pérdida de registros | ID: R2 | Impacto: Medio | Mitigación: Respaldar diariamente"
        ))

    def test_word_con_secciones_y_matriz_no_depende_de_la_fila_generada_por_ollama(self):
        archivo = self.ruta / "solicitud.docx"
        word = Document()
        datos = word.add_table(rows=1, cols=4).rows[0].cells
        for celda, texto in zip(datos, ["Nombre del Proyecto:", "Portal", "Versión:", "1.0"]):
            celda.text = texto
        for texto in (
            "1. DESCRIPCIÓN", "Portal para registrar y consultar pagos.",
            "2. PROBLEMÁTICA", "Los pagos no tienen trazabilidad.",
            "3. OBJETIVO PRINCIPAL", "Registrar pagos autorizados.",
            "4. LISTA DE RESTRICCIONES",
        ):
            word.add_paragraph(texto)
        word.add_paragraph("Solo clientes activos; verificar identidad.", style="List Bullet")
        word.add_paragraph("Solo aplicación móvil.", style="List Bullet")
        word.add_paragraph("5. LISTA DE EXCLUSIONES")
        word.add_paragraph("Efectivo; incluye pagos contra entrega.", style="List Bullet")
        continuacion = word.add_paragraph(style="List Bullet")
        continuacion.add_run().add_break(WD_BREAK.PAGE)
        continuacion.add_run("Tarjetas de otros bancos.")
        word.add_paragraph("6. LISTA DE RIESGOS")
        riesgos = word.add_table(rows=2, cols=3)
        for fila, valores in zip(riesgos.rows, [
            ["ID", "Descripción del Riesgo", "Impacto"],
            ["R-1", "Cargos duplicados.", "Alto"],
        ]):
            for celda, texto in zip(fila.cells, valores):
                celda.text = texto
        word.add_paragraph("7. LISTA DE NECESIDADES POR REQUERIMIENTO")
        matriz = word.add_table(rows=2, cols=5)
        for fila, valores in zip(matriz.rows, [
            ["Nombre", "Detalle", "Entregables", "Aplicaciones Impactadas", "Criterios de Aceptación"],
            ["REQ-1:\nRegistrar pago", "Validar y registrar el pago.",
             "• Pantalla de pago\n• API de registro", "App", "Se genera un recibo."],
        ]):
            for celda, texto in zip(fila.cells, valores):
                celda.text = texto
        word.save(archivo)

        with TestClient(app) as cliente, patch(
            "app.Services.extractor_documentos.solicitar_json",
            return_value='{"alcance":"Registro de pagos","funcionales":[["Fila incompleta"]]}',
        ) as inferencia:
            respuesta = cliente.post(
                "/api/a1/documentos/extraer", params={"formato": "actual"},
                files={"archivo": (archivo.name, archivo.read_bytes())},
            )
        self.assertEqual(respuesta.status_code, 200)
        resultado = respuesta.json()
        self.assertTrue(resultado["exito"], resultado)
        self.assertEqual(resultado["datos"]["Nombre del proyecto"], "Portal")
        self.assertEqual(resultado["datos"]["Problema o necesidad que busca resolver"], "Los pagos no tienen trazabilidad.")
        self.assertEqual(resultado["datos"]["Entregables principales"], "- Pantalla de pago\n- API de registro")
        self.assertEqual(resultado["datos"]["Límites o exclusiones (¿qué no incluirá?)"],
                         "- Efectivo; incluye pagos contra entrega.\n- Tarjetas de otros bancos.")
        self.assertEqual(resultado["datos"]["Restricciones o riesgos conocidos"],
                         "Restricciones:\n- Solo clientes activos; verificar identidad.\n- Solo aplicación móvil.\n"
                         "Riesgos:\n- Cargos duplicados. | ID: R-1 | Impacto: Alto")
        self.assertIn("Nombre de la necesidad: REQ-1: Registrar pago",
                      resultado["datos"]["Requerimientos funcionales (¿qué hará el sistema?)"])
        self.assertIn("funcionales", inferencia.call_args.args[1]["messages"][0]["content"].split("Omítelos:")[1])
