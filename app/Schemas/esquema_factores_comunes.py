"""Contrato de entrada y salida de la evaluación cualitativa F1."""

from enum import Enum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


TextoCorto = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
TextoLargo = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
ListaTextos = Annotated[list[TextoCorto], Field(default_factory=list, max_length=50)]


class NivelFactor(str, Enum):
    NINGUNO = "ninguno"
    BAJO = "bajo"
    MEDIO = "medio"
    ALTO = "alto"


class Complejidad(str, Enum):
    SIMPLE = "simple"
    MEDIO = "medio"
    COMPLEJO = "complejo"


class Usabilidad(str, Enum):
    BAJA = "baja"
    MEDIA = "media"
    ALTA = "alta"


class ModeloEstricto(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CriteriosPorNivel(ModeloEstricto):
    ninguno: TextoLargo = Field(min_length=1)
    bajo: TextoLargo = Field(min_length=1)
    medio: TextoLargo = Field(min_length=1)
    alto: TextoLargo = Field(min_length=1)


class FactorCatalogoAgente(ModeloEstricto):
    id: str = Field(min_length=1, max_length=100)
    nombre: TextoCorto = Field(min_length=1)
    descripcion: TextoLargo
    criterios: CriteriosPorNivel


class ProyectoAgenteDTO(ModeloEstricto):
    objetivo: TextoLargo
    alcance: TextoLargo
    exclusiones: ListaTextos
    restricciones: ListaTextos
    riesgos: ListaTextos
    requisitosNoFuncionales: ListaTextos
    lenguaje: TextoCorto
    frameworks: ListaTextos
    basesDatos: ListaTextos
    herramientas: ListaTextos
    integraciones: ListaTextos


class RequerimientoAgenteDTO(ModeloEstricto):
    codigo: str = Field(min_length=1, max_length=50)
    nombre: TextoCorto = Field(min_length=1)
    descripcion: TextoLargo
    complejidadCodigo: Complejidad
    complejidadRequerimiento: Complejidad
    usabilidad: Usabilidad
    lenguaje: TextoCorto
    plataforma: TextoCorto


class FactorRequestDTO(ModeloEstricto):
    proyecto: ProyectoAgenteDTO
    requerimientos: list[RequerimientoAgenteDTO] = Field(min_length=1, max_length=300)


class FactorComunRequestDTO(FactorRequestDTO):
    catalogo: list[FactorCatalogoAgente] = Field(min_length=1, max_length=30)

    @model_validator(mode="after")
    def ids_unicos(self):
        ids_catalogo = [factor.id for factor in self.catalogo]
        if len(ids_catalogo) != len(set(ids_catalogo)):
            raise ValueError("Hay id repetidos en el catálogo.")

        codigos = [req.codigo for req in self.requerimientos]
        if len(codigos) != len(set(codigos)):
            raise ValueError("Hay códigos de requerimiento repetidos.")
        return self


class FactorEvaluadoAgente(ModeloEstricto):
    factorId: str = Field(min_length=1)
    justificacion: str = Field(min_length=10, max_length=400)
    nivel: NivelFactor


class FactorEvaluadoResponse(ModeloEstricto):
    factores: list[FactorEvaluadoAgente] = Field(min_length=1)

    @model_validator(mode="after")
    def sin_duplicados(self):
        ids = [factor.factorId for factor in self.factores]
        if len(ids) != len(set(ids)):
            raise ValueError("Hay factorId repetidos en la respuesta.")
        return self


def validar_respuesta(request: FactorComunRequestDTO, respuesta: FactorEvaluadoResponse) -> None:
    validar_ids_respuesta({factor.id for factor in request.catalogo}, respuesta)


def validar_ids_respuesta(esperados: set[str], respuesta: FactorEvaluadoResponse) -> None:
    recibidos = {factor.factorId for factor in respuesta.factores}

    if recibidos != esperados:
        raise ValueError(
            f"Faltan: {sorted(esperados - recibidos)}; "
            f"desconocidos: {sorted(recibidos - esperados)}"
        )
