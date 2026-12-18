import json
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import ReadTimeout
from pydantic import ValidationError

from app.Agents.agente_riesgos import EntradaRiesgos, EvaluacionRiesgos, _contexto, consolidar
from app.Services.cliente_ollama import LimiteRespuestaOllama
from app.Services.consideraciones_documento import leer_consideraciones
from app.api_factores import router


ENTRADA = {
    "analisis": {"riesgos": ["La API del proveedor podría retrasarse"], "exclusiones": ["No se requiere VPN"]},
    "requerimientos": [{"codigo": "REQ-001", "nombre": "Integrar pagos"}],
    "trabajoPrevio": [{"id": "F4:uat", "nombre": "Certificar el flujo"}],
    "esfuerzoPrevio": 1049.1,
}


def actividad(clave, disciplina, horas, cantidad=1, **otros):
    return {"clave": clave, "nombre": clave, "disciplina": disciplina, "cantidad": cantidad,
            "unidad": "sesión", "horasPorUnidad": horas, "fundamento": "Duración estimada de una sesión de trabajo.", **otros}


def riesgo(clave, actividades=(), **otros):
    return {"clave": clave, "causa": "Demora del proveedor.", "efecto": "Puede bloquear la integración.",
            "evidencia": {"fuente": "A-riesgos-1", "cita": "API del proveedor"}, "componentes": ["REQ-001"],
            "probabilidad": 3, "impacto": 4, "justificacion": "Contingencia del flujo de pagos.",
            "actividades": list(actividades), "previas": [], **otros}


def calcular(riesgos, no_aplica=(), entrada=ENTRADA):
    datos = EntradaRiesgos.model_validate(entrada)
    propuesta = EvaluacionRiesgos.model_validate({"riesgos": riesgos, "noAplica": list(no_aplica)})
    return consolidar(datos, propuesta, _contexto(datos))


class AgenteRiesgosTest(unittest.TestCase):
    def test_tabla_documentada_preserva_mitigacion_y_horas_estimables_con_datos_pendientes(self):
        pagina = {"contenido": "\n".join([
            "| ID | Descripción del Riesgo | Nivel / Impacto | Plan de Mitigación |",
            "| --- | --- | --- | --- |",
            "| R-1 | Demora de la API | Alto | Ejecutar pruebas de caché ante interrupciones. |",
            "| R-2 | Flujo sin certificar | Medio | Certificar el flujo. |",
        ])}
        extraidos = leer_consideraciones([pagina])
        datos = {**ENTRADA, "analisis": extraidos}
        solicitudes = []

        def responder(_cliente, solicitud, *_args, **_kwargs):
            entrada = json.loads(solicitud["messages"][1]["content"])
            if "catalogo" in entrada:
                return self.seleccion(solicitud, [])
            solicitudes.append(entrada)
            if len(entrada["riesgos"]) == 2:
                return json.dumps({
                    "A-riesgos-1": {"actividades": [], "justificacion": "Error de formato."},
                    "A-riesgos-2": {"previas": ["F4:uat"], "justificacion": "Certificación ya prevista."},
                })
            actividades = [
                {"nombre": "Validar caché", "disciplina": "calidad", "horas": 2, "fundamento": "Una prueba controlada."},
                {"nombre": "Activar caché", "disciplina": "ito", "horas": 1, "fundamento": "Un entorno de prueba."},
            ]
            return json.dumps({"A-riesgos-1": {"actividades": actividades,
                                             "justificacion": "Prueba de contingencia ante demoras.",
                                             "faltante": "Confirmar fecha de la prueba."}})

        resultado = self.llamar_api(responder, entrada=datos)
        self.assertEqual(len(solicitudes), 2)
        self.assertEqual(list(solicitudes[0]["riesgos"]), ["A-riesgos-1", "A-riesgos-2"])
        self.assertEqual(list(solicitudes[1]["riesgos"]), ["A-riesgos-1"])
        self.assertIn("Ejecutar pruebas de caché", solicitudes[0]["riesgos"]["A-riesgos-1"]["mitigacion"])
        fila = resultado["riesgos"][0]
        self.assertEqual(fila["impacto"], "Alto")
        self.assertEqual(fila["estado"], "con_esfuerzo")
        self.assertEqual(fila["horas"], {"gestion": 0, "desarrollo": 0, "calidad": 2, "ito": 1})
        self.assertEqual(fila["horasTotales"], 3)
        self.assertEqual(resultado["totales"]["esfuerzoAcumulado"], 1052.1)
        self.assertIn("Dato por confirmar", fila["comentarios"])
        self.assertEqual(resultado["riesgos"][1]["estado"], "sin_esfuerzo")

    def test_catalogo_completo_pendiente_y_exclusion_no_se_muestran(self):
        salida = calcular([], [{"clave": "accesos-vpn", "evidencia": {"fuente": "A-exclusiones-1", "cita": "No se requiere VPN"}}])
        self.assertEqual(salida.riesgos, [])
        self.assertEqual(len(salida.evaluacionCatalogo), 21)
        self.assertEqual(salida.evaluacionCatalogo["accesos-vpn"], "no_aplica")
        self.assertEqual(salida.evaluacionCatalogo["sme"], "pendiente_evaluacion")
        self.assertEqual(salida.totales.esfuerzoAcumulado, 1049.1)

    def test_horas_directas_por_disciplina_y_total_acumulado(self):
        salida = calcular([riesgo("dependencia-externa", [
            actividad("escalar", "gestion", 1, 2), actividad("simular", "desarrollo", 6),
            actividad("validar", "calidad", 2),
        ])])
        self.assertEqual(salida.riesgos[0].horas, {"gestion": 2, "desarrollo": 6, "calidad": 2, "ito": 0})
        self.assertEqual(salida.riesgos[0].horasTotales, 10)
        self.assertEqual(salida.totales.esfuerzoAcumulado, 1059.1)

    def test_reconcilia_las_22_h_de_desarrollo_del_excel_sin_usarlas_como_base(self):
        casos = [("errores-existentes", 8), ("conflictos", 2), ("dependencia-externa", 10), ("transferencia", 2)]
        salida = calcular([riesgo(clave, [actividad(clave, "desarrollo", horas)]) for clave, horas in casos])
        self.assertEqual(salida.totales.disciplinas, {"gestion": 0, "desarrollo": 22, "calidad": 0, "ito": 0})
        self.assertEqual(salida.totales.conEsfuerzo, 4)

    def test_separa_cero_real_de_pendiente_y_conserva_riesgo_adicional(self):
        salida = calcular([
            riesgo("dependencia-externa", previas=["F4:uat"]),
            riesgo("adicional", nombre="Cargos repetidos", faltante="Confirmar volumen de reintentos."),
        ])
        cubierto, pendiente = salida.riesgos
        self.assertEqual(cubierto.horasTotales, 0)
        self.assertIsNone(pendiente.horasTotales)
        self.assertTrue(pendiente.id.startswith("f6-adicional-"))
        self.assertIn("Confirmar volumen", pendiente.comentarios)
        self.assertTrue(pendiente.requiereRevision)
        self.assertEqual((salida.totales.identificados, salida.totales.sinEsfuerzo, salida.totales.pendientes), (2, 1, 1))
        self.assertEqual(salida.totales.esfuerzoAcumulado, 1049.1)

    def test_no_duplica_trabajo_previo_ni_contingencias_compartidas(self):
        previa = actividad("verificar", "calidad", 7, nombre="Certificar el flujo")
        compartida = actividad("preparar-espejo", "ito", 2.1)
        salida = calcular([
            riesgo("dependencia-externa", [previa, compartida]),
            riesgo("enlace-servidores", [{**compartida, "nombre": "Configurar entorno alterno"}]),
            riesgo("cobertura", [actividad("acompanar", "calidad", 3, cubiertaPor="F4:uat")]),
        ])
        self.assertEqual([fila.horasTotales for fila in salida.riesgos], [2.1, 0, 0])
        self.assertEqual(salida.riesgos[0].actividades[0].referencia, "F4:uat")
        self.assertEqual(salida.riesgos[1].actividades[0].referencia, "dependencia-externa")
        self.assertEqual(salida.totales.esfuerzoRiesgos, 2.1)

    def test_horas_invalidas_y_evidencia_no_verificable(self):
        for horas in (-1, float("inf"), "2", 0, 0.25):
            with self.subTest(horas=horas), self.assertRaises(ValidationError):
                calcular([riesgo("dependencia-externa", [actividad("trabajo", "gestion", horas)])])
        with self.assertRaisesRegex(ValueError, "cita"):
            calcular([riesgo("dependencia-externa", evidencia={"fuente": "A-riesgos-1", "cita": "cita inventada"})])

    def test_api_exige_estructura_y_disponibiliza_resultado_en_formato_de_la_pestana(self):
        propuesta = riesgo("dependencia-externa", [actividad("ajustar", "desarrollo", 6)])
        solicitudes = []
        def responder(_cliente, solicitud, *_args, **_kwargs):
            solicitudes.append(solicitud)
            if len(solicitudes) == 1:
                return self.seleccion(solicitud, ["dependencia-externa"])
            return json.dumps({"riesgos": [propuesta]})
        datos = self.llamar_api(responder)
        fila = datos["riesgos"][0]
        self.assertTrue(fila["esIA"])
        self.assertEqual(fila["nombre"], "Dependencia externa")
        self.assertEqual(fila["actividades"][0]["horas"], 6)
        self.assertIn("F4:uat", solicitudes[1]["messages"][1]["content"])
        self.assertEqual(len(datos["evaluacionCatalogo"]), 21)
        self.assertEqual(len(solicitudes), 2)

    def seleccion(self, solicitud, candidatos):
        claves = solicitud["format"]["required"]
        valores = {clave: "A-riesgos-1" if clave in candidatos else None for clave in claves}
        if "adicionales" in valores:
            valores["adicionales"] = []
        return json.dumps(valores)

    def llamar_api(self, responder, entrada=ENTRADA):
        app = FastAPI()
        app.include_router(router)
        with TestClient(app) as cliente, patch("app.Agents.agente_riesgos.obtener_cliente_ollama"), patch(
            "app.Agents.agente_riesgos.solicitar_json", side_effect=responder,
        ):
            respuesta = cliente.post("/api/a2/riesgos", json=entrada)
            self.assertEqual(respuesta.status_code, 200, respuesta.text)
            return respuesta.json()

    def test_api_conserva_todos_los_hallazgos_y_no_inventa_horas(self):
        propuestas = {
            "dependencia-externa": riesgo("dependencia-externa", [actividad("simular", "Desarrollo", "6,0", cantidad="1")],
                evidencia={"fuente": "referencia mal copiada", "cita": "API del proveedor"}, componentes=["req-001", "REQ-999"]),
            "retraso-terceros": riesgo("retraso-terceros", [actividad("coordinar", "gestion", -2)]),
            "conflictos": riesgo("conflictos", justificacion="La integración no requiere un conector nuevo."),
            "correo": riesgo("correo", evidencia={"fuente": "A-riesgos-1", "cita": "correo inexistente"}),
        }
        intentos = []
        def responder(_cliente, solicitud, *_args, **_kwargs):
            datos = json.loads(solicitud["messages"][1]["content"])
            if "catalogo" in datos:
                return self.seleccion(solicitud, propuestas)
            intentos.append(datos["clave"])
            return json.dumps({"riesgos": [propuestas[datos["clave"]]]})
        datos = self.llamar_api(responder)
        filas = {fila["id"]: fila for fila in datos["riesgos"]}
        self.assertEqual(set(filas), set(propuestas))
        self.assertEqual(filas["dependencia-externa"]["horas"]["desarrollo"], 6)
        self.assertEqual(filas["dependencia-externa"]["componentes"], ["REQ-001"])
        self.assertEqual(filas["dependencia-externa"]["evidencia"]["fuente"], "A-riesgos-1")
        for clave in ("retraso-terceros", "conflictos", "correo"):
            self.assertEqual(filas[clave]["estado"], "pendiente_estimacion")
            self.assertIsNone(filas[clave]["horasTotales"])
        self.assertTrue(datos["avisos"])
        self.assertEqual(datos["totales"]["esfuerzoAcumulado"], 1055.1)
        self.assertEqual(intentos.count("correo"), 2)
        self.assertEqual(len(intentos), 5)

    def test_api_divide_seleccion_truncada_y_recupera_solo_la_ficha_fallida(self):
        lotes, fichas = [], []
        def responder(_cliente, solicitud, *_args, **_kwargs):
            datos = json.loads(solicitud["messages"][1]["content"])
            if "catalogo" in datos:
                lotes.append([fila[0] for fila in datos["catalogo"]])
                if len(lotes) == 1:
                    raise LimiteRespuestaOllama("Truncada")
                return self.seleccion(solicitud, ["retraso-terceros", "dependencia-externa"])
            clave = datos["clave"]
            fichas.append(clave)
            if clave == "dependencia-externa" and fichas.count(clave) == 1:
                raise LimiteRespuestaOllama("Truncada")
            return json.dumps({"riesgos": [riesgo(clave, faltante="Validar acceso al proveedor.")]})
        datos = self.llamar_api(responder)
        self.assertEqual(lotes[0], lotes[1] + lotes[2])
        self.assertEqual(len(lotes[0]), 21)
        self.assertEqual(fichas, ["retraso-terceros", "dependencia-externa", "dependencia-externa"])
        self.assertEqual(datos["totales"]["pendientes"], 2)
        self.assertFalse(datos["avisos"])

    def test_timeout_en_una_ficha_conserva_el_resultado_de_las_demas(self):
        def responder(_cliente, solicitud, *_args, **_kwargs):
            datos = json.loads(solicitud["messages"][1]["content"])
            if "catalogo" in datos:
                return self.seleccion(solicitud, ["retraso-terceros", "dependencia-externa"])
            if datos["clave"] == "retraso-terceros":
                raise ReadTimeout("Tiempo agotado")
            return json.dumps({"riesgos": [riesgo("dependencia-externa", [actividad("simular", "desarrollo", 6)])]})
        datos = self.llamar_api(responder)
        self.assertEqual(datos["totales"]["pendientes"], 1)
        self.assertEqual(datos["totales"]["esfuerzoRiesgos"], 6)
        self.assertEqual(datos["totales"]["esfuerzoAcumulado"], 1055.1)
