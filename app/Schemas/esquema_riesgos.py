"""Contrato de salida (camelCase) y esquemas internos del Agente de Riesgos (F6)."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, StringConstraints


DISCIPLINAS = ("gestion", "desarrollo", "calidad", "ito")
Texto = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Frase = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=260)]
Justificacion = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=320)]
EstadoEvaluacionIA = Literal["con_esfuerzo", "no_aplica", "pendiente_estimacion"]


class _ModeloEstricto(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------
# Contrato público de salida (FastAPI)
# ---------------------------------------------------------------------------

class HorasPorGrupoDTO(_ModeloEstricto):
    gestion: FiniteFloat = Field(default=0.0, ge=0)
    desarrollo: FiniteFloat = Field(default=0.0, ge=0)
    calidad: FiniteFloat = Field(default=0.0, ge=0)
    ito: FiniteFloat = Field(default=0.0, ge=0)

    @property
    def total(self) -> float:
        return round(self.gestion + self.desarrollo + self.calidad + self.ito, 1)


class RiesgoDTO(_ModeloEstricto):
    nombre: str
    horas: HorasPorGrupoDTO
    justificacion: str


class RiesgoResponseDTO(_ModeloEstricto):
    riesgos: list[RiesgoDTO]


# ---------------------------------------------------------------------------
# Esquemas internos para validación de lotes IA (no expuestos en HTTP)
# ---------------------------------------------------------------------------

class EvidenciaRiesgo(_ModeloEstricto):
    fuente: Texto
    cita: Frase


class EvaluacionRiesgoIA(_ModeloEstricto):
    """Salida compacta generada por Ollama para cada riesgo de un lote."""

    id: Texto
    estado: EstadoEvaluacionIA
    fuente: Texto | None = None
    cita: Frase | None = None
    horas: HorasPorGrupoDTO | None = None
    justificacion: Justificacion


class LoteEvaluacionRiesgos(_ModeloEstricto):
    """Contenedor tolerante: cada fila se valida individualmente para no perder el lote."""

    riesgos: list[dict]
