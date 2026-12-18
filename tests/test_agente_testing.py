import json
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.Agents.agente_testing import EntradaTesting, Evaluacion, PESOS, calcular
from app.api_factores import router


ENTRADA = {
    "baseDesarrollo": 190.48,
    "analisis": {"nombre": "Cierre diario", "exclusiones": ["La regresión queda fuera del alcance"]},
    "requerimientos": [{"codigo": "REQ-001", "nombre": "Conciliar saldos", "complejidadCodigo": "complejo"}],
    "factores": [{"grupo": "comunes", "nombre": "Quality Control", "horasCalidad": 5}],
    "gestion": [{"etapa": "Pruebas Certificación", "dias": 8}],
    "estaticos": [{"nombre": "Pruebas Usuarios", "horasCalidad": 10}],
}


def evaluacion(puntajes):
    return {
        "criterios": {clave: {"puntaje": valor, "evidencia": "Evidencia de REQ-001"}
                      for clave, valor in zip(PESOS, puntajes, strict=True)},
        "uat1": "Certificar conciliación de saldos.",
        "uat2": "Reejecutar conciliación tras corregir defectos.",
        "regresion": {"estado": "incluida", "justificacion": "Verificar el cierre previo.", "citaExclusion": None},
        "solapamiento": "Pruebas Usuarios ya tiene 10 horas en F5.",
    }


class AgenteTestingTest(unittest.TestCase):
    def test_uat_permanece_fijo_cuando_cambia_el_riesgo_de_regresion(self):
        entrada = EntradaTesting.model_validate(ENTRADA)
        for puntajes, nivel, horas_regresion in (
            ((2, 1, 2, 2, 1, 2, 2, 2), "bajo", 10),
            ((3, 2, 4, 3, 3, 3, 3, 3), "medio", 24.8),
            ((4, 5, 5, 4, 4, 4, 4, 3), "alto", 50),
        ):
            with self.subTest(nivel=nivel):
                salida = calcular(entrada, Evaluacion.model_validate(evaluacion(puntajes)))
                uat1, uat2, regresion = salida.actividades
                self.assertEqual(salida.nivel, nivel)
                self.assertEqual((uat1.parametro, uat2.parametro, regresion.parametro), (33, 25, horas_regresion))
                self.assertEqual((uat1.metodo, uat2.metodo), ("desarrollo", "desarrollo"))
                self.assertAlmostEqual(uat1.horas, 62.8584)
                self.assertAlmostEqual(uat2.horas, 47.62)
                self.assertAlmostEqual(salida.totalHoras, uat1.horas + uat2.horas + regresion.horas)
                self.assertLessEqual(salida.rangoHoras[0], salida.totalHoras)
                self.assertGreaterEqual(salida.rangoHoras[1], salida.totalHoras)
                self.assertIn("Pruebas Usuarios", regresion.comentario)
                self.assertTrue(all(fila.equipo == "Calidad" for fila in salida.actividades))

    def test_suite_y_datos_incompletos(self):
        entrada = EntradaTesting.model_validate({**ENTRADA, "suiteRegresion": {
            "casosAfectados": 40, "minutosPorCaso": 30, "corridas": 2, "porcentajeAutomatizado": 50,
        }})
        salida = calcular(entrada, Evaluacion.model_validate(evaluacion((3, 3, 3, 3, 3, 3, None, None))))
        self.assertEqual(salida.actividades[2].horas, 20)
        self.assertAlmostEqual(salida.totalHoras, 130.4784)
        self.assertIn("Suite informada", salida.actividades[2].comentario)
        self.assertTrue(any("automatizacion, historial" in aviso for aviso in salida.avisos))

    def test_comentario_omite_la_frase_cortada_en_el_limite_del_modelo(self):
        datos = evaluacion((3,) * 8)
        frase = "El batch diario de REQ-001 debe certificarse."
        datos["uat1"] = f"{frase} {'Alcance de las pruebas de conciliación ' * 6}"[:220]
        salida = calcular(EntradaTesting.model_validate(ENTRADA), Evaluacion.model_validate(datos))
        self.assertIn(frase, salida.actividades[0].comentario)
        self.assertNotIn("Alcance de las pruebas", salida.actividades[0].comentario)

    def test_ruta_valida_modelo_y_exclusiones(self):
        app = FastAPI()
        app.include_router(router)
        datos = evaluacion((3,) * 8)
        datos["regresion"] = {"estado": "excluida", "justificacion": "Solo se requiere certificación.",
                              "citaExclusion": "La regresión queda fuera del alcance"}
        with TestClient(app) as client, patch("app.Agents.agente_testing.obtener_cliente_ollama"), patch(
            "app.Agents.agente_testing.solicitar_json", return_value=json.dumps(datos),
        ) as solicitar:
            respuesta = client.post("/api/a2/testing", json=ENTRADA)
            self.assertEqual(respuesta.status_code, 200)
            uat1, uat2, regresion = respuesta.json()["actividades"]
            self.assertEqual((uat1["parametro"], uat2["parametro"]), (33, 25))
            self.assertEqual(regresion["horas"], 0)
            self.assertFalse(regresion["aplica"])
            self.assertIn("No aplica", regresion["comentario"])
            contexto = json.loads(solicitar.call_args.args[1]["messages"][1]["content"])
            self.assertEqual(contexto["baseDesarrollo"], 190.48)
            self.assertEqual(contexto["F1_F2"][0]["nombre"], "Quality Control")
            self.assertEqual(contexto["F3"][0]["dias"], 8)
            self.assertEqual(contexto["F5"][0]["horasCalidad"], 10)
            datos["regresion"]["citaExclusion"] = "Texto inventado"
            solicitar.return_value = json.dumps(datos)
            self.assertEqual(client.post("/api/a2/testing", json=ENTRADA).status_code, 502)
            datos["criterios"]["funcional"]["puntaje"] = 9
            solicitar.return_value = json.dumps(datos)
            self.assertEqual(client.post("/api/a2/testing", json=ENTRADA).status_code, 502)
            self.assertEqual(client.post("/api/a2/testing", json={**ENTRADA, "requerimientos": []}).status_code, 422)
