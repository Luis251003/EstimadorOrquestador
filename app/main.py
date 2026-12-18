import os
import shutil
from pathlib import Path
from typing import List
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.schemas import (
    ResultadoAnalisisDocumento,
    ComponenteExtraido,
    SolicitudAprobacion
)
from app.lector_documentos import LectorDocumentos
from app.agente_analista import AgenteAnalistaOllama

app = FastAPI(
    title="Microservicio IA - Extracción Inteligente y Análisis de Documentos (TCS)",
    description="Microservicio Python con Ollama y Pydantic para lectura inteligente de PDF/Word, extracción de CU, componentes, plataformas y Human-in-the-Loop",
    version="2.0.0"
)

# Habilitar CORS para React
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOAD_DIR = Path(__file__).resolve().parent.parent / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

agente_ollama = AgenteAnalistaOllama()

# Almacén en memoria/local de análisis pendientes de validación humana
ANALISIS_STORAGE = {}

@app.get("/health")
@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "service": "microservicio_ia_analisis",
        "ollama_host": agente_ollama.host,
        "ollama_model": agente_ollama.modelo
    }

# =========================================================================
# PASO 3, 4 y 5: RECEPCIÓN DE ARCHIVO, LIMPIEZA A MARKDOWN Y LECTURA CON OLLAMA
# =========================================================================
@app.post("/api/documentos/analizar", response_model=ResultadoAnalisisDocumento)
async def procesar_documento(file: UploadFile = File(...)):
    """
    Recibe el archivo (PDF o Word) subido desde el Frontend (o reenviado desde Java).
    1. Limpia y extrae a Markdown estructurado con tablas y páginas (Paso 3).
    2. Agente Analista en Ollama analiza Casos de Uso, componentes, plataformas y riesgos (Paso 4).
    3. Pydantic valida la salida en JSON estricto (Paso 5).
    """
    nombre_archivo = file.filename or "documento_requisitos.pdf"
    ruta_guardada = UPLOAD_DIR / nombre_archivo

    try:
        with open(ruta_guardada, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"No se pudo guardar el archivo: {e}")

    try:
        # Paso 3: Conversión a Markdown respetando páginas y tablas
        paginas_md = LectorDocumentos.extraer_a_markdown_por_paginas(ruta_guardada)

        # Paso 4 y 5: Ollama + Molde Pydantic
        resultado = await agente_ollama.analizar_documento(nombre_archivo, paginas_md)

        # Guardar en almacenamiento temporal para el paso de validación humana
        ANALISIS_STORAGE[nombre_archivo] = resultado
        return resultado

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error durante el análisis del documento: {str(e)}")

# =========================================================================
# PASO 6: VALIDACIÓN HUMANA (HUMAN-IN-THE-LOOP) Y APROBACIÓN
# =========================================================================
@app.get("/api/documentos/{nombre_archivo}", response_model=ResultadoAnalisisDocumento)
async def obtener_analisis(nombre_archivo: str):
    if nombre_archivo not in ANALISIS_STORAGE:
        raise HTTPException(status_code=404, detail="Análisis no encontrado")
    return ANALISIS_STORAGE[nombre_archivo]

@app.post("/api/documentos/aprobar")
async def aprobar_analisis_humano(solicitud: SolicitudAprobacion):
    """
    Paso 6: El analista funcional revisa los componentes sugeridos por IA,
    edita si hace falta y aprueba para continuar con el cálculo de cronograma y costos.
    """
    # Marcar componentes como aprobados
    for comp in solicitud.componentes:
        comp.aprobado_humano = True

    ANALISIS_STORAGE[solicitud.archivo_nombre] = ResultadoAnalisisDocumento(
        archivo_nombre=solicitud.archivo_nombre,
        total_paginas=len(set(c.pagina_origen for c in solicitud.componentes)) or 1,
        resumen_proyecto=f"Aprobado por {solicitud.analista}. {solicitud.observaciones}",
        plataformas_detectadas=list(set(c.plataforma_lenguaje for c in solicitud.componentes)),
        factores_riesgo_generales=list(set(r for c in solicitud.componentes for r in c.factores_riesgo)),
        componentes=solicitud.componentes
    )

    return {
        "status": "aprobado",
        "mensaje": f"Análisis de '{solicitud.archivo_nombre}' validado y aprobado exitosamente por {solicitud.analista}.",
        "total_componentes_aprobados": len(solicitud.componentes),
        "componentes": [c.model_dump() for c in solicitud.componentes]
    }
