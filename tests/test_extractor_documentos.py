import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.Config.configuracion import obtener_modelo, obtener_modelo_documentos
from app.Services.extractor_documentos import extraer_desde_documento


FUNCIONALES = "Requerimientos funcionales (¿qué hará el sistema?)"
RESTRICCIONES = "Restricciones o riesgos conocidos"


class ExtraccionFormatoJsonTest(unittest.TestCase):
    def extraer(self, respuesta):
        with (
            patch("app.Services.extractor_documentos.LectorDocumentos.extraer_a_markdown_por_paginas",
                  return_value=[{"pagina": 1, "contenido": "Documento de prueba"}]),
            patch("app.Services.extractor_documentos.obtener_cliente_ollama") as cliente,
        ):
            cliente.return_value.chat.return_value = SimpleNamespace(message=SimpleNamespace(content=json.dumps(respuesta)))
            resultado = extraer_desde_documento("ejemplo.txt")
            opciones = cliente.return_value.chat.call_args.kwargs
            self.assertEqual(opciones["format"], "json")
            self.assertFalse(opciones["think"])
            self.assertEqual(opciones["options"]["num_thread"], 12)
            self.assertEqual(opciones["keep_alive"], "15m")
            cliente.return_value.close.assert_not_called()
            return resultado

    def test_separa_bibliotecas_ml_de_lenguajes_sin_inferir_python(self):
        casos = [
            ("XGBoost, LightGBM", "", "", "XGBoost; LightGBM"),
            ("Python y LightGBM; XGBoost", "xgboost", "Python", "xgboost; LightGBM"),
            ("C++", "Qt", "C++", "Qt"),
        ]
        for lenguajes, frameworks, lenguaje_esperado, frameworks_esperados in casos:
            with self.subTest(lenguajes=lenguajes):
                resultado = self.extraer({"lenguajes": lenguajes, "frameworks": frameworks})
                self.assertTrue(resultado["exito"])
                self.assertEqual(resultado["datos"]["Lenguajes de programación"], lenguaje_esperado)
                self.assertEqual(resultado["datos"]["Frameworks y librerías"], frameworks_esperados)

    def test_modelo_de_documentos_se_configura_por_separado(self):
        with patch.dict(os.environ, {"OLLAMA_MODEL": "qwen2.5:7b", "OLLAMA_MODEL_DOCUMENTOS": " qwen2.5:3b "}):
            self.assertEqual(obtener_modelo_documentos(), "qwen2.5:3b")
            self.assertEqual(obtener_modelo(), "qwen2.5:7b")
        with patch.dict(os.environ, {"OLLAMA_MODEL": "qwen2.5:7b", "OLLAMA_MODEL_DOCUMENTOS": " "}):
            self.assertEqual(obtener_modelo_documentos(), "qwen2.5:7b")

    def test_usa_campos_literales_de_una_ficha_pdf(self):
        paginas = [
            {"pagina": 1, "contenido": (
                "Nombre del proyecto: Radar de taller\n\n"
                "Descripción del proyecto: Registro de herramientas\n"
                "disponibles para los turnos.\n\n"
                "Lenguajes de programación: Java"
            )},
            {"pagina": 2, "contenido": "Consultar las herramientas disponibles."},
        ]
        with (
            patch("app.Services.extractor_documentos.LectorDocumentos.extraer_a_markdown_por_paginas", return_value=paginas),
            patch("app.Services.extractor_documentos.solicitar_json", return_value='{"funcionales":["Consultar herramientas","["]}') as inferencia,
        ):
            resultado = extraer_desde_documento("proyecto.pdf")
        self.assertTrue(resultado["exito"])
        self.assertEqual(resultado["datos"]["Lenguajes de programación"], "Java")
        self.assertEqual(resultado["datos"]["Descripción"], "Registro de herramientas disponibles para los turnos.")
        self.assertEqual(resultado["datos"][FUNCIONALES], "Nombre de la necesidad: Consultar herramientas")
        self.assertIn("Omítelos: nombre, descripcion, lenguajes", inferencia.call_args.args[1]["messages"][0]["content"])

    def test_excel_con_ficha_y_matriz_explicitas_conserva_todas_las_necesidades(self):
        paginas = [
            {"pagina": 1, "contenido": (
                "### Hoja: Ficha\nNombre del proyecto\tPuertos\n"
                "Descripción del proyecto\tRegistro de equipos.\n"
                "Problema o necesidad que busca resolver\tDatos dispersos.\n"
                "Objetivo principal\tConsolidar registros.\n"
                "Alcance del proyecto\tConsola de equipos.\n"
                "Entregables principales\tConsulta de equipos <br> Reporte de inventario\nLenguajes de programación\tPython\n"
                "Integraciones\tSistema de inventario <br> API de consulta"
            )},
            {"pagina": 2, "contenido": (
                "### Hoja: Necesidades\nDetalle\tNombre de la necesidad\tEntregables\tAplicación\tCriterios de aceptación\n"
                "Localizar por código\tBuscar equipo\tConsulta\tConsola\tRespeta permisos\n"
                "Mostrar los totales\tGenerar inventario\tReporte CSV"
            )},
        ]
        with (
            patch("app.Services.extractor_documentos.LectorDocumentos.extraer_a_markdown_por_paginas", return_value=paginas),
            patch("app.Services.extractor_documentos.solicitar_json") as inferencia,
        ):
            resultado = extraer_desde_documento("proyecto.xlsx")
        inferencia.assert_not_called()
        self.assertTrue(resultado["exito"])
        self.assertEqual(len(resultado["datos"]), 16)
        self.assertEqual(resultado["datos"]["Entregables principales"], "Consulta de equipos\nReporte de inventario")
        self.assertEqual(resultado["datos"]["Integraciones con otros sistemas"], "Sistema de inventario\nAPI de consulta")
        texto = resultado["datos"][FUNCIONALES]
        self.assertIn("Nombre de la necesidad: Buscar equipo\nDetalle: Localizar por código\nEntregables: Consulta", texto)
        self.assertIn("Criterios de aceptación: Respeta permisos", texto)
        self.assertIn("Nombre de la necesidad: Generar inventario\nDetalle: Mostrar los totales\nEntregables: Reporte CSV", texto)

        paginas.append({"pagina": 3, "contenido": "### Hoja: Anexo\nRevisión manual de incidencias."})
        with (
            patch("app.Services.extractor_documentos.LectorDocumentos.extraer_a_markdown_por_paginas", return_value=paginas),
            patch("app.Services.extractor_documentos.solicitar_json", return_value='{"funcionales":["Revisar incidencias"]}') as inferencia,
        ):
            extraer_desde_documento("proyecto.xlsx")
        inferencia.assert_called_once()

    def test_conserva_la_seccion_funcional_pdf_si_declara_cada_entregable(self):
        paginas = [
            {"pagina": 1, "contenido": "Nombre del proyecto: Puertos\n\nObjetivo principal: Registrar equipos\n\nLenguajes de programación: Java"},
            {"pagina": 2, "contenido": (
                "Requerimientos funcionales\n\n"
                "Alarmas: Avisar en menos de 2 horas. Entregable:\nSistema de avisos.\n\n"
                "Permisos: Separar roles. Entregable: Control de acceso."
            )},
        ]
        with (
            patch("app.Services.extractor_documentos.LectorDocumentos.extraer_a_markdown_por_paginas", return_value=paginas),
            patch("app.Services.extractor_documentos.solicitar_json", return_value='{"funcionales":["Ejemplo del modelo"]}') as inferencia,
        ):
            resultado = extraer_desde_documento("proyecto.pdf")
        self.assertEqual(len(resultado["datos"]), 16)
        self.assertIn("Detalle: Avisar en menos de 2 horas.", resultado["datos"][FUNCIONALES])
        self.assertIn("Nombre de la necesidad: Permisos", resultado["datos"][FUNCIONALES])
        self.assertNotIn("Ejemplo del modelo", resultado["datos"][FUNCIONALES])
        self.assertIn("Omítelos: nombre, objetivo, lenguajes, funcionales", inferencia.call_args.args[1]["messages"][0]["content"])

    def test_excel_por_bloques_no_pide_al_modelo_repetir_las_listas_explicitas(self):
        encabezado = "#\tNecesidad Funcional\t\tAplicaciones Impactadas\tCriterio de aceptación"
        paginas = [{"pagina": 1, "contenido": "\n".join([
            "### Hoja: Ficha",
            "Restricciones y riesgos\tRestricciones: <br> 1. Solo móvil. <br> Riesgos: <br> 1. Pagos duplicados.",
            encabezado, "1\tNecesidad\tRegistrar pago\tApp\tValida el importe. <br> Confirma el registro.",
            "\tDetalle\tEl cliente registra un pago.", "\t\tSe valida la moneda.",
            "\tEntregable\tPantalla de pago <br> API de registro",
            encabezado, "2\tNecesidad\tConsultar pago\tApp\tMuestra el estado.",
            "\tDetalle\tEl cliente consulta el estado.", "\tEntregable\tPantalla de consulta",
        ])}]
        with (
            patch("app.Services.extractor_documentos.LectorDocumentos.extraer_a_markdown_por_paginas", return_value=paginas),
            patch("app.Services.extractor_documentos.solicitar_json", return_value='{"nombre":"Portal"}') as inferencia,
        ):
            resultado = extraer_desde_documento("proyecto.xlsx")
        self.assertTrue(resultado["exito"])
        self.assertIn("Omítelos: restricciones, funcionales", inferencia.call_args.args[1]["messages"][0]["content"])
        funcionales = resultado["datos"][FUNCIONALES]
        self.assertIn("Detalle: El cliente registra un pago. Se valida la moneda.", funcionales)
        self.assertIn("Entregables: Pantalla de pago; API de registro", funcionales)
        self.assertIn("Criterios de aceptación: Valida el importe.; Confirma el registro.", funcionales)
        self.assertEqual(funcionales.count("Nombre de la necesidad:"), 2)
        self.assertEqual(resultado["datos"][RESTRICCIONES], "Restricciones:\n- Solo móvil.\nRiesgos:\n- Pagos duplicados.")

    def test_organiza_objetos_de_qwen_sin_perder_los_campos(self):
        resultado = self.extraer({
            "Nombre del proyecto": "Reservas",
            FUNCIONALES: {
                "Reservar un turno": {
                    "Detalle": "Seleccionar un horario libre.",
                    "Entregables": ["Formulario", "Confirmación"],
                    "Aplicaciones involucradas": "Portal web",
                    "Criterios de aceptación": ["El horario ocupado no se muestra."],
                },
                "Consultar agenda": "Mostrar los horarios.",
            },
            RESTRICCIONES: {
                "Restricciones": "Solo el municipio puede publicar turnos.",
                "Riesgos": ["Interrupción del servicio de identidad."],
            },
        })
        self.assertTrue(resultado["exito"])
        datos = resultado["datos"]
        self.assertEqual(len(datos), 16)
        self.assertTrue(all(isinstance(valor, str) for valor in datos.values()))
        self.assertEqual(datos[FUNCIONALES], (
            "Nombre de la necesidad: Reservar un turno\n"
            "Detalle: Seleccionar un horario libre.\n"
            "Entregables: Formulario; Confirmación\n"
            "Aplicaciones involucradas: Portal web\n"
            "Criterios de aceptación: El horario ocupado no se muestra.\n\n"
            "Nombre de la necesidad: Consultar agenda\nDetalle: Mostrar los horarios."
        ))
        self.assertEqual(datos[RESTRICCIONES], (
            "Restricciones: Solo el municipio puede publicar turnos.\n"
            "Riesgos:\n- Interrupción del servicio de identidad."
        ))
        self.assertEqual(datos["Lenguajes de programación"], "")

    def test_conserva_texto_y_campos_vacios(self):
        resultado = self.extraer({FUNCIONALES: "- Mostrar horarios.", RESTRICCIONES: {}})
        self.assertEqual(resultado["datos"][FUNCIONALES], "- Mostrar horarios.")
        self.assertEqual(resultado["datos"][RESTRICCIONES], "")

    def test_requerimientos_en_lista_conserva_funciones_independientes(self):
        resultado = self.extraer({FUNCIONALES: [
            {
                "nombre": "Cargar ventas",
                "detalle": "Leer el CSV.",
                "entregables": ["Tabla de ventas"],
                "aplicaciones": [],
                "criterios": ["Las columnas obligatorias están presentes."],
            },
            {
                "nombre": "Calcular indicadores",
                "detalle": "Sumar ingresos y costos.",
                "entregables": ["Totales"],
            },
        ]})
        self.assertTrue(resultado["exito"])
        texto = resultado["datos"][FUNCIONALES]
        self.assertIn("Nombre de la necesidad: Cargar ventas\nDetalle: Leer el CSV.", texto)
        self.assertIn("\n\nNombre de la necesidad: Calcular indicadores\nDetalle: Sumar ingresos y costos.", texto)
        self.assertIn("Criterios de aceptación: Las columnas obligatorias están presentes.", texto)
        self.assertNotIn("Aplicaciones involucradas:", texto)

    def test_convierte_filas_compactas_sin_cambiar_sus_campos(self):
        resultado = self.extraer({FUNCIONALES: [
            ['Cargar CSV', 'Lee ventas.', 'Tabla de ventas', 'carga.py', 'UTF-8; columnas obligatorias'],
            ['Generar gráficos', 'Guarda dos PNG.', 'Dos PNG', '', ''],
        ]})
        self.assertTrue(resultado['exito'])
        texto = resultado['datos'][FUNCIONALES]
        self.assertIn('Aplicaciones involucradas: carga.py', texto)
        self.assertIn('Criterios de aceptación: UTF-8; columnas obligatorias', texto)
        self.assertIn('Nombre de la necesidad: Generar gráficos', texto)
        invalida = self.extraer({FUNCIONALES: [['Cargar CSV', 'Lee ventas.']]})
        self.assertFalse(invalida['exito'])

    def test_acepta_filas_con_campos_opcionales_omitidos_y_entregables_en_lista(self):
        resultado = self.extraer({FUNCIONALES: [
            ["Cargar CSV", "Lee ventas.", ["Pantalla de carga", "Tabla de ventas"]],
            ["Exportar", "Genera reporte.", "Archivo CSV", None, ["Incluye los totales"]],
        ]})
        self.assertTrue(resultado["exito"])
        self.assertIn("Entregables: Pantalla de carga; Tabla de ventas", resultado["datos"][FUNCIONALES])
        self.assertIn("Criterios de aceptación: Incluye los totales", resultado["datos"][FUNCIONALES])

    def test_las_observaciones_de_una_necesidad_se_incorporan_al_detalle(self):
        resultado = self.extraer({FUNCIONALES: [
            {'nombre': 'Exportar', 'detalle': 'Guardar CSV.', 'observaciones': 'Usar UTF-8.'},
        ]})
        self.assertIn('Detalle: Guardar CSV. Usar UTF-8.', resultado['datos'][FUNCIONALES])

    def test_normaliza_listas_de_texto_en_campos_de_lista(self):
        resultado = self.extraer({
            "Frameworks y librerías": ["pandas", " NumPy ", ""],
            "Lenguajes de programación": ["Python"],
            "Base de datos": [],
            "Integraciones con otros sistemas": ["Plataforma ITSM (ServiceNow, Jira)", "API de inventario; red interna"],
            RESTRICCIONES: ["Sin conexión", "Una moneda"],
        })
        self.assertTrue(resultado["exito"])
        datos = resultado["datos"]
        self.assertEqual(datos["Frameworks y librerías"], "pandas; NumPy")
        self.assertEqual(datos["Lenguajes de programación"], "Python")
        self.assertEqual(datos["Base de datos"], "")
        self.assertEqual(datos["Integraciones con otros sistemas"], "- Plataforma ITSM (ServiceNow, Jira)\n- API de inventario; red interna")
        self.assertEqual(datos[RESTRICCIONES], "Sin conexión; Una moneda")

    def test_devuelve_cada_entregable_principal_en_su_propia_linea(self):
        resultado = self.extraer({
            "entregables": ["Manual de registro, consulta y edición", "API de pagos; versión móvil", ""],
        })
        self.assertTrue(resultado["exito"])
        self.assertEqual(
            resultado["datos"]["Entregables principales"],
            "- Manual de registro, consulta y edición\n- API de pagos; versión móvil",
        )

    def test_rechaza_estructuras_malformadas(self):
        casos = {FUNCIONALES: {"Consultar": {"Detalle": 7}}, "Frameworks y librerías": [{"nombre": "pandas"}],
                 "Nombre del proyecto": ["Ventas"]}
        for campo, valor in casos.items():
            with self.subTest(campo=campo):
                resultado = self.extraer({campo: valor})
                self.assertFalse(resultado["exito"])
                self.assertNotIn("datos", resultado)
