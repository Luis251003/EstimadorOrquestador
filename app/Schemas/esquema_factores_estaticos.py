"""Contrato unificado (camelCase) de F5 para horas directas y soporte ITO."""

from typing import Annotated, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, FiniteFloat, StringConstraints, model_validator


Texto = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Horas = Annotated[FiniteFloat, Field(ge=0)]
EtapaITO = Literal["planificacion", "analisis", "desarrollo", "certificacion", "cab", "pir"]
EstadoF5 = Literal["estimado", "no_aplica", "pendiente"]
NivelF5 = Literal["Bajo", "Medio", "Alto", "Critico"]


class Estricto(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class RequerimientoF5(BaseModel):
    """Acepta el DTO estándar de A1 o el formato compacto previo."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    codigo: str = ""
    nombre: Texto
    complejidad: str = ""
    complejidadCodigo: str | None = None
    complejidadRequerimiento: str | None = None
    esfuerzoHoras: Horas | None = Field(
        default=None,
        validation_alias=AliasChoices("esfuerzoHoras", "horas_base", "horasBase"),
    )
    detalle: str = Field(
        default="",
        validation_alias=AliasChoices("detalle", "descripcion"),
    )

    @model_validator(mode="after")
    def normalizar_complejidad(self):
        if not self.complejidad.strip():
            prioridad = {"complejo": 3, "completo": 3, "promedio": 2, "simple": 1}
            candidatos = [c for c in (self.complejidadCodigo, self.complejidadRequerimiento) if c]
            if candidatos:
                elegido = max(candidatos, key=lambda c: prioridad.get(c.strip().lower(), 2))
                self.complejidad = "Complejo" if elegido.strip().lower() in {"complejo", "completo"} else elegido.strip().capitalize()
            else:
                self.complejidad = "Promedio"
        elif self.complejidad.strip().lower() == "completo":
            self.complejidad = "Complejo"
        return self


class TrabajoPrevioF5(Estricto):
    id: Texto
    nombre: Texto
    detalle: str = ""


class SolicitudFactorF5(Estricto):
    id: Texto
    categoria: Texto
    nombre: Texto
    estructura: Literal["equipo", "etapas"]


CATALOGO_F5_POR_DEFECTO: tuple[dict[str, str], ...] = (
    {"id": "cab-0", "categoria": "CAB & Implementation", "nombre": "CAB", "estructura": "equipo"},
    {"id": "cab-1", "categoria": "CAB & Implementation", "nombre": "Soporte a Implementación en producción y Ratificación", "estructura": "equipo"},
    {"id": "pruebas-usuarios-0", "categoria": "Pruebas Usuarios", "nombre": "Pruebas Usuarios", "estructura": "equipo"},
    {"id": "pir-transfer-0", "categoria": "PIR + Transfer", "nombre": "PIR", "estructura": "equipo"},
    {"id": "pir-transfer-1", "categoria": "PIR + Transfer", "nombre": "Transfer to Maintenance", "estructura": "equipo"},
    {"id": "pir-transfer-2", "categoria": "PIR + Transfer", "nombre": "Cierre", "estructura": "equipo"},
    {"id": "preparacion-ambiente-0", "categoria": "Preparación de ambiente", "nombre": "Preparación de ambiente, Congelamiento y Despliegue - No Productivo", "estructura": "equipo"},
    {"id": "misc-0", "categoria": "Misc", "nombre": "CAI, CAR", "estructura": "equipo"},
    {"id": "misc-1", "categoria": "Misc", "nombre": "Gobierno de datos (Data Analytics)", "estructura": "equipo"},
    {"id": "misc-2", "categoria": "Misc", "nombre": "Lineamientos de seguridad", "estructura": "equipo"},
    {"id": "misc-3", "categoria": "Misc", "nombre": "Deudas Técnica", "estructura": "equipo"},
    {"id": "misc-4", "categoria": "Misc", "nombre": "Arquitectura Empresarial", "estructura": "equipo"},
    {"id": "misc-5", "categoria": "Misc", "nombre": "Generación de Datos", "estructura": "equipo"},
    {"id": "misc-6", "categoria": "Misc", "nombre": "Mesa técnica CORE", "estructura": "equipo"},
    {"id": "misc-7", "categoria": "Misc", "nombre": "Soporte Proveedor", "estructura": "equipo"},
    {"id": "soporte-ito-0", "categoria": "Soporte ITO", "nombre": "Soporte ITO - Administrador AS400", "estructura": "etapas"},
    {"id": "soporte-ito-1", "categoria": "Soporte ITO", "nombre": "Soporte ITO - Administrador Control-M", "estructura": "etapas"},
    {"id": "soporte-ito-2", "categoria": "Soporte ITO", "nombre": "Soporte ITO - Administrador de BD SQL", "estructura": "etapas"},
    {"id": "soporte-ito-3", "categoria": "Soporte ITO", "nombre": "Soporte ITO - Administrador de FS", "estructura": "etapas"},
)


def _catalogo_f5_default() -> list[SolicitudFactorF5]:
    return [SolicitudFactorF5(**item) for item in CATALOGO_F5_POR_DEFECTO]


class EntradaF5(Estricto):
    baseDesarrollo: Horas | None = Field(
        default=None,
        validation_alias=AliasChoices("baseDesarrollo", "horas_totales_requerimientos"),
    )
    analisis: dict
    requerimientos: list[RequerimientoF5] = Field(min_length=1)
    trabajoPrevio: list[TrabajoPrevioF5] = Field(
        default_factory=list,
        validation_alias=AliasChoices("trabajoPrevio", "trabajo_previo"),
    )
    factores: list[SolicitudFactorF5] = Field(default_factory=_catalogo_f5_default, min_length=1, max_length=40)

    @model_validator(mode="after")
    def validar_ids(self):
        for filas in (self.factores, self.trabajoPrevio):
            if len({fila.id for fila in filas}) != len(filas):
                raise ValueError("Los identificadores de factores y trabajo previo deben ser únicos.")
        return self


class DecisionF5(Estricto):
    id: Texto
    estado: EstadoF5
    nivel_esfuerzo: NivelF5 | None
    horas_desarrollo_sugeridas: Horas | None
    horas_calidad_sugeridas: Horas | None
    horas_etapas: dict[EtapaITO, Horas] | None
    justificacion: Texto
    evidencia_id: Texto | None
    cubierto_por: Texto | None


class LoteF5(Estricto):
    # Cada fila se comprueba por separado para conservar las propuestas válidas del lote.
    factores: list[dict]


class FactorEstimadoF5(Estricto):
    id: str
    estado: EstadoF5
    nivelEsfuerzo: NivelF5 | None = None
    horasDesarrollo: Horas = 0
    horasCalidad: Horas = 0
    horasEtapas: dict[EtapaITO, Horas] = Field(default_factory=dict)
    horasTotales: Horas = 0
    justificacion: str
    evidencia: str | None = None
    cubiertoPor: str | None = None


class TotalesF5(Estricto):
    desarrollo: Horas
    calidad: Horas
    ito: Horas
    total: Horas


class RespuestaF5(Estricto):
    factores: list[FactorEstimadoF5]
    totales: TotalesF5
    modeloUsado: str
