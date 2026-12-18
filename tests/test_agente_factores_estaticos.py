import json
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.Agents.agente_factores_estaticos import generar_factores_estaticos, redondear_media_hora
from app.Schemas.esquema_factores_estaticos import EntradaF5
from app.api_factores import router


ALCANCE = "Preparar dos pases con rollback aprobado y aprovisionar SQL exclusivamente en certificación."
EXCLUSION = "No se requiere transferencia a mantenimiento."


def solicitud(id_factor, nombre, estructura="equipo"):
    return {"id": id_factor, "nombre": nombre, "categoria": "Operación", "estructura": estructura}


def entrada(factores):
    return {
        "analisis": {"nombre": "Conciliación", "alcance": ALCANCE, "exclusiones": [EXCLUSION]},
        "requerimientos": [
            {"codigo": "REQ-1", "nombre": "Conciliación diaria", "complejidad": "Complejo", "horas_base": 16},
            {"codigo": "REQ-2", "nombre": "Consulter informe", "complejidad": "Simple", "horas_base": 8},
        ],
        "horas_totales_requerimientos": 30,
        "trabajo_previo": [{"id": "F4:uat", "nombre": "Ejecución de UAT", "detalle": "Pruebas de aceptación cubiertas"}],
        "factores": factores,
    }


def decision(id_factor, **cambios):
    return {
        "id": id_factor, "estado": "estimado", "nivel_esfuerzo": "Medio",
        "horas_desarrollo_sugeridas": 3.75, "horas_calidad_sugeridas": 1.25,
        "horas_etapas": None, "cubierto_por": None,
        "justificacion": "Preparar dos pases y comprobar el plan de rollback.",
        "evidencia_id": "E2", **cambios,
    }


class AgenteF5Test(unittest.TestCase):
    def test_modelo_configurado_metricas_redondeo_no_duplicacion_y_disciplinas(self):
        datos = entrada([
            solicitud("cab", "CAB"),
            solicitud("prod", "Soporte a Implementación en producción y Ratificación"),
            solicitud("ito", "Soporte ITO - SQL", "etapas"),
            solicitud("uat", "Pruebas Usuarios"),
            solicitud("cierre", "Transferencia"),
            solicitud("misc", "Arquitectura Empresarial"),
        ])
        primer_lote = [
            decision("cab"),
            decision("prod", horas_desarrollo_sugeridas=500),
            decision("uat", estado="no_aplica", cubierto_por="F4:uat"),
            decision("cierre", estado="no_aplica", evidencia_id="E1"),
            decision("misc", evidencia_id="inventada por el modelo"),
        ]
        with (
            patch("app.Agents.agente_factores_estaticos.obtener_cliente_ollama") as cliente,
            patch("app.Agents.agente_factores_estaticos.obtener_modelo_estimacion", return_value="modelo-configurado"),
            patch("app.Agents.agente_factores_estaticos.solicitar_json",
                  side_effect=[json.dumps({"factores": primer_lote}),
                               json.dumps({"factores": [decision("ito", horas_etapas={"certificacion": 2.25})]})]) as solicitar,
        ):
            resultado = generar_factores_estaticos(EntradaF5.model_validate(datos))
        self.assertEqual(resultado.modeloUsado, "modelo-configurado")
        self.assertEqual([f.estado for f in resultado.factores],
                         ["estimado", "estimado", "estimado", "no_aplica", "no_aplica", "pendiente"])
        self.assertEqual([(f.horasDesarrollo, f.horasCalidad) for f in resultado.factores[:3]],
                         [(4, 1.5), (120, 0), (0, 0)])
        self.assertEqual(resultado.factores[2].horasEtapas, {"certificacion": 2.5})
        self.assertEqual(resultado.totales.model_dump(), {"desarrollo": 124, "calidad": 1.5, "ito": 2.5, "total": 128})
        self.assertEqual(solicitar.call_count, 2)
        self.assertIs(solicitar.call_args.args[0], cliente.return_value)
        primera = solicitar.call_args_list[0].args[1]
        detalle = json.loads(primera["messages"][1]["content"])
        self.assertEqual(detalle["requerimientos"]["horas_totales"], 30)
        self.assertEqual(detalle["requerimientos"]["media_h"], 12)
        self.assertEqual(detalle["requerimientos"]["mediana_h"], 12)
        self.assertEqual(detalle["requerimientos"]["complejidad"], {"Simple": 1, "Promedio": 0, "Complejo": 1})
        self.assertEqual(primera["options"]["temperature"], 0.15)

    def test_respuesta_parcial_preserva_filas_validas_y_no_confunde_pendiente_con_exclusion(self):
        datos = entrada([solicitud("a", "CAB"), solicitud("b", "Cierre"), solicitud("c", "Mesa CORE")])
        filas = [decision("a"), decision("b"), decision("b"), decision("desconocido"),
                 decision("c", estado="no_aplica", cubierto_por="F4:falso")]
        with (
            patch("app.Agents.agente_factores_estaticos.obtener_cliente_ollama"),
            patch("app.Agents.agente_factores_estaticos.solicitar_json", return_value=json.dumps({"factores": filas})),
        ):
            resultado = generar_factores_estaticos(EntradaF5.model_validate(datos))
        self.assertEqual([(f.estado, f.horasTotales) for f in resultado.factores],
                         [("estimado", 5.5), ("pendiente", 0), ("pendiente", 0)])

    def test_endpoint_reutiliza_los_errores_de_a2(self):
        app = FastAPI()
        app.include_router(router)
        cuerpo = entrada([solicitud("a", "CAB")])
        with (
            TestClient(app) as client,
            patch("app.Agents.agente_factores_estaticos.obtener_cliente_ollama"),
            patch("app.Agents.agente_factores_estaticos.solicitar_json") as solicitar,
        ):
            solicitar.return_value = json.dumps({"factores": [decision("a")]})
            respuesta = client.post("/api/a2/estaticos-ito", json=cuerpo)
            self.assertEqual(respuesta.status_code, 200)
            self.assertEqual(respuesta.json()["totales"]["total"], 5.5)
            self.assertEqual(client.post("/api/a2/estaticos-ito", json={**cuerpo, "factores": []}).status_code, 422)
            solicitar.side_effect = ConnectionError
            self.assertEqual(client.post("/api/a2/estaticos-ito", json=cuerpo).status_code, 503)

    def test_limites_del_redondeo_original(self):
        valores = (-1, float("nan"), float("inf"), 3.7, 3.75, 3.8, 200.0)
        self.assertEqual([redondear_media_hora(valor) for valor in valores], [0, 0, 0, 3.5, 4, 4, 120])
