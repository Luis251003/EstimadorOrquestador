import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from ollama import ResponseError
from pydantic import ValidationError

from app.Agents.agente_estimacion import generar
from app.Config.reglas_estimacion import cargar_reglas
from app.Schemas.esquema_estimacion import Entrada
from app.Services.calculo_estimacion import calcular
from app.Services.cliente_ollama import LimiteRespuestaOllama, solicitar_json


class AgenteEstimacionTest(unittest.TestCase):
    def setUp(self):
        self.reglas = cargar_reglas()
        self.entrada = Entrada(
            nombre="Ventas", descripcion="Aplicación en consola", objetivo="Resumir ventas",
            funcionales="Calcular totales y generar gráficos", lenguajes="Python",
        )
        self.fila = ["Totales", "Sumar ingresos por mes", "S", "P", 2]
        self.ollama = self.enterContext(patch("app.Agents.agente_estimacion.obtener_cliente_ollama"))
        self.solicitar = self.enterContext(patch("app.Agents.agente_estimacion.solicitar_json"))
        self.enterContext(patch.dict("os.environ", {
            "OLLAMA_NUM_CTX": "8192", "OLLAMA_MODEL_DOCUMENTOS": "", "OLLAMA_MODEL_ESTIMACION": "",
        }))
        self.solicitar.return_value = json.dumps({"r": [self.fila]})

    def test_salida_compacta_conserva_el_contrato_y_la_productividad(self):
        generacion = generar(self.entrada, self.reglas)
        req = generacion.requerimientos[0]
        self.assertEqual((req.codigo, req.funcional, req.usabilidad), ("Simple", "Promedio", 2))
        resultado, avisos = calcular(generacion, self.reglas)
        fila = resultado["Requerimientos"][0]
        self.assertEqual(fila["Tamaño total"], 4)
        self.assertAlmostEqual(fila["Esfuerzo programado (horas)"], 4 / 0.115)
        self.assertEqual(avisos, [])
        parametros = self.solicitar.call_args.args[1]
        self.assertEqual(parametros["format"], "json")
        self.assertEqual(parametros["options"]["num_ctx"], 2048)
        entrada = json.loads(parametros["messages"][1]["content"])
        self.assertEqual(entrada["funcionales"], self.entrada.funcionales)
        self.assertNotIn("observaciones", entrada)

    def test_vincula_componentes_por_referencia_y_devuelve_su_contexto_tecnico(self):
        entrada = self.entrada.model_copy(update={"funcionales": "Necesidad #1\nREQ-17: Validar transacciones"})
        self.solicitar.return_value = json.dumps({"r": [
            ["Servicio de scoring", "Calcula el puntaje", "P", "S", 2, "REQ-17", "A", ["SHAP", "SHAP"]],
            ["Job de revisión", "Recalcula el puntaje", "P", "S", 2, "Necesidad #1", "I"],
            ["Revisar datos", "Valida los datos", "S", "S", 1, 99, "Desconocida"],
        ]})
        salida, _ = calcular(generar(entrada, self.reglas), self.reglas)
        servicio, job, sin_origen = salida["Requerimientos"]
        self.assertEqual((servicio["Necesidad de origen"], servicio["Plataforma"], servicio["Tecnologías"]),
                         (1, "API", ["SHAP"]))
        self.assertEqual((job["Necesidad de origen"], job["Plataforma"]), (1, "Proceso interno"))
        self.assertNotIn("Necesidad de origen", sin_origen)
        self.assertNotIn("Plataforma", sin_origen)

    def test_lenguajes_multiples_se_conservan_como_contexto_de_clasificacion(self):
        entrada = self.entrada.model_copy(update={"lenguajes": "Java, Python"})
        generacion = generar(entrada, self.reglas)
        mensajes = self.solicitar.call_args.args[1]["messages"]
        self.assertEqual(json.loads(mensajes[1]["content"])["lenguajes"], "Java, Python")
        resultado, _ = calcular(generacion, self.reglas)
        self.assertAlmostEqual(resultado["Requerimientos"][0]["Esfuerzo programado (horas)"], 4 / 0.115)

    def test_usa_el_modelo_de_estimacion_sin_cambiar_el_modelo_general(self):
        with patch.dict("os.environ", {"OLLAMA_MODEL": "general", "OLLAMA_MODEL_ESTIMACION": "estimacion"}):
            generar(self.entrada, self.reglas)
        self.assertEqual(self.solicitar.call_args.args[1]["model"], "estimacion")

    def test_reutiliza_el_contexto_del_modelo_si_ambos_agentes_lo_comparten(self):
        with patch.dict("os.environ", {"OLLAMA_MODEL_DOCUMENTOS": "a1", "OLLAMA_MODEL_ESTIMACION": "a1"}):
            generar(self.entrada, self.reglas)
        self.assertEqual(self.solicitar.call_args.args[1]["options"]["num_ctx"], 8192)

    def test_solicitud_extensa_usa_el_contexto_configurado_desde_el_inicio(self):
        entrada = self.entrada.model_copy(update={"funcionales": "Validar ventas diarias. " * 400})
        generar(entrada, self.reglas)
        self.solicitar.assert_called_once()
        self.assertEqual(self.solicitar.call_args.args[1]["options"]["num_ctx"], 8192)

    def test_solicitud_intermedia_usa_4096_tokens_de_contexto(self):
        entrada = self.entrada.model_copy(update={"funcionales": "a" * 3000})
        generar(entrada, self.reglas)
        self.assertEqual(self.solicitar.call_args.args[1]["options"]["num_ctx"], 4096)

    def test_reintenta_solo_al_agotar_el_contexto_reducido(self):
        salida = self.solicitar.return_value
        for error in (
            LimiteRespuestaOllama("Salida truncada"),
            ResponseError("request exceeds the available context size", status_code=400),
        ):
            self.solicitar.reset_mock()
            self.solicitar.side_effect = [error, salida]
            with self.subTest(error=type(error).__name__):
                generar(self.entrada, self.reglas)
                contextos = [llamada.args[1]["options"]["num_ctx"] for llamada in self.solicitar.call_args_list]
                self.assertEqual(contextos, [2048, 8192])

    def test_rechaza_una_clasificacion_fuera_del_contrato(self):
        self.solicitar.return_value = json.dumps({"r": [self.fila[:-1] + [4]]})
        with self.assertRaises(ValidationError):
            generar(self.entrada, self.reglas)
        self.assertEqual(self.solicitar.call_count, 2)

    def test_recupera_una_respuesta_invalida_con_el_esquema_de_generacion(self):
        self.solicitar.side_effect = [
            json.dumps({"r": [self.fila[:-1] + ["2"]]}),
            json.dumps({"requerimientos": [{
                "nombre": "Totales", "descripcion": "Sumar ingresos por mes",
                "codigo": "Simple", "funcional": "Promedio", "usabilidad": 2,
            }]}),
        ]
        salida = generar(self.entrada, self.reglas)
        parametros = self.solicitar.call_args.args[1]
        self.assertIn("requerimientos", parametros["format"]["properties"])
        self.assertEqual(parametros["options"]["num_ctx"], 8192)
        self.assertEqual(salida.requerimientos[0].usabilidad, 2)

    def test_notifica_metricas_cuando_solicitar_json_completa(self):
        respuesta = SimpleNamespace(
            load_duration=1_000_000_000,
            prompt_eval_count=10,
            prompt_eval_duration=2_000_000_000,
            eval_count=5,
            eval_duration=3_000_000_000,
            total_duration=6_000_000_000,
        )

        respuesta.done = True
        respuesta.done_reason = None
        respuesta.message = SimpleNamespace(content=json.dumps({"r": [self.fila]}))
        self.ollama.return_value.chat.return_value = respuesta
        self.solicitar.side_effect = solicitar_json
        notificar = Mock()
        with self.assertLogs("uvicorn.error", level="INFO") as registros:
            generar(self.entrada, self.reglas, al_respuesta=notificar)
        notificar.assert_called_once_with(respuesta)
        self.assertTrue(any("ollama carga=" in registro for registro in registros.output))
