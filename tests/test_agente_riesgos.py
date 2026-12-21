import json
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from httpx import ReadTimeout

from app.Agents.agente_riesgos import _Candidato, _contexto, consolidar
from app.Schemas.esquema_factores_entrada import FactoresRequestDTO
from app.Schemas.esquema_riesgos import EvaluacionRiesgoIA
from app.Services.cliente_ollama import LimiteRespuestaOllama
from app.Services.consideraciones_documento import leer_consideraciones
from app.api_factores import router


ENTRADA = {
    "proyecto": {
        "nombre": "Portal de clientes",
        "descripcion": "Portal web para clientes con pagos en línea.",
        "objetivo": "Centralizar la consulta y pago de servicios.",
        "alcance": "Web responsiva e integración con pasarela de pagos.",
        "exclusiones": ["No se requiere VPN"],
        "restricciones": ["Solo cuentas activas."],
        "riesgos": ["La API del proveedor podría retrasarse"],
        "requisitosNoFuncionales": ["Latencia menor a 2 segundos."],
        "lenguaje": "Python",
        "frameworks": ["FastAPI"],
        "basesDatos": ["PostgreSQL"],
        "herramientas": ["OpenAPI"],
        "integraciones": ["Pasarela Externa"],
        "necesidades": [
            {
                "id": "NEC-001",
                "nombre": "Integrar pagos",
                "detalle": "Conectar con pasarela externa",
                "criterios": ["Responder en menos de 2 segundos"],
                "aplicaciones": ["Pasarela Externa"],
            }
        ],
    },
    "requerimientos": [
        {
            "codigo": "REQ-001",
            "nombre": "Integrar pagos",
            "descripcion": "Conectar servicio con API externa de pagos.",
            "complejidadCodigo": "promedio",
            "complejidadRequerimiento": "complejo",
            "usabilidad": 2,
            "lenguaje": "Python",
            "necesidadId": "NEC-001",
            "plataforma": "API",
            "esfuerzo": 52.2,
        }
    ],
    "resumen": {
        "totalRequerimientos": 1,
        "horasDesarrolloTotal": 52.2,
    },
}


def eval_ia(
    id_riesgo,
    *,
    estado="con_esfuerzo",
    fuente="A-riesgos-1",
    cita="API del proveedor",
    horas=None,
    justificacion="Contingencia por dependencia de proveedor externo.",
):
    return EvaluacionRiesgoIA.model_validate({
        "id": id_riesgo,
        "estado": estado,
        "fuente": fuente,
        "cita": cita,
        "horas": horas,
        "justificacion": justificacion,
    })


class AgenteRiesgosTest(unittest.TestCase):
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

    def test_contexto_lee_necesidades_requerimientos_y_resumen(self):
        datos = FactoresRequestDTO.model_validate(ENTRADA)
        ctx = _contexto(datos)
        self.assertIn("CU-1", ctx["fuentes"])
        self.assertIn("Responder en menos de 2 segundos", ctx["fuentes"]["CU-1"])
        self.assertIn("Pasarela Externa", ctx["fuentes"]["CU-1"])
        self.assertIn("REQ-001", ctx["fuentes"])
        self.assertIn("esfuerzo 52.2 h", ctx["fuentes"]["REQ-001"])
        self.assertEqual(ctx["resumen"], {"totalRequerimientos": 1, "horasDesarrolloTotal": 52.2})

    def test_salida_exacta_riesgo_response_dto_en_dos_llamadas(self):
        llamadas = []

        def responder(_cliente, solicitud, *_args, **_kwargs):
            llamadas.append(solicitud)
            datos = json.loads(solicitud["messages"][1]["content"])
            if "catalogo" in datos:
                return self.seleccion(solicitud, ["dependencia-externa"])
            self.assertNotIn("trabajoPrevio", datos)
            self.assertEqual(datos["resumen"], {"totalRequerimientos": 1, "horasDesarrolloTotal": 52.2})
            return json.dumps({
                "riesgos": [{
                    "id": "dependencia-externa",
                    "estado": "con_esfuerzo",
                    "fuente": "A-riesgos-1",
                    "cita": "API del proveedor",
                    "horas": {"gestion": 0, "desarrollo": 10, "calidad": 0, "ito": 0},
                    "justificacion": "Contingencia por dependencia de APIs externas. Se reservan 10 h en Desarrollo.",
                }]
            })

        salida = self.llamar_api(responder)
        self.assertEqual(len(llamadas), 2)
        self.assertEqual(set(salida), {"riesgos"})
        self.assertEqual(len(salida["riesgos"]), 1)

        fila = salida["riesgos"][0]
        self.assertEqual(set(fila), {"nombre", "horas", "justificacion"})
        self.assertEqual(fila["nombre"], "Dependencia externa")
        self.assertEqual(fila["horas"], {"gestion": 0.0, "desarrollo": 10.0, "calidad": 0.0, "ito": 0.0})
        self.assertIn("10 h en Desarrollo", fila["justificacion"])

    def test_estima_cuatro_riesgos_en_un_lote_y_redondea_a_un_decimal(self):
        candidatos = ["errores-existentes", "conflictos", "dependencia-externa", "transferencia"]
        llamadas_estimacion = []

        def responder(_cliente, solicitud, *_args, **_kwargs):
            datos = json.loads(solicitud["messages"][1]["content"])
            if "catalogo" in datos:
                return self.seleccion(solicitud, candidatos)
            llamadas_estimacion.append(datos["riesgos_a_evaluar"])
            horas_por_id = {
                "errores-existentes": {"gestion": 0, "desarrollo": 8.0, "calidad": 0, "ito": 0},
                "conflictos": {"gestion": 2.0, "desarrollo": 0, "calidad": 0, "ito": 0},
                "dependencia-externa": {"gestion": 0, "desarrollo": 10.25, "calidad": 0, "ito": 0},
                "transferencia": {"gestion": 0, "desarrollo": 2.0, "calidad": 0, "ito": 0},
            }
            return json.dumps({
                "riesgos": [
                    {
                        "id": item["id"],
                        "estado": "con_esfuerzo",
                        "fuente": "A-riesgos-1",
                        "cita": "API del proveedor",
                        "horas": horas_por_id[item["id"]],
                        "justificacion": f"Contingencia para {item['nombre']}.",
                    }
                    for item in datos["riesgos_a_evaluar"]
                ]
            })

        salida = self.llamar_api(responder)
        self.assertEqual(len(llamadas_estimacion), 1)
        self.assertEqual(len(llamadas_estimacion[0]), 4)
        dep = next(r for r in salida["riesgos"] if r["nombre"] == "Dependencia externa")
        self.assertEqual(dep["horas"]["desarrollo"], 10.3)

    def test_tabla_documentada_preserva_mitigacion_y_reintenta_fila_fallida(self):
        pagina = {"contenido": "\n".join([
            "| ID | Descripción del Riesgo | Nivel / Impacto | Plan de Mitigación |",
            "| --- | --- | --- | --- |",
            "| R-1 | Demora de la API | Alto | Ejecutar pruebas de caché ante interrupciones. |",
            "| R-2 | Flujo sin certificar | Medio | Realizar pruebas adicionales de validación. |",
        ])}
        extraidos = leer_consideraciones([pagina])
        datos_entrada = {
            **ENTRADA,
            "proyecto": {**ENTRADA["proyecto"], "riesgos": extraidos["riesgos"]},
        }
        solicitudes_estimacion = []

        def responder(_cliente, solicitud, *_args, **_kwargs):
            datos = json.loads(solicitud["messages"][1]["content"])
            if "catalogo" in datos:
                return self.seleccion(solicitud, [])
            solicitudes_estimacion.append(datos)
            filas = datos["riesgos_a_evaluar"]
            if len(filas) == 2:
                return json.dumps({
                    "riesgos": [
                        {"id": filas[0]["id"], "estado": "invalido"},
                        {
                            "id": filas[1]["id"],
                            "estado": "con_esfuerzo",
                            "fuente": "A-riesgos-2",
                            "cita": "Flujo sin certificar",
                            "horas": {"gestion": 0, "desarrollo": 0, "calidad": 4.0, "ito": 0},
                            "justificacion": "Pruebas adicionales de validación para reducir el riesgo.",
                        },
                    ]
                })
            return json.dumps({
                "riesgos": [{
                    "id": filas[0]["id"],
                    "estado": "con_esfuerzo",
                    "fuente": "A-riesgos-1",
                    "cita": "Demora de la API",
                    "horas": {"gestion": 0, "desarrollo": 0, "calidad": 2.0, "ito": 1.0},
                    "justificacion": "Pruebas de caché ante interrupciones en Calidad (2 h) e ITO (1 h).",
                }]
            })

        salida = self.llamar_api(responder, entrada=datos_entrada)
        self.assertEqual(len(solicitudes_estimacion), 2)
        self.assertIn("Ejecutar pruebas de caché", solicitudes_estimacion[0]["riesgos_a_evaluar"][0]["mitigacion"])
        self.assertEqual(len(salida["riesgos"]), 2)
        primero, segundo = salida["riesgos"]
        self.assertEqual(primero["horas"], {"gestion": 0.0, "desarrollo": 0.0, "calidad": 2.0, "ito": 1.0})
        self.assertEqual(segundo["horas"], {"gestion": 0.0, "desarrollo": 0.0, "calidad": 4.0, "ito": 0.0})

    def test_no_aplica_solo_con_exclusion_explicita(self):
        datos = FactoresRequestDTO.model_validate(ENTRADA)
        ctx = _contexto(datos)
        candidatos = [
            _Candidato(id="accesos-vpn", clave="accesos-vpn", nombre="Accesos VPN / conexión remota", fuente="A-exclusiones-1"),
            _Candidato(id="conflictos", clave="conflictos", nombre="Manejo y resolución de conflictos", fuente="A-riesgos-1"),
        ]
        evaluaciones = {
            "accesos-vpn": eval_ia("accesos-vpn", estado="no_aplica", fuente="A-exclusiones-1", cita="No se requiere VPN"),
            "conflictos": eval_ia("conflictos", estado="no_aplica", fuente="A-riesgos-1", cita="API del proveedor"),
        }
        salida = consolidar(candidatos, evaluaciones, ctx)
        por_nombre = {r.nombre: r for r in salida.riesgos}
        self.assertNotIn("Accesos VPN / conexión remota", por_nombre)
        self.assertIn("Manejo y resolución de conflictos", por_nombre)
        self.assertEqual(por_nombre["Manejo y resolución de conflictos"].horas.total, 0.0)
        self.assertIn("exclusión explícita", por_nombre["Manejo y resolución de conflictos"].justificacion)

    def test_divide_seleccion_truncada_y_tolera_timeout_conservando_otros_riesgos(self):
        lotes = []

        def responder(_cliente, solicitud, *_args, **_kwargs):
            datos = json.loads(solicitud["messages"][1]["content"])
            if "catalogo" in datos:
                lotes.append([fila[0] for fila in datos["catalogo"]])
                if len(lotes) == 1:
                    raise LimiteRespuestaOllama("Truncada")
                return self.seleccion(solicitud, ["retraso-terceros", "dependencia-externa"])
            filas = datos["riesgos_a_evaluar"]
            if len(filas) == 2:
                raise ReadTimeout("Timeout en lote")
            if filas[0]["id"] == "retraso-terceros":
                raise ReadTimeout("Timeout individual")
            return json.dumps({
                "riesgos": [{
                    "id": "dependencia-externa",
                    "estado": "con_esfuerzo",
                    "fuente": "A-riesgos-1",
                    "cita": "API del proveedor",
                    "horas": {"gestion": 0, "desarrollo": 6, "calidad": 0, "ito": 0},
                    "justificacion": "Ajuste de integración ante retraso externo.",
                }]
            })

        salida = self.llamar_api(responder)
        self.assertEqual(lotes[0], lotes[1] + lotes[2])
        self.assertEqual(len(lotes[0]), 21)
        self.assertEqual(len(salida["riesgos"]), 2)
        por_nombre = {r["nombre"]: r for r in salida["riesgos"]}
        self.assertEqual(por_nombre["Retraso de terceros"]["horas"], {"gestion": 0.0, "desarrollo": 0.0, "calidad": 0.0, "ito": 0.0})
        self.assertIn("estimación manual", por_nombre["Retraso de terceros"]["justificacion"])
        self.assertEqual(por_nombre["Dependencia externa"]["horas"], {"gestion": 0.0, "desarrollo": 6.0, "calidad": 0.0, "ito": 0.0})

    def test_valida_campos_extra_en_factores_request(self):
        with self.assertRaises(ValidationError):
            FactoresRequestDTO.model_validate({**ENTRADA, "campoInventado": 123})
        with self.assertRaises(ValidationError):
            FactoresRequestDTO.model_validate({
                **ENTRADA,
                "proyecto": {**ENTRADA["proyecto"], "extraProyecto": True},
            })
