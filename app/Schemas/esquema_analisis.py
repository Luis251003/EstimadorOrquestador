from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field

Prioridad = Literal['alta', 'media', 'baja']
Campo = Literal['nombre', 'descripcion', 'objetivo', 'necesidades', 'dentro_alcance', 'fuera_alcance', 'publico_objetivo', 'contexto_formulario']
Estado = Literal['extraído', 'propuesto', 'confirmado', 'pendiente de definición', 'indeterminado']
class Modelo(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
class DatosProyecto(Modelo):
    nombre: str = ''
    descripcion: str = ''
    objetivo: str = ''
    necesidades: str = ''
    dentro_alcance: str = ''
    fuera_alcance: str = ''
    publico_objetivo: str = ''
    contexto_formulario: str = ''

    def completo(self):
        return all(getattr(self, campo).strip() for campo in ('nombre', 'descripcion', 'objetivo', 'necesidades', 'dentro_alcance', 'fuera_alcance', 'publico_objetivo'))
class Referencia(Modelo):
    campo: Campo
    cita: str = Field(min_length=1)
class Requisito(Modelo):
    id: str = ''
    nombre: str = Field(min_length=1)
    descripcion: str = Field(min_length=1)
    actor: str = 'No especificado'
    categoria: str = 'No especificado'
    prioridad: Prioridad
    justificacion: str = Field(min_length=1)
    estado: Estado
    fuentes: list[Referencia]
class Decision(Modelo):
    categoria: str
    descripcion: str
    origen: Literal['declarado', 'propuesto', 'no especificado']
    estado: Estado
    justificacion: str
    fuentes: list[Referencia]
class Integracion(Modelo):
    nombre: str
    proposito: str
    tipo: str
    sentido: Literal['entrante', 'saliente', 'bidireccional', 'No especificado']
    legado: Literal['sí', 'no', 'No especificado']
    origen: Literal['declarado', 'propuesto']
    estado: Estado
    fuentes: list[Referencia]
class Pendiente(Modelo):
    referencias: list[str] = Field(default_factory=list)
    id: str = ''
    categoria: str
    descripcion: str
    prioridad: Prioridad
    impacto: str
    estado: Literal['pendiente de definición'] = 'pendiente de definición'
class Contradiccion(Modelo):
    id: str = ''
    campos: list[Campo]
    descripcion: str
    impacto: str
    caracteristica_indeterminada: str
    estado: Literal['Sin resolver'] = 'Sin resolver'
class Supuesto(Modelo):
    id: str = ''
    descripcion: str
    justificacion: str
    elemento_afectado: str
    incertidumbre: Prioridad
    estado: Literal['No confirmado'] = 'No confirmado'
class IncidenciaValidacion(Modelo):
    codigo: str
    campo: str
    elemento: str
    descripcion: str
    valor_original: str | None = None
    valores_adicionales: list[str] = Field(default_factory=list)
    observaciones_adicionales: list[str] = Field(default_factory=list)
    detalles_no_confirmados: list[str] = Field(default_factory=list)
    estado: Literal['pendiente de revisión'] = 'pendiente de revisión'

class Caracteristicas(Modelo):
    plataformas: list[Literal['Web', 'App móvil nativa', 'Escritorio', 'API / Microservicios']] = Field(default_factory=list)
    migracion: bool | None = None
    descripcion_migracion: str = ''
    entregables: list[str] = Field(default_factory=list)
    hitos: str = ''
    fecha_objetivo: str | None = None
    evidencia_fecha: str = ''
    presupuesto: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    moneda: Literal['USD', 'PEN', 'EUR', 'COP'] | None = None
    evidencia_presupuesto: str = ''

class FichaProyecto(Modelo):
    @property
    def base_tecnica_estimacion(self):
        from app.Agents.validacion_analisis import decisiones_para_estimacion
        return decisiones_para_estimacion(self)

    requisitos_funcionales: list[Requisito]
    requisitos_no_funcionales: list[Requisito]
    sugerencias: list[Requisito]
    tecnologias: list[Decision]
    integraciones: list[Integracion]
    infraestructura: list[Decision]
    restricciones: list[Decision]
    informacion_pendiente: list[Pendiente]
    contradicciones: list[Contradiccion]
    supuestos: list[Supuesto]
    sugerencia_objetivo: str | None
    incidencias_validacion: list[IncidenciaValidacion] = Field(default_factory=list)
    caracteristicas: Caracteristicas = Field(default_factory=Caracteristicas)
class EntradaAnalisis(Modelo):
    proyecto: DatosProyecto
    ficha_previa: FichaProyecto | None = None
class EstadoAnalisis(Modelo):
    ficha: FichaProyecto
    estado: Literal['generado'] = 'generado'
class Proyecto(Modelo):
    version_esquema: Literal['3.0'] = '3.0'
    id: UUID
    revision: int = 0
    datos: DatosProyecto = Field(default_factory=DatosProyecto)
    ficha: FichaProyecto | None = None
    datos_analizados: DatosProyecto | None = None
    revision_humana: Literal['pendiente', 'confirmada'] = 'pendiente'
    confirmado_utc: str | None = None
    actualizado_utc: str
    bloques_completados: list[Literal["requisitos", "tecnico", "incertidumbre"]] = Field(default_factory=list)
    analisis_parcial: bool = False
    ficha_anterior: FichaProyecto | None = None
class GuardarProyecto(Modelo):
    revision: int
    datos: DatosProyecto
    ficha: FichaProyecto | None = None

class BloqueRequisitos(Modelo):
    requisitos_funcionales: list[Requisito]
    requisitos_no_funcionales: list[Requisito]
    sugerencias: list[Requisito]
    sugerencia_objetivo: str | None

class BloqueTecnico(Modelo):
    caracteristicas: Caracteristicas = Field(default_factory=Caracteristicas)
    tecnologias: list[Decision]
    integraciones: list[Integracion]
    infraestructura: list[Decision]
    restricciones: list[Decision]

class BloqueIncertidumbre(Modelo):
    informacion_pendiente: list[Pendiente]
    contradicciones: list[Contradiccion]
    supuestos: list[Supuesto]

BLOQUES = (
    ('requisitos', BloqueRequisitos),
    ('tecnico', BloqueTecnico),
    ('incertidumbre', BloqueIncertidumbre),
)

def ficha_vacia():
    return FichaProyecto(requisitos_funcionales=[], requisitos_no_funcionales=[], sugerencias=[],
        tecnologias=[], integraciones=[], infraestructura=[], restricciones=[],
        informacion_pendiente=[], contradicciones=[], supuestos=[], sugerencia_objetivo=None)
