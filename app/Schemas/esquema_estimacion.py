"""Datos de entrada, clasificación y reglas de estimación de A1."""
from decimal import Decimal
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator

Nivel = Literal['Simple', 'Promedio', 'Completo']
PRODUCTIVIDAD_A1 = Decimal('0.115')

class Modelo(BaseModel):
    model_config = ConfigDict(extra='forbid', populate_by_name=True, str_strip_whitespace=True)


class DatosDocumento(Modelo):
    nombre: str = Field(default='', alias='Nombre del proyecto')
    descripcion: str = Field(default='', alias='Descripción')
    problema: str = Field(default='', alias='Problema o necesidad que busca resolver')
    objetivo: str = Field(default='', alias='Objetivo principal')
    alcance: str = Field(default='', alias='Alcance del proyecto (¿qué se desarrollará?)')
    exclusiones: str = Field(default='', alias='Límites o exclusiones (¿qué no incluirá?)')
    entregables: str = Field(default='', alias='Entregables principales')
    funcionales: str = Field(default='', alias='Requerimientos funcionales (¿qué hará el sistema?)')
    no_funcionales: str = Field(default='', alias='Requerimientos no funcionales (¿cómo debe funcionar?)')
    lenguajes: str = Field(default='', alias='Lenguajes de programación')
    frameworks: str = Field(default='', alias='Frameworks y librerías')
    base_datos: str = Field(default='', alias='Base de datos')
    herramientas: str = Field(default='', alias='Herramientas adicionales')
    integraciones: str = Field(default='', alias='Integraciones con otros sistemas')
    restricciones: str = Field(default='', alias='Restricciones o riesgos conocidos')
    observaciones: str = Field(default='', alias='Observaciones')


class Entrada(DatosDocumento):
    nombre: str = Field(min_length=1, alias='Nombre del proyecto')
    descripcion: str = Field(min_length=1, alias='Descripción')
    objetivo: str = Field(min_length=1, alias='Objetivo principal')
    funcionales: str = Field(min_length=1, alias='Requerimientos funcionales (¿qué hará el sistema?)')
    lenguajes: str = Field(min_length=1, alias='Lenguajes de programación')


class EntradaGuardada(Entrada):
    ids_necesidades: list[str] = Field(default_factory=list)


class Requerimiento(Modelo):
    nombre: str = Field(min_length=1, alias='Nombre')
    descripcion: str = Field(min_length=1, alias='Descripción')
    codigo: Nivel = Field(alias='Complejidad de código')
    funcional: Nivel = Field(alias='Complejidad del requerimiento')
    usabilidad: int = Field(ge=1, le=3, strict=True, alias='Usabilidad')
    necesidad_origen: int | None = Field(default=None, ge=1, strict=True)
    plataforma: str = ''
    tecnologias: list[str] = Field(default_factory=list)
    # Campo de generaciones guardadas con la regla anterior.
    lenguaje_estimacion: str = Field(default='No especificado', min_length=1, exclude=True)


class Generacion(Modelo):
    requerimientos: list[Requerimiento] = Field(min_length=1)


class Reglas(Modelo):
    version: str
    tamanos: dict[Nivel, dict[Nivel, int]]
    productividad_uniforme: Decimal = PRODUCTIVIDAD_A1
    # Referencias de snapshots anteriores para conservar sus datos de origen.
    productividad: dict[str, Decimal] = Field(default_factory=dict)
    alias_lenguajes: dict[str, str] = Field(default_factory=dict)
    usabilidad: dict[str, str]
    multiplicar_usabilidad: Literal[True] = True

    @field_validator('tamanos')
    @classmethod
    def matriz_completa(cls, valor):
        niveles = {'Simple', 'Promedio', 'Completo'}
        if set(valor) != niveles or any(set(fila) != niveles for fila in valor.values()):
            raise ValueError('La tabla de tamaños debe contener las nueve combinaciones de complejidad.')
        if any(type(v) is not int or v <= 0 for fila in valor.values() for v in fila.values()):
            raise ValueError('Los tamaños deben ser enteros positivos.')
        return valor


    @field_validator('productividad_uniforme')
    @classmethod
    def productividad_positiva(cls, valor):
        if valor != PRODUCTIVIDAD_A1:
            raise ValueError('La productividad de todos los requerimientos es 0.115.')
        return valor

    @field_validator('usabilidad')
    @classmethod
    def frecuencias(cls, valor):
        if set(valor) != {'1', '2', '3'} or any(not v.strip() for v in valor.values()):
            raise ValueError('Configura las frecuencias de usabilidad 1, 2 y 3.')
        return valor


class RespuestaEstimacion(Modelo):
    id: UUID
    estado: Literal['pendiente', 'completo']
    resultado: dict | None
    avisos: list[str]


class ResumenEstimacion(Modelo):
    id: UUID
    nombre: str
    estado: Literal['pendiente', 'completo']
