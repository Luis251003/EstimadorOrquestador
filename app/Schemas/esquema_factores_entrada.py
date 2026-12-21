"""Contrato de entrada compartido (camelCase) para los agentes de factores (A2)."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat


Complejidad = Literal["simple", "promedio", "complejo"]
Usabilidad = Literal[1, 2, 3]


class _ModeloEstricto(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NecesidadAgenteDTO(_ModeloEstricto):
    id: str
    nombre: str
    detalle: str = ""
    criterios: list[str] = Field(default_factory=list)
    aplicaciones: list[str] = Field(default_factory=list)


class ProyectoAgenteDTO(_ModeloEstricto):
    nombre: str
    descripcion: str = ""
    objetivo: str = ""
    alcance: str = ""
    exclusiones: list[str] = Field(default_factory=list)
    restricciones: list[str] = Field(default_factory=list)
    riesgos: list[str] = Field(default_factory=list)
    requisitosNoFuncionales: list[str] = Field(default_factory=list)
    lenguaje: str = ""
    frameworks: list[str] = Field(default_factory=list)
    basesDatos: list[str] = Field(default_factory=list)
    herramientas: list[str] = Field(default_factory=list)
    integraciones: list[str] = Field(default_factory=list)
    necesidades: list[NecesidadAgenteDTO] = Field(default_factory=list)


class RequerimientoAgenteDTO(_ModeloEstricto):
    codigo: str
    nombre: str
    descripcion: str = ""
    complejidadCodigo: Complejidad
    complejidadRequerimiento: Complejidad
    usabilidad: Usabilidad
    lenguaje: str = ""
    necesidadId: str | None = None
    plataforma: str = ""
    esfuerzo: FiniteFloat = Field(ge=0)


class ResumenEsfuerzoDTO(_ModeloEstricto):
    totalRequerimientos: int = Field(ge=0)
    horasDesarrolloTotal: FiniteFloat = Field(ge=0)


class FactoresRequestDTO(_ModeloEstricto):
    proyecto: ProyectoAgenteDTO
    requerimientos: list[RequerimientoAgenteDTO] = Field(default_factory=list)
    resumen: ResumenEsfuerzoDTO
