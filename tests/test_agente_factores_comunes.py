import copy
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx import ConnectError, ReadTimeout
from ollama import ResponseError

from app.Agents.agente_testing import EntradaTesting, _contexto
from app.api_factores import router


RUTA = "/api/a2/factores-comunes"
AGENTE = "app.Agents.agente_factores_comunes"
ENTRADA = {
    "proyecto": {
        "objetivo": "  Entregar reportes a Operaciones.  ",
        "alcance": "Dos exportaciones y un manual de operación.",
        "lenguaje": "Python",
        "integraciones": ["Almacén de datos"],
    },
    "requerimientos": [{
        "codigo": "R1",
        "nombre": "Exportar reportes",
        "descripcion": "Generar dos exportaciones y un manual.",
        "complejidadCodigo": "medio",
        "complejidadRequerimiento": "simple",
        "usabilidad": "alta",
        "lenguaje": "Python",
        "plataforma": "Web",
    }],
    "catalogo": [
        {
            "id": "manual-operativo",
            "nombre": "Manual de operación",
            "descripcion": "Documentación del flujo de exportación.",
            "criterios": {
                "ninguno": "No hay manual.",
                "bajo": "Actualizar un manual.",
                "medio": "Redactar un manual.",
                "alto": "Redactar varios manuales.",
            },
        },
        {
            "id": "traslado-fisico",
            "nombre": "Traslado de equipos",
            "descripcion": "Traslados entre sedes.",
            "criterios": {
                "ninguno": "No se documentan traslados.",
                "bajo": "Trasladar un equipo.",
                "medio": "Trasladar varios equipos de una sede.",
                "alto": "Trasladar equipos de distintas sedes.",
            },
        },
    ],
}
SALIDA = {"factores": [
    {"factorId": "manual-operativo", "justificacion": "El alcance incluye redactar un manual de operación.", "nivel": "medio"},
    {"factorId": "traslado-fisico", "justificacion": "El alcance no describe traslados de equipos.", "nivel": "ninguno"},
]}


class AgenteFactoresComunesTest(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(router)
        self.cliente = self.enterContext(TestClient(app))
        self.ollama = self.enterContext(patch(f"{AGENTE}.obtener_cliente_ollama")).return_value
        self.enterContext(patch(f"{AGENTE}.obtener_modelo_estimacion", return_value="qwen3:1.7b"))
        self.contexto = self.enterContext(patch(
            f"{AGENTE}.opciones_inferencia", return_value={"temperature": 0, "num_ctx": 8192},
        ))

    def responder(self, contenido, motivo="stop"):
        self.ollama.chat.return_value = SimpleNamespace(
            done=True, done_reason=motivo, message=SimpleNamespace(content=contenido),
        )

    def test_catalogo_dinamico_y_respuesta_ordenada(self):
        self.responder(json.dumps({"factores": SALIDA["factores"][::-1]}))
        respuesta = self.cliente.post(RUTA, json=ENTRADA)
        self.assertEqual(respuesta.status_code, 200, respuesta.text)
        self.assertEqual(respuesta.json(), SALIDA)
        self.assertEqual(list(respuesta.json()["factores"][0]), ["factorId", "justificacion", "nivel"])

        llamada = self.ollama.chat.call_args.kwargs
        self.assertEqual(llamada["model"], "qwen3:1.7b")
        contexto = json.loads(llamada["messages"][1]["content"])
        self.assertEqual(contexto["catalogo"], ENTRADA["catalogo"])
        self.assertEqual(contexto["requerimientos"], ENTRADA["requerimientos"])
        self.assertEqual(contexto["proyecto"]["objetivo"], "Entregar reportes a Operaciones.")
        esquema = llamada["format"]
        lista = esquema["properties"]["factores"]
        self.assertEqual((lista["minItems"], lista["maxItems"]), (2, 2))
        self.assertEqual(
            esquema["$defs"]["FactorEvaluadoAgente"]["properties"]["factorId"]["enum"],
            ["manual-operativo", "traslado-fisico"],
        )

    def test_rechaza_entrada_invalida_antes_de_invocar_ollama(self):
        casos = [
            ("catálogo duplicado", {"catalogo": [ENTRADA["catalogo"][0]] * 2}),
            ("código duplicado", {"requerimientos": ENTRADA["requerimientos"] * 2}),
            ("requerimientos vacíos", {"requerimientos": []}),
            ("campo extra", {"baseDesarrollo": 50}),
            ("complejidad de A1 sin adaptar", {"requerimientos": [
                {**ENTRADA["requerimientos"][0], "complejidadCodigo": "promedio"},
            ]}),
            ("usabilidad de A1 sin adaptar", {"requerimientos": [
                {**ENTRADA["requerimientos"][0], "usabilidad": 3},
            ]}),
            ("texto extenso", {"proyecto": {**ENTRADA["proyecto"], "objetivo": "x" * 2001}}),
            ("criterio vacío", {"catalogo": [
                {**ENTRADA["catalogo"][0], "criterios": {**ENTRADA["catalogo"][0]["criterios"], "bajo": "  "}},
            ]}),
        ]
        for nombre, cambios in casos:
            with self.subTest(nombre=nombre):
                respuesta = self.cliente.post(RUTA, json={**ENTRADA, **cambios})
                self.assertEqual(respuesta.status_code, 422, respuesta.text)
        self.ollama.chat.assert_not_called()

    def test_rechaza_respuesta_invalida_o_incompleta(self):
        primera, segunda = SALIDA["factores"]
        casos = [
            ("faltante", [primera]),
            ("duplicado", [primera, primera]),
            ("desconocido", [primera, {**segunda, "factorId": "extra"}]),
            ("nivel inválido", [primera, {**segunda, "nivel": "muy alto"}]),
            ("justificación breve", [primera, {**segunda, "justificacion": "Corta."}]),
            ("cálculo adicional", [primera, {**segunda, "horas": 10}]),
        ]
        for nombre, factores in casos:
            with self.subTest(nombre=nombre):
                self.responder(json.dumps({"factores": factores}))
                self.assertEqual(self.cliente.post(RUTA, json=ENTRADA).status_code, 502)
        for contenido, motivo in (("sin JSON", "stop"), (json.dumps(SALIDA), "length")):
            with self.subTest(motivo=motivo):
                self.responder(contenido, motivo)
                self.assertEqual(self.cliente.post(RUTA, json=ENTRADA).status_code, 502)

    def test_errores_del_proveedor(self):
        for error, codigo in (
            (ReadTimeout("timeout"), 504),
            (ConnectError("sin conexión"), 503),
            (ResponseError("modelo no encontrado", 404), 503),
        ):
            with self.subTest(error=error):
                self.ollama.chat.side_effect = error
                self.assertEqual(self.cliente.post(RUTA, json=ENTRADA).status_code, codigo)

    def test_catalogo_maximo_y_limite_de_contexto(self):
        entrada = copy.deepcopy(ENTRADA)
        ids = [f"factor-{i}" for i in range(30)]
        entrada["catalogo"] = [{**entrada["catalogo"][0], "id": identificador} for identificador in ids]
        salida = {"factores": [{**SALIDA["factores"][0], "factorId": identificador} for identificador in ids]}
        self.ollama.chat.side_effect = self.responder_por_lote

        respuesta = self.cliente.post(RUTA, json=entrada)
        self.assertEqual(respuesta.status_code, 200, respuesta.text)
        self.assertEqual(respuesta.json(), salida)
        self.assertGreater(self.ollama.chat.call_count, 1)

        self.ollama.chat.reset_mock()
        self.contexto.return_value["num_ctx"] = 4096
        entrada["proyecto"]["alcance"] = "x" * 2000
        respuesta = self.cliente.post(RUTA, json=entrada)
        self.assertEqual(respuesta.status_code, 413, respuesta.text)
        self.ollama.chat.assert_not_called()

    def responder_por_lote(self, **parametros):
        ids = parametros["format"]["$defs"]["FactorEvaluadoAgente"]["properties"]["factorId"]["enum"]
        contenido = {"factores": [{**SALIDA["factores"][0], "factorId": id_factor} for id_factor in reversed(ids)]}
        return SimpleNamespace(done=True, done_reason="stop", message=SimpleNamespace(content=json.dumps(contenido)))

    def test_catalogo_del_pdf_y_handoff_al_calculo_y_testing(self):
        respuesta = self.cliente.get(f"{RUTA}/catalogo")
        self.assertEqual(respuesta.status_code, 200, respuesta.text)
        catalogo = respuesta.json()
        self.assertEqual([factor["id"] for factor in catalogo], [f"FAC0{n}" for n in range(1, 7)])
        for factor in catalogo:
            self.assertEqual(set(factor), {"id", "nombre", "descripcion", "criterios"})
            self.assertEqual(set(factor["criterios"]), {"ninguno", "bajo", "medio", "alto"})

        self.ollama.chat.side_effect = self.responder_por_lote
        respuesta = self.cliente.post(RUTA, json={**ENTRADA, "catalogo": catalogo})
        self.assertEqual(respuesta.status_code, 200, respuesta.text)
        self.assertEqual([fila["factorId"] for fila in respuesta.json()["factores"]], [f["id"] for f in catalogo])
        self.assertGreater(self.ollama.chat.call_count, 1)

        entrada_estimacion = {
            "baseDesarrollo": 200, "analisis": ENTRADA["proyecto"], "requerimientos": ENTRADA["requerimientos"],
        }
        self.ollama.chat.reset_mock()
        with patch("app.Agents.agente_factores.obtener_cliente_ollama"), patch(
            "app.Agents.agente_factores.solicitar_json", return_value='{"evaluaciones":[]}',
        ) as evaluar_especificos:
            factores = self.cliente.post("/api/a2/factores", json={
                **entrada_estimacion, "evaluacionComunes": respuesta.json(),
            })
        self.assertEqual(factores.status_code, 200, factores.text)
        self.ollama.chat.assert_not_called()
        evaluar_especificos.assert_called_once()
        self.assertIn("solo F2", evaluar_especificos.call_args.args[1]["messages"][0]["content"])
        self.assertEqual([fila["porcentaje"] for fila in factores.json()["comunes"]], [6, 8, 5, 7, 5, 5])
        self.assertEqual(factores.json()["comunes"][0]["reparto"], {"desarrollo": 90, "calidad": 10})
        self.assertTrue(all(fila["reparto"] == {"desarrollo": 100, "calidad": 0} for fila in factores.json()["comunes"][1:]))

        entrada_testing = EntradaTesting.model_validate({**entrada_estimacion, "factores": factores.json()})
        contexto = json.loads(_contexto(entrada_testing))
        self.assertAlmostEqual(contexto["F1_F2"][0]["horasCalidad"], 1.2)

    def test_calculo_rechaza_evaluacion_de_un_catalogo_ajeno_o_incompleto(self):
        entrada = {
            "baseDesarrollo": 200, "analisis": ENTRADA["proyecto"], "requerimientos": ENTRADA["requerimientos"],
            "evaluacionComunes": SALIDA,
        }
        respuesta = self.cliente.post("/api/a2/factores", json=entrada)
        self.assertEqual(respuesta.status_code, 422, respuesta.text)
        self.ollama.chat.assert_not_called()
