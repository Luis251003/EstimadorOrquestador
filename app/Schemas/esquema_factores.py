from pydantic import BaseModel, ConfigDict, Field, model_validator


class RepartoDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    desarrollo: float = Field(ge=0, le=100)
    calidad: float = Field(ge=0, le=100)

    @model_validator(mode="after")
    def suma_100(self):
        if abs(self.desarrollo + self.calidad - 100) > 0.01:
            raise ValueError("El reparto debe sumar 100")
        return self


class FactorDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre: str
    porcentaje: float = Field(ge=0, le=100)
    reparto: RepartoDTO
    justificacion: str


class EspecificoDTO(FactorDTO):
    pass


class ComunDTO(FactorDTO):
    pass


class EspecificoResponseDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    especificos: list[EspecificoDTO]


class ComunesResponseDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")

    comunes: list[ComunDTO]


class FactoresResponseDTO(EspecificoResponseDTO, ComunesResponseDTO):
    # Pydantic recoge los campos de las clases base de derecha a izquierda.
    pass
