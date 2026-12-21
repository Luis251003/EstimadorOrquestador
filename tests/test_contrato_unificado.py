"""Pruebas integrales del contrato unificado (camelCase) entre A1 y todos los agentes A2."""
import json
import tempfile
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from app.Agents.agente_testing import PESOS
from app.Services.proyectos import Repositorio, ServicioProyectos
from app.Services.repositorio_estimacion import RepositorioEstimacion
from app.Services.servicio_estimacion import ServicioEstimacion
from app.api import crear_app


_EXTRACCION_IA = json.dumps({
    "nombre": "Portal Bancario",
    "descripcion": "Portal web para consultar saldos y movimientos.",
    "objetivo": "Centralizar las consultas de clientes.",
    "problema": "Consultas lentas en canal manual.",
    "alcance": "Consulta de saldo y descarga de movimientos con pase controlado.",
    "entregables": ["API de consulta", "Portal web"],
    "exclusiones": ["Transferencias internacionales"],
    "funcionales": [[
        "Consultar saldo",
        "Mostrar el saldo disponible en tiempo real.",
        ["API de consulta"],
        ["Core Bancario"],
        "Validar cuenta activa.",
    ]],
    "no_funcionales": ["Cifrar en tránsito TLS 1.3", "Latencia p99 < 800 ms"],
    "lenguajes": "Python",
    "frameworks": ["FastAPI"],
    "base_datos": ["PostgreSQL"],
    "herramientas": ["OpenAPI"],
    "integraciones": ["Core Bancario"],
    "restricciones": {
        "restricciones": ["Solo cuentas activas."],
        "riesgos": ["Demoras en la API del Core Bancario."],
    },
    "observaciones": "Proyecto piloto bancario.",
})

_ESTIMACION_IA = {
    "requerimientos": [{
        "nombre": "Consultar saldo",
        "descripcion": "Devuelve el saldo disponible en tiempo real.",
        "codigo": "Simple",
        "funcional": "Promedio",
        "usabilidad": 2,
        "necesidad_origen": 1,
        "plataforma": "API",
    }]
}


class ContratoUnificadoApiTest(unittest.TestCase):
    def setUp(self):
        directorio = self.enterContext(tempfile.TemporaryDirectory())
        self.proveedor_a1 = Mock(return_value=_ESTIMACION_IA)
        servicio_proyectos = ServicioProyectos(Repositorio(f"{directorio}/proyectos.sqlite3"), lambda: None)
        servicio_estimacion = ServicioEstimacion(RepositorioEstimacion(directorio), self.proveedor_a1)
        self.app = crear_app(servicio_proyectos, servicio_estimacion)
        self.cliente = self.enterContext(TestClient(self.app))

    def test_health_y_cors_admiten_accept_header(self):
        salud = self.cliente.get("/api/health")
        self.assertEqual(salud.status_code, 200)
        self.assertEqual(salud.json(), {"status": "ok"})

        preflight = self.cliente.options(
            "/api/a1/documentos/extraer",
            headers={
                "Origin": "http://127.0.0.1:5175",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Accept, Content-Type",
            },
        )
        self.assertEqual(preflight.status_code, 200)
        self.assertEqual(preflight.headers.get("access-control-allow-origin"), "http://127.0.0.1:5175")

    def test_extraer_fallido_en_modo_estructurado_devuelve_error_http(self):
        with patch(
            "app.api_documentos.extraer_desde_documento",
            return_value={"exito": False, "error": "No se pudo conectar con Ollama.", "total_paginas": 1},
        ):
            res_503 = self.cliente.post(
                "/api/a1/documentos/extraer",
                files={"archivo": ("doc.txt", b"contenido")},
            )
        self.assertEqual(res_503.status_code, 503)
        self.assertIn("Ollama", res_503.json()["detail"])

        with patch(
            "app.api_documentos.extraer_desde_documento",
            return_value={"exito": False, "error": "Documento sin contenido reconocible.", "total_paginas": 1},
        ):
            res_422 = self.cliente.post(
                "/api/a1/documentos/extraer",
                files={"archivo": ("doc.txt", b"contenido")},
            )
            res_legacy = self.cliente.post(
                "/api/a1/documentos/extraer?formato=actual",
                files={"archivo": ("doc.txt", b"contenido")},
            )
        self.assertEqual(res_422.status_code, 422)
        self.assertEqual(res_legacy.status_code, 200)
        self.assertFalse(res_legacy.json()["exito"])

    def test_flujo_completo_a1_a_todos_los_endpoints_a2_con_mismo_payload_camel_case(self):
        # 1. Paso 1: Extraer documento (A1)
        with patch("app.Services.extractor_documentos.solicitar_json", return_value=_EXTRACCION_IA):
            r1 = self.cliente.post(
                "/api/a1/documentos/extraer",
                files={"archivo": ("proyecto.txt", b"Especificacion del portal bancario.")},
            )
        self.assertEqual(r1.status_code, 200, r1.text)
        analisis = r1.json()
        self.assertEqual(analisis["nombre"], "Portal Bancario")
        self.assertIn("requisitosNoFuncionales", analisis)
        self.assertIn("basesDatos", analisis)

        # 2. Paso 2: Generar requerimientos (A1) directo con salida de Paso 1
        r2 = self.cliente.post("/api/a1/estimaciones", json=analisis)
        self.assertEqual(r2.status_code, 201, r2.text)
        requerimientos = r2.json()
        self.assertEqual(len(requerimientos), 1)
        self.assertEqual(requerimientos[0]["necesidadId"], analisis["necesidades"][0]["id"])
        self.assertEqual(requerimientos[0]["complejidadCodigo"], "simple")

        recurso = r2.headers["Location"]
        r2_get = self.cliente.get(recurso)
        self.assertEqual(r2_get.status_code, 200)
        self.assertEqual(r2_get.json(), requerimientos)

        r2_legacy = self.cliente.get(recurso + "?formato=actual")
        self.assertEqual(r2_legacy.status_code, 200)
        self.assertIn("resultado", r2_legacy.json())

        r2_resume = self.cliente.post(recurso + "/reanudar")
        self.assertEqual(r2_resume.status_code, 200)
        self.assertEqual(r2_resume.json(), requerimientos)

        payload_a2 = {
            "baseDesarrollo": 4 / 0.115,
            "analisis": analisis,
            "requerimientos": requerimientos,
        }

        # 3a. /api/a2/factores/provisionales
        rf_prov = self.cliente.post("/api/a2/factores/provisionales", json=payload_a2)
        self.assertEqual(rf_prov.status_code, 200, rf_prov.text)
        self.assertEqual(set(rf_prov.json()), {"factores", "totales"})

        # 3b. /api/a2/factores/comunes/provisionales (unificado con totales)
        rf_com = self.cliente.post("/api/a2/factores/comunes/provisionales", json=payload_a2)
        self.assertEqual(rf_com.status_code, 200, rf_com.text)
        self.assertEqual(set(rf_com.json()), {"factores", "totales"})
        self.assertIn("comunes", rf_com.json()["totales"])

        # 3c. /api/a2/testing (acepta el mismo payload sin listas dummy obligatorias)
        eval_testing = {
            "criterios": {k: {"puntaje": 3, "evidencia": "REQ-001 Consultar saldo"} for k in PESOS},
            "uat1": "Certificar consulta de saldo.",
            "uat2": "Revalidar incidencias.",
            "regresion": {"estado": "incluida", "justificacion": "Validar regresión base.", "citaExclusion": None},
            "solapamiento": None,
        }
        with patch("app.Agents.agente_testing.obtener_cliente_ollama"), patch(
            "app.Agents.agente_testing.solicitar_json", return_value=json.dumps(eval_testing),
        ):
            rt = self.cliente.post("/api/a2/testing", json=payload_a2)
        self.assertEqual(rt.status_code, 200, rt.text)
        self.assertIn("totalHoras", rt.json())

        # 3d. /api/a2/estaticos-ito (acepta el mismo payload + catálogo por defecto + salida camelCase)
        def responder_f5(_cliente, solicitud, *_args, **_kwargs):
            lote = json.loads(solicitud["messages"][1]["content"])["factores_a_evaluar"]
            return json.dumps({
                "factores": [{
                    "id": item["id"],
                    "estado": "pendiente",
                    "nivel_esfuerzo": None,
                    "horas_desarrollo_sugeridas": None,
                    "horas_calidad_sugeridas": None,
                    "horas_etapas": None,
                    "justificacion": "Pendiente de confirmación de alcance operativo.",
                    "evidencia_id": None,
                    "cubierto_por": None,
                } for item in lote]
            })

        with patch("app.Agents.agente_factores_estaticos.obtener_cliente_ollama"), patch(
            "app.Agents.agente_factores_estaticos.solicitar_json", side_effect=responder_f5,
        ):
            rf5 = self.cliente.post("/api/a2/estaticos-ito", json=payload_a2)
        self.assertEqual(rf5.status_code, 200, rf5.text)
        cuerpo_f5 = rf5.json()
        self.assertEqual(set(cuerpo_f5), {"factores", "totales", "modeloUsado"})
        self.assertEqual(len(cuerpo_f5["factores"]), 19)
        primero = cuerpo_f5["factores"][0]
        self.assertEqual(
            set(primero),
            {"id", "estado", "nivelEsfuerzo", "horasDesarrollo", "horasCalidad",
             "horasEtapas", "horasTotales", "justificacion", "evidencia", "cubiertoPor"},
        )

        # 3e. /api/a2/riesgos (usa FactoresRequestDTO -> RiesgoResponseDTO)
        payload_riesgos = {
            "proyecto": {
                "nombre": analisis["nombre"],
                "descripcion": analisis["descripcion"],
                "objetivo": analisis["objetivo"],
                "alcance": analisis["alcance"],
                "exclusiones": analisis["exclusiones"],
                "restricciones": analisis["restricciones"],
                "riesgos": analisis["riesgos"],
                "requisitosNoFuncionales": analisis["requisitosNoFuncionales"],
                "lenguaje": analisis["lenguaje"],
                "frameworks": analisis["frameworks"],
                "basesDatos": analisis["basesDatos"],
                "herramientas": analisis["herramientas"],
                "integraciones": analisis["integraciones"],
                "necesidades": [
                    {
                        "id": n["id"],
                        "nombre": n["nombre"],
                        "detalle": n["detalle"],
                        "criterios": n["criterios"],
                        "aplicaciones": n["aplicaciones"],
                    }
                    for n in analisis["necesidades"]
                ],
            },
            "requerimientos": [
                {**req, "esfuerzo": 4 / 0.115} for req in requerimientos
            ],
            "resumen": {
                "totalRequerimientos": len(requerimientos),
                "horasDesarrolloTotal": 4 / 0.115,
            },
        }

        def responder_f6(_cliente, solicitud, *_args, **_kwargs):
            claves = solicitud["format"]["required"]
            valores = {clave: None for clave in claves}
            if "adicionales" in valores:
                valores["adicionales"] = []
            return json.dumps(valores)

        with patch("app.Agents.agente_riesgos.obtener_cliente_ollama"), patch(
            "app.Agents.agente_riesgos.solicitar_json", side_effect=responder_f6,
        ):
            rf6 = self.cliente.post("/api/a2/riesgos", json=payload_riesgos)
        self.assertEqual(rf6.status_code, 200, rf6.text)
        self.assertEqual(set(rf6.json()), {"riesgos"})
