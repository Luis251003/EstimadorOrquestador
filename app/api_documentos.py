"""Ruta API para extraer documentos y rellenar los campos de A1."""
import os
import time
import shutil
import logging
import tempfile
from pathlib import Path
from typing import Literal
from fastapi import APIRouter, File, UploadFile, HTTPException

from app.Schemas.esquema_integracion_estimacion import DatosAnalisisExtraccionDTO
from app.Services.extractor_documentos import extraer_desde_documento
from app.Services.respuesta_extraccion import estructurar_extraccion
from app.lector_documentos import DocumentoInvalido

router = APIRouter(prefix="/api/a1/documentos", tags=["A1 - Documentos"])
logger = logging.getLogger("uvicorn.error")

@router.post("/extraer", response_model=DatosAnalisisExtraccionDTO | dict)
def extraer_documento(
    archivo: UploadFile = File(...), formato: Literal["actual", "estructurado"] = "estructurado",
):
    """Extrae los datos de un documento y aplica el formato de respuesta solicitado."""
    extension = Path(archivo.filename or "").suffix.lower()
    if extension not in {".pdf", ".xlsx", ".docx", ".doc", ".txt", ".md"}:
        raise HTTPException(status_code=400, detail="Formato no soportado. Usa PDF, Excel (.xlsx), Word (.docx) o texto (.txt).")
    
    with tempfile.NamedTemporaryFile(delete=False, suffix=extension) as temp_file:
        shutil.copyfileobj(archivo.file, temp_file)
        temp_path = Path(temp_file.name)
        
    inicio = time.perf_counter()
    logger.info(f"⏳ [Miniagente IA] Procesando archivo '{archivo.filename}'...")
    try:
        resultado = extraer_desde_documento(temp_path)
        duracion = time.perf_counter() - inicio
        if resultado["exito"]:
            logger.info("⏱️ [Miniagente IA] '%s' (%d págs) analizado exitosamente en %.2f segundos.", archivo.filename, resultado["total_paginas"], duracion)
        else:
            logger.warning("[Miniagente IA] '%s' sin extracción válida tras %.2f segundos.", archivo.filename, duracion)
        
        if formato == "estructurado":
            if not resultado["exito"]:
                mensaje = resultado.get("error") or "No se pudo extraer información válida del documento."
                codigo = 503 if "ollama" in mensaje.lower() or "conectar" in mensaje.lower() else 422
                raise HTTPException(status_code=codigo, detail=mensaje)
            return DatosAnalisisExtraccionDTO.model_validate(estructurar_extraccion(resultado["datos"]))

        resultado["nombre_original"] = archivo.filename
        resultado["tiempo_segundos"] = round(duracion, 2)
        return resultado
    except HTTPException:
        raise
    except DocumentoInvalido as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except Exception as e:
        duracion = time.perf_counter() - inicio
        mensaje_error = f"❌ [Miniagente IA] Error tras {duracion:.2f} s: {e}"
        logger.error(mensaje_error)
        raise HTTPException(status_code=500, detail=f"Error al procesar el archivo: {str(e)}")
    finally:
        if temp_path.exists():
            try:
                os.remove(temp_path)
            except Exception:
                pass
