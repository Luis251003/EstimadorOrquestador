from typing import Literal, Optional
from pydantic import BaseModel, Field

class ComponenteExtraido(BaseModel):
    id: str = Field(description="Identificador único del componente, ej. COMP-001 o CU-001")
    nombre: str = Field(description="Nombre descriptivo del componente o caso de uso")
    tipo: Literal["Caso de Uso", "Microservicio", "Proceso Batch", "Integración", "Interfaz UI", "Base de Datos", "Reporte"] = Field(
        description="Tipo de componente identificado"
    )
    descripcion: str = Field(description="Resumen de lo que realiza el componente o caso de uso")
    plataforma_lenguaje: str = Field(
        description="Lenguaje o plataforma técnica sugerida, ej. RPG en AS400, Java Spring Boot, React, Python, etc."
    )
    complejidad_sugerida: Literal["Baja", "Media", "Alta", "Muy Alta"] = Field(
        description="Complejidad de desarrollo estimada para este componente"
    )
    factores_riesgo: list[str] = Field(
        default_factory=list,
        description="Riesgos específicos o dependencias críticas para este componente"
    )
    pagina_origen: int = Field(
        default=1,
        description="Número de página exacta del documento donde se detectó el componente"
    )
    fuente_extracto: str = Field(
        default="",
        description="Fragmento textual o de tabla extraído como evidencia de la página"
    )
    sugerido_por_ia: bool = Field(
        default=True,
        description="Marca si proviene del análisis automático del agente"
    )
    aprobado_humano: bool = Field(
        default=False,
        description="Indica si el analista funcional ha validado o editado el componente"
    )

class ResultadoAnalisisDocumento(BaseModel):
    archivo_nombre: str
    total_paginas: int
    resumen_proyecto: str
    plataformas_detectadas: list[str] = Field(default_factory=list)
    factores_riesgo_generales: list[str] = Field(default_factory=list)
    componentes: list[ComponenteExtraido] = Field(default_factory=list)

class SolicitudAprobacion(BaseModel):
    archivo_nombre: str
    componentes: list[ComponenteExtraido]
    analista: str = "Analista Funcional TCS"
    observaciones: str = ""
