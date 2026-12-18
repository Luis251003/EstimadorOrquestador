"""Contrato HTTP de A1. El formulario y la ficha se almacenan por separado."""
import json
from datetime import date
from typing import Annotated, Literal
from uuid import UUID
from pydantic import Field, StrictBool, StrictInt, StringConstraints, model_validator
from app.Schemas.esquema_analisis import Modelo, DatosProyecto, FichaProyecto, Proyecto

Texto = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20000)]
class Formulario(Modelo):
    nombre: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=140)]
    tipo: Literal['new', 'ongoing']
    cliente: Texto
    soporte: StrictBool = False
    descripcion: Annotated[str, StringConstraints(strip_whitespace=True, min_length=30, max_length=5000)]
    objetivo: Texto
    necesidades: Texto
    perfiles: list[Texto] = Field(min_length=1, max_length=200)
    dentro_alcance: Texto
    fuera_alcance: Texto
    restricciones: str = Field(default='', max_length=20000)
    usuarios_activos: Annotated[StrictInt, Field(gt=0, le=9007199254740991)] | None = None
    usuarios_concurrentes: Annotated[StrictInt, Field(gt=0, le=9007199254740991)] | None = None

    def datos(self):
        campos = self.model_dump(include={'tipo','cliente','soporte','perfiles','restricciones','usuarios_activos','usuarios_concurrentes'})
        return DatosProyecto(nombre=self.nombre, descripcion=self.descripcion, objetivo=self.objetivo,
            necesidades=self.necesidades, dentro_alcance=self.dentro_alcance,
            fuera_alcance=self.fuera_alcance, publico_objetivo='; '.join(self.perfiles),
            contexto_formulario=json.dumps(campos, ensure_ascii=False))

class GuardarEntrada(Modelo):
    revision: int | None = Field(default=None, ge=0)
    formulario: Formulario

class AnalizarEntrada(Modelo):
    revision: int = Field(ge=0)
    solicitud_id: UUID
    reiniciar: bool = False

class ConfirmarEntrada(Modelo):
    revision: int = Field(ge=0)
    ficha: FichaProyecto

    @model_validator(mode='after')
    def validar_resultados(self):
        f = self.ficha
        if not f.requisitos_funcionales:
            raise ValueError('Agrega al menos un requisito funcional')
        for nombre in ('requisitos_funcionales', 'requisitos_no_funcionales', 'sugerencias'):
            ids = [r.id for r in getattr(f, nombre) if r.id]
            if len(ids) != len(set(ids)):
                raise ValueError('Identificadores repetidos')
        c = f.caracteristicas
        if c.migracion is True and not c.descripcion_migracion.strip():
            raise ValueError('Describe la migración')
        if c.fecha_objetivo:
            date.fromisoformat(c.fecha_objetivo)
        if c.presupuesto is not None and not c.moneda:
            raise ValueError('Selecciona la moneda')
        if any(not e.strip() for e in c.entregables):
            raise ValueError('Completa los entregables')
        return self

class Trabajo(Modelo):
    solicitud_id: str
    estado: Literal['en_curso', 'completo', 'error']
    error: str | None = None

class RespuestaProyecto(Modelo):
    proyecto_id: UUID
    sesion_id: UUID
    proyecto: Proyecto
    trabajo: Trabajo | None = None
