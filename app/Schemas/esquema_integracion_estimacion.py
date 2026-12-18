"""Contratos para estimar a partir de la respuesta estructurada de extracción."""

from typing import Literal

from pydantic import Field

from app.Schemas.esquema_estimacion import EntradaGuardada, Modelo, Nivel


class NecesidadFuncional(Modelo):
    id: str
    nombre: str = Field(min_length=1)
    detalle: str
    entregables: list[str]
    aplicaciones: list[str]
    criterios: list[str]

class DatosAnalisisExtraccionDTO(Modelo):
    """Salida estructurada (camelCase) de /api/a1/documentos/extraer; admite campos vacíos si faltan en el archivo."""

    nombre: str = ""
    descripcion: str = ""
    objetivo: str = ""
    problema: str = ""
    alcance: str = ""
    restricciones: list[str] = Field(default_factory=list)
    entregables: list[str] = Field(default_factory=list)
    exclusiones: list[str] = Field(default_factory=list)
    necesidades: list[NecesidadFuncional] = Field(default_factory=list)
    requisitos_no_funcionales: list[str] = Field(default_factory=list, alias="requisitosNoFuncionales")
    lenguaje: str = ""
    frameworks: list[str] = Field(default_factory=list)
    bases_datos: list[str] = Field(default_factory=list, alias="basesDatos")
    herramientas: list[str] = Field(default_factory=list)
    integraciones: list[str] = Field(default_factory=list)
    riesgos: list[str] = Field(default_factory=list)
    observaciones: str = ""


class DatosAnalisisResponseDTO(DatosAnalisisExtraccionDTO):
    """Entrada validada para generar requerimientos en /api/a1/estimaciones."""

    nombre: str = Field(min_length=1)
    descripcion: str = Field(min_length=1)
    objetivo: str = Field(min_length=1)
    necesidades: list[NecesidadFuncional] = Field(min_length=1)

    def como_entrada(self) -> EntradaGuardada:
        bloques = []
        for necesidad in self.necesidades:
            lineas = [necesidad.nombre, necesidad.detalle]

            for titulo, valores in (
                ("Entregables", necesidad.entregables),
                ("Aplicaciones", necesidad.aplicaciones),
                ("Criterios de aceptación", necesidad.criterios),
            ):
                if valores:
                    lineas.extend([f"{titulo}:", *valores])
            bloques.append("\n".join(lineas))

        return EntradaGuardada(
            ids_necesidades=[necesidad.id for necesidad in self.necesidades],
            nombre=self.nombre,
            descripcion=self.descripcion,
            problema=self.problema,
            objetivo=self.objetivo,
            alcance=self.alcance,
            exclusiones="\n".join(self.exclusiones),
            entregables="\n".join(self.entregables),
            funcionales="\n\n".join(bloques),
            no_funcionales="\n".join(self.requisitos_no_funcionales),
            lenguajes=self.lenguaje or "No especificado",
            frameworks="\n".join(self.frameworks),
            base_datos="\n".join(self.bases_datos),
            herramientas="\n".join(self.herramientas),
            integraciones="\n".join(self.integraciones),
            restricciones="\n".join([
                *(f"Restricción: {item}" for item in self.restricciones),
                *(f"Riesgo: {item}" for item in self.riesgos),
            ]),
            observaciones=self.observaciones,
        )


class RequerimientoDTO(Modelo):
    codigo: str
    nombre: str
    descripcion: str
    complejidad_codigo: Nivel = Field(alias="complejidadCodigo")
    complejidad_requerimiento: Nivel = Field(alias="complejidadRequerimiento")
    usabilidad: int
    tamano_base: int = Field(alias="tamanoBase")
    tamano_total: int = Field(alias="tamanoTotal")
    esfuerzo_horas: float | None = Field(default=None, alias="esfuerzoHoras")
    lenguaje: str
    plataforma: str

_COMPLEJIDADES = {"Simple": "simple", "Promedio": "promedio", "Completo": "complejo"}
Complejidad = Literal["simple", "promedio", "complejo"]
Usabilidad = Literal[1, 2, 3]


class RequerimientoResponseDTO(Modelo):
    codigo: str
    nombre: str
    descripcion: str
    complejidad_codigo: Complejidad | None = Field(alias="complejidadCodigo")
    complejidad_requerimiento: Complejidad | None = Field(alias="complejidadRequerimiento")
    usabilidad: Usabilidad | None
    necesidad_id: str | None = Field(alias="necesidadId")
    lenguaje: str
    plataforma: str


def listar_requerimientos(resultado: dict, entrada: EntradaGuardada) -> list[RequerimientoResponseDTO]:
    ids = dict(enumerate(entrada.ids_necesidades, start=1))
    return [
        RequerimientoResponseDTO(
            codigo=fila["Código de requerimiento"],
            nombre=fila["Nombre"],
            descripcion=fila["Descripción"],
            complejidad_codigo=_COMPLEJIDADES.get(fila.get("Complejidad de código")),
            complejidad_requerimiento=_COMPLEJIDADES.get(fila.get("Complejidad del requerimiento")),
            usabilidad=fila.get("Usabilidad"),
            necesidad_id=ids.get(fila.get("Necesidad de origen")) or None,
            lenguaje=entrada.lenguajes,
            plataforma=fila.get("Plataforma", ""),
        )
        for fila in resultado["Requerimientos"]
    ]

class EstimacionDetalladaDTO(Modelo):
    id: str
    requerimientos: list[RequerimientoDTO]
    total_requerimientos: int = Field(alias="totalRequerimientos")
    tamano_total: int = Field(alias="tamanoTotal")
    base_desarrollo: float = Field(alias="baseDesarrollo")
    avisos: list[str] = Field(default_factory=list)

    @classmethod
    def desde_resultado(
        cls,
        resultado: dict,
        lenguaje: str,
        *,
        identificador: str = "",
        avisos: list[str] | None = None,
    ) -> "EstimacionDetalladaDTO":
        requerimientos = [
            RequerimientoDTO(
                codigo=fila["Código de requerimiento"],
                nombre=fila["Nombre"],
                descripcion=fila["Descripción"],
                complejidad_codigo=fila["Complejidad de código"],
                complejidad_requerimiento=fila["Complejidad del requerimiento"],
                usabilidad=fila["Usabilidad"],
                tamano_base=fila["Tamaño"],
                tamano_total=fila["Tamaño total"],
                esfuerzo_horas=fila["Esfuerzo programado (horas)"],
                lenguaje=lenguaje,
                plataforma=fila.get("Plataforma", ""),
            )
            for fila in resultado["Requerimientos"]
        ]

        resumen = resultado.get("Resumen del análisis", {})
        tamano_total = int(resumen.get("Tamaño total", sum(r.tamano_total for r in requerimientos)))
        base_desarrollo = resumen.get("Esfuerzo programado total (horas)")
        if base_desarrollo is None:
            base_desarrollo = sum(r.esfuerzo_horas or 0.0 for r in requerimientos)
        return cls(
            id=str(identificador),
            requerimientos=requerimientos,
            total_requerimientos=len(requerimientos),
            tamano_total=tamano_total,
            base_desarrollo=float(base_desarrollo),
            avisos=list(avisos or []),
        )
