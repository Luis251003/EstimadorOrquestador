import json
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.Agents.agente_factores import EntradaFactores, Evaluaciones, _contexto, calcular_factores
from app.api_factores import router


ENTRADA = {
    "baseDesarrollo": 190.48,
    "analisis": {"entregables": ["Guía operativa y expediente regulatorio"],
                 "exclusiones": ["Entrenamiento de usuario fuera de alcance"]},
    "requerimientos": [{"codigo": "REQ-001", "nombre": "Conciliar saldos", "descripcion": "Migración de tres fuentes"}],
}


def propuesta():
    return {
        "comunes": [
            {"clave": "documentacion", "nivel": 6, "desarrollo": 90, "fuente": "expediente regulatorio",
             "motivo": "Hay expediente multicanal con revisión de Calidad."},
            {"clave": "control_calidad", "nivel": 3, "desarrollo": 100, "fuente": "Conciliar saldos",
             "motivo": "Desarrollo revisará trazabilidad de varios entregables."},
            {"clave": "entrenamiento", "nivel": 0, "desarrollo": None, "fuente": "fuera de alcance",
             "motivo": "La capacitación quedó excluida del alcance."},
            {"clave": "rendimiento", "nivel": 0, "desarrollo": None, "fuente": "cita inventada",
             "motivo": "Suposición sin evidencia verificable."},
            {"clave": "seguridad", "nivel": 0, "desarrollo": None, "fuente": "fuera de alcance",
             "motivo": "Se reutilizó la exclusión de capacitación."},
        ],
        "especificos": [{"clave": "migracion", "nivel": 5, "desarrollo": 60, "fuente": "Migración de tres fuentes",
                         "motivo": "Desarrollo transforma las fuentes y Calidad concilia sus saldos."}],
    }


class AgenteFactoresTest(unittest.TestCase):
    def test_tope_individual_distinto_del_reparto_y_de_la_tasa_f2(self):
        entrada = EntradaFactores.model_validate(ENTRADA)
        salida = calcular_factores(entrada, Evaluaciones.model_validate(propuesta()), _contexto(entrada))
        self.assertEqual(len(salida.factores), 26)
        doc, control, entrenamiento, _, rendimiento = salida.factores[:5]
        self.assertEqual((doc.porcentajeBase, doc.porcentajeDesarrollo, doc.porcentajeCalidad), (5, 90, 10))
        self.assertTrue(doc.requiereRevision)
        self.assertIn("5 %", doc.aviso)
        self.assertEqual(control.porcentajeBase, 3)
        self.assertEqual((entrenamiento.estado, entrenamiento.porcentajeBase), ("no_aplica", 0))
        self.assertEqual((rendimiento.estado, rendimiento.porcentajeBase), ("aplica", 1))
        self.assertTrue(rendimiento.requiereRevision)
        self.assertEqual(salida.factores[5].porcentajeBase, 1)
        self.assertEqual(salida.totales["comunes"].pendientes, 0)
        self.assertEqual(salida.factores[14].porcentajeBase, 8)
        self.assertAlmostEqual(salida.totales["comunes"].horas, 190.48 * .11)
        self.assertAlmostEqual(salida.totales["especificos"].horasCalidad, 190.48 * .08 * .4)
        self.assertEqual(salida.totales["especificos"].pendientes, 19)

    def test_recupera_los_seis_porcentajes_sin_ollama(self):
        app = FastAPI()
        app.include_router(router)
        entrada = {**ENTRADA, "analisis": {**ENTRADA["analisis"],
                  "requisitosNoFuncionales": "Ejecutar pruebas de carga y comprobar latencia."}}
        with TestClient(app) as client, patch("app.Agents.agente_factores.obtener_cliente_ollama") as ollama:
            respuesta = client.post("/api/a2/factores/comunes/provisionales", json=entrada)
        ollama.assert_not_called()
        self.assertEqual(respuesta.status_code, 200)
        filas = respuesta.json()["factores"]
        self.assertEqual([fila["porcentajeBase"] for fila in filas], [2, 1, 0, 1, 3, 1])
        self.assertEqual(filas[2]["estado"], "no_aplica")
        self.assertAlmostEqual(filas[4]["horas"], 190.48 * .03)
        self.assertIn("Propuesta provisional", filas[4]["aviso"])

    def test_ruta_descarta_filas_invalidas_sin_perder_los_demas_factores(self):
        app = FastAPI()
        app.include_router(router)
        respuesta = propuesta()

        def solicitar_grupo(_, parametros, *_args, **_kwargs):
            claves = parametros["format"]["$defs"]["Evaluacion"]["properties"]["clave"]["enum"]
            return json.dumps({"evaluaciones": respuesta["comunes" if "control_calidad" in claves else "especificos"]})

        with TestClient(app) as client, patch("app.Agents.agente_factores.obtener_cliente_ollama"), patch(
            "app.Agents.agente_factores.solicitar_json", side_effect=solicitar_grupo,
        ):
            self.assertEqual(client.post("/api/a2/factores", json=ENTRADA).status_code, 200)
            respuesta["especificos"][0]["nivel"] = 6
            res = client.post("/api/a2/factores", json=ENTRADA)
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json()["totales"]["especificos"]["pendientes"], 20)
            respuesta = propuesta()
            respuesta["comunes"].append(respuesta["comunes"][0])
            res = client.post("/api/a2/factores", json=ENTRADA)
            self.assertEqual(res.status_code, 200)
            filas = res.json()["factores"]
            self.assertEqual(len(filas), 26)
            self.assertIn("Propuesta provisional", filas[0]["aviso"])
            self.assertEqual(filas[14]["porcentajeBase"], 8)
            self.assertEqual(client.post("/api/a2/factores", json={**ENTRADA, "baseDesarrollo": -1}).status_code, 422)
