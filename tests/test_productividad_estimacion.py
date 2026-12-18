import json
import tempfile
import unittest
from unittest.mock import Mock

from pydantic import ValidationError

from app.Config.reglas_estimacion import cargar_reglas
from app.Schemas.esquema_estimacion import Entrada, Generacion
from app.Services.calculo_estimacion import calcular
from app.Services.repositorio_estimacion import RepositorioEstimacion
from app.Services.servicio_estimacion import ServicioEstimacion


def _entrada(lenguaje):
    return Entrada(nombre="Registro", descripcion="Control de entregas", objetivo="Consultar entregas",
                   funcionales="Consultar el estado de una entrega", lenguajes=lenguaje)


_BORRADOR = Generacion.model_validate({"requerimientos": [{
    "nombre": "Consulta", "descripcion": "Mostrar el estado", "codigo": "Simple", "funcional": "Promedio",
    "usabilidad": 2, "lenguaje_estimacion": "No especificado",
}]})


class ProductividadEstimacionTest(unittest.TestCase):
    def test_crea_estimaciones_con_factor_uniforme_para_cualquier_lenguaje(self):
        reglas = cargar_reglas()
        with tempfile.TemporaryDirectory() as directorio:
            servicio = ServicioEstimacion(RepositorioEstimacion(directorio), Mock(return_value=_BORRADOR))
            for lenguaje in ("Java", "RPG", "Go", "Ruby", "Python, Go"):
                with self.subTest(lenguaje=lenguaje):
                    id_est = servicio.crear(_entrada(lenguaje), reglas)
                    resultado, avisos = servicio.completar(id_est)
                    self.assertAlmostEqual(resultado["Requerimientos"][0]["Esfuerzo programado (horas)"], 4 / 0.115)
                    self.assertEqual(avisos, [])

    def test_lenguaje_es_obligatorio_en_la_entrada(self):
        with self.assertRaises(ValidationError):
            _entrada(" ")

    def test_recalcula_los_tamanos_guardados_con_horas_previas_y_pendientes(self):
        actuales = cargar_reglas()
        anteriores = {
            **actuales.model_dump(mode="json", exclude={"productividad_uniforme"}),
            "version": "2.1",
            "productividad": {"Core Java": "0.105"},
            "alias_lenguajes": {"Java": "Core Java"},
        }
        resultado, _ = calcular(_BORRADOR, actuales)
        primera = resultado["Requerimientos"][0]
        primera.update({"Tamaño": 3, "Tamaño total": 6, "Esfuerzo programado (horas)": 6 / 0.105})
        resultado["Requerimientos"].append({
            **primera, "Código de requerimiento": "REQ-002", "Esfuerzo programado (horas)": None,
        })
        resultado["Resumen del análisis"]["Total de requerimientos identificados"] = 2
        avisos = [
            "Se omitió un duplicado textual: Consulta",
            "REQ-002: falta una productividad configurada para el lenguaje declarado y asignable; esfuerzo pendiente.",
        ]
        with tempfile.TemporaryDirectory() as directorio:
            repo = RepositorioEstimacion(directorio)
            id_est = repo.crear(_entrada("Java, Ruby"), actuales)
            with repo.conectar() as bd:
                bd.execute("UPDATE analisis SET reglas=? WHERE id=?", (json.dumps(anteriores), id_est))
            repo.guardar_resultado(id_est, resultado, avisos)
            proveedor = Mock()
            servicio = ServicioEstimacion(repo, proveedor)
            respuesta = servicio.consultar(id_est)
            self.assertEqual(respuesta["estado"], "completo")
            self.assertEqual(respuesta["avisos"], [avisos[0]])
            for fila in respuesta["resultado"]["Requerimientos"]:
                self.assertEqual(fila["Tamaño total"], 6)
                self.assertAlmostEqual(fila["Esfuerzo programado (horas)"], 6 / 0.115)
            total = respuesta["resultado"]["Resumen del análisis"]["Esfuerzo total de programación"]
            self.assertAlmostEqual(total, 12 / 0.115)
            snapshot = json.loads(repo.leer(id_est)["reglas"])
            self.assertEqual(snapshot["version"], "2.1")
            self.assertEqual(snapshot["productividad_uniforme"], "0.115")
            self.assertEqual(snapshot["productividad"], anteriores["productividad"])
            self.assertEqual(servicio.consultar(id_est), respuesta)
            proveedor.assert_not_called()
