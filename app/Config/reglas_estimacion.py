"""Carga y validación de las tablas guardadas de estimación."""
from pathlib import Path
from app.Config.rutas import REGLAS_ESTIMACION
from app.Schemas.esquema_estimacion import Reglas


def cargar_reglas(archivo=None):
    ruta = Path(archivo) if archivo else REGLAS_ESTIMACION
    return Reglas.model_validate_json(ruta.read_text(encoding='utf-8-sig'))
