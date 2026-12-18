import tempfile
import unittest
from unittest.mock import Mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api_estimacion import crear_router_estimacion
from app.Schemas.esquema_estimacion import DatosDocumento
from app.Services.repositorio_estimacion import RepositorioEstimacion
from app.Services.respuesta_extraccion import estructurar_extraccion
from app.Services.servicio_estimacion import ServicioEstimacion


_GENERACION = {"requerimientos": [{
    "nombre": "Consultar saldo",
    "descripcion": "Devuelve el saldo disponible.",
    "codigo": "Simple",
    "funcional": "Promedio",
    "usabilidad": 2,
    "necesidad_origen": 1,
    "plataforma": "API",
}]}


def _extraido(lenguaje):
    documento = DatosDocumento(
        nombre="Portal",
        descripcion="Permite consultar cuentas.",
        objetivo="Dar acceso al saldo disponible.",
        lenguajes=lenguaje,
        funcionales=(
            "Nombre de la necesidad: Consultar saldo\n"
            "Detalle: Mostrar el saldo disponible.\n"
            "Entregables: API de consulta\n"
            "Aplicaciones involucradas: IBS\n"
            "Criterios de aceptación: Validar la cuenta"
        ),
        restricciones="Restricciones:\n- Solo cuentas activas.\nRiesgos:\n- Demoras del proveedor.",
        no_funcionales="Cifrar la conexión.",
        base_datos="PostgreSQL",
    )
    return estructurar_extraccion(documento.model_dump())


class ContratoEstimacionApiTest(unittest.TestCase):
    def setUp(self):
        directorio = self.enterContext(tempfile.TemporaryDirectory())
        self.proveedor = Mock(return_value=_GENERACION)
        servicio = ServicioEstimacion(RepositorioEstimacion(directorio), self.proveedor)
        app = FastAPI()
        app.include_router(crear_router_estimacion(servicio))
        self.cliente = self.enterContext(TestClient(app))

    def test_recibe_la_extraccion_estructurada_y_devuelve_el_contrato_de_luis(self):

        analisis = _extraido("Python, Go")
        analisis["necesidades"][0]["id"] = "necesidad-personalizada"
        respuesta = self.cliente.post("/api/a1/estimaciones", json=analisis)
        self.assertEqual(respuesta.status_code, 201, respuesta.text)
        self.assertEqual(respuesta.json(), [{
            "codigo": "REQ-001",
            "nombre": "Consultar saldo",
            "descripcion": "Devuelve el saldo disponible.",
            "complejidadCodigo": "simple",
            "complejidadRequerimiento": "promedio",
            "usabilidad": 2,
            "necesidadId": "necesidad-personalizada",
            "lenguaje": "Python, Go",
            "plataforma": "API",
        }])
        guardada = self.cliente.get(respuesta.headers["Location"])
        self.assertEqual(guardada.json(), respuesta.json())
        self.assertEqual(self.cliente.get(
            respuesta.headers["Location"] + "?formato=detallado"
        ).status_code, 422)
        entrada, _ = self.proveedor.call_args.args
        self.assertEqual(entrada.funcionales, (
            "Consultar saldo\nMostrar el saldo disponible.\n"
            "Entregables:\nAPI de consulta\nAplicaciones:\nIBS\n"
            "Criterios de aceptación:\nValidar la cuenta"
        ))
        self.assertEqual(entrada.restricciones, "Restricción: Solo cuentas activas.\nRiesgo: Demoras del proveedor.")
        self.assertEqual(entrada.no_funcionales, "Cifrar la conexión.")
        self.assertEqual(entrada.base_datos, "PostgreSQL")

    def test_reanuda_en_formato_estructurado_y_admite_un_lenguaje_no_declarado(self):
        self.proveedor.side_effect = [ConnectionError("Ollama no disponible"), _GENERACION]
        pendiente = self.cliente.post("/api/a1/estimaciones", json=_extraido(""))
        self.assertEqual(pendiente.status_code, 502, pendiente.text)
        identificador = pendiente.json()["detail"]["id"]
        respuesta = self.cliente.post(f"/api/a1/estimaciones/{identificador}/reanudar?formato=estructurado")
        self.assertEqual(respuesta.status_code, 200, respuesta.text)
        self.assertEqual(respuesta.json()[0]["lenguaje"], "No especificado")
        self.assertEqual(respuesta.json()[0]["necesidadId"], "NEC-001")
        self.assertEqual(self.proveedor.call_count, 2)

    def test_post_rechaza_el_formato_clasico_de_entrada(self):
        respuesta = self.cliente.post("/api/a1/estimaciones", json={
            "nombre": "Portal",
            "descripcion": "Permite consultar cuentas.",
            "objetivo": "Dar acceso al saldo disponible.",
            "funcionales": "Consultar saldo",
            "lenguajes": "Python",
        })
        self.assertEqual(respuesta.status_code, 422, respuesta.text)
