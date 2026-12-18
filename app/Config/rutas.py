"""Ubicaciones del proyecto, independientes del directorio de ejecución."""
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
REGLAS_ESTIMACION = RAIZ / 'app' / 'Config' / 'reglas_etapa1.json'
SALIDAS_ESTIMACION = RAIZ / 'salidas' / 'etapa1'
