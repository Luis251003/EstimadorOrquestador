"""Reglas F1 del catálogo de cuatro niveles para calcular esfuerzo."""

import json
from pathlib import Path
from typing import Annotated

from pydantic import Field, TypeAdapter

from app.Schemas.esquema_factores_comunes import FactorCatalogoAgente, ModeloEstricto, NivelFactor


Porcentaje = Annotated[int, Field(ge=0, le=100)]


class ReglaFactorComun(ModeloEstricto):
    factor: FactorCatalogoAgente
    porcentajes: dict[NivelFactor, Porcentaje]
    desarrollo: Porcentaje
    calidad: Porcentaje


_reglas = TypeAdapter(list[ReglaFactorComun]).validate_python(
    json.loads(Path(__file__).with_name("catalogo_factores_comunes.json").read_text(encoding="utf-8"))
)
REGLAS_F1 = {regla.factor.id: regla for regla in _reglas}
