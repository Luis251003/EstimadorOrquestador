"""Casos de uso compartidos por terminal y API: crear, completar y consultar."""
import json
from app.Agents.agente_estimacion import generar
from app.Config.reglas_estimacion import cargar_reglas
from app.Schemas.esquema_estimacion import EntradaGuardada, Generacion, Reglas
from app.Services.calculo_estimacion import actualizar_calculos, calcular
from app.Services.repositorio_estimacion import RepositorioEstimacion


_AVISO_PRODUCTIVIDAD_ANTERIOR = (
    ': falta una productividad configurada para el lenguaje declarado y asignable; esfuerzo pendiente.'
)


class ServicioEstimacion:
    def __init__(self, repositorio=None, proveedor=None):
        self.repo = repositorio if repositorio is not None else RepositorioEstimacion()
        self.proveedor = proveedor if proveedor is not None else generar

    def crear(self, entrada, reglas=None):
        return self.repo.crear(entrada, reglas if reglas is not None else cargar_reglas())

    def obtener_entrada(self, identificador):
        return EntradaGuardada.model_validate_json(self.repo.leer(identificador)['entrada'])

    def completar(self, identificador):
        fila = self.repo.leer(identificador)
        reglas = Reglas.model_validate_json(fila['reglas'])
        if fila['salida'] is not None:
            resultado = actualizar_calculos(json.loads(fila['salida']), reglas)
            avisos = [
                aviso for aviso in json.loads(fila['avisos'])
                if not aviso.endswith(_AVISO_PRODUCTIVIDAD_ANTERIOR)
            ]
        else:
            if fila['generacion']:
                borrador = Generacion.model_validate_json(fila['generacion'])
            else:
                entrada = EntradaGuardada.model_validate_json(fila['entrada'])
                borrador = Generacion.model_validate(self.proveedor(entrada, reglas))
                self.repo.guardar_generacion(identificador, borrador)
            resultado, avisos = calcular(borrador, reglas)
        if 'productividad_uniforme' in reglas.model_fields_set:
            self.repo.guardar_resultado(identificador, resultado, avisos)
        else:
            self.repo.guardar_resultado(identificador, resultado, avisos, reglas=reglas)
        return resultado, avisos

    def consultar(self, identificador):
        fila = self.repo.leer(identificador)
        if fila['salida'] is None:
            return {'id': str(identificador), 'estado': 'pendiente', 'resultado': None, 'avisos': []}
        resultado, avisos = self.completar(identificador)
        return {'id': str(identificador), 'estado': 'completo', 'resultado': resultado, 'avisos': avisos}
