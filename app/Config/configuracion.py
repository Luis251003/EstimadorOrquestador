import os
from app.Config.rutas import RAIZ
from dotenv import load_dotenv

load_dotenv(RAIZ / ".env")

def obtener_modelo() -> str:
    return os.getenv("OLLAMA_MODEL", "qwen3:1.7b").strip() or "qwen3:1.7b"

def obtener_modelo_documentos() -> str:
    return os.getenv('OLLAMA_MODEL_DOCUMENTOS', '').strip() or obtener_modelo()


def obtener_modelo_estimacion() -> str:
    return os.getenv('OLLAMA_MODEL_ESTIMACION', '').strip() or obtener_modelo()


def agentes_comparten_modelo() -> bool:
    documentos = os.getenv('OLLAMA_MODEL_DOCUMENTOS', '').strip()
    estimacion = os.getenv('OLLAMA_MODEL_ESTIMACION', '').strip()
    return bool(documentos and documentos == estimacion)


def obtener_host() -> str:
    return os.getenv("OLLAMA_HOST", "http://localhost:11434").strip() or "http://localhost:11434"

def obtener_timeout_segundos() -> int:
    try:
        valor = int(os.getenv("OLLAMA_TIMEOUT_SECONDS", "300"))
    except ValueError as error:
        raise ValueError("OLLAMA_TIMEOUT_SECONDS debe ser entero entre 30 y 1800") from error
    if not 30 <= valor <= 1800:
        raise ValueError("OLLAMA_TIMEOUT_SECONDS debe estar entre 30 y 1800")
    return valor


def obtener_contexto_tokens() -> int:
    try:
        valor = int(os.getenv('OLLAMA_NUM_CTX', '16384'))
    except ValueError as error:
        raise ValueError('OLLAMA_NUM_CTX debe ser entero entre 4096 y 131072') from error
    if not 4096 <= valor <= 131072:
        raise ValueError('OLLAMA_NUM_CTX debe estar entre 4096 y 131072')
    return valor


def opciones_inferencia() -> dict[str, int]:
    return {'temperature': 0, 'num_ctx': obtener_contexto_tokens(), 'num_thread': 12}


def obtener_max_correcciones() -> int:
    try:
        valor = int(os.getenv('OLLAMA_MAX_CORRECCIONES', '1'))
    except ValueError as error:
        raise ValueError('OLLAMA_MAX_CORRECCIONES debe ser entero entre 0 y 3') from error
    if not 0 <= valor <= 3:
        raise ValueError('OLLAMA_MAX_CORRECCIONES debe estar entre 0 y 3')
    return valor
