"""Ruta de generación de factores del agente 2."""
import logging

from fastapi import APIRouter, HTTPException
from httpx import RequestError, TimeoutException
from ollama import ResponseError
from pydantic import ValidationError

from app.Config.configuracion import obtener_modelo_estimacion

from app.Agents.agente_factores import EntradaFactores, Evaluaciones, RespuestaComunes, RespuestaFactores, calcular_comunes_provisionales, calcular_factores, generar
from app.Agents.agente_testing import EntradaTesting, RespuestaTesting, generar_testing
from app.Agents.agente_factores_estaticos import generar_factores_estaticos
from app.Agents.agente_riesgos import generar_riesgos
from app.Schemas.esquema_factores_estaticos import EntradaF5, RespuestaF5
from app.Schemas.esquema_factores_entrada import FactoresRequestDTO
from app.Schemas.esquema_riesgos import RiesgoResponseDTO

router = APIRouter(prefix="/api/a2", tags=["A2 - Factores"])
log = logging.getLogger(__name__)


@router.post("/factores", response_model=RespuestaFactores)
def proponer_factores(entrada: EntradaFactores):
    return _solicitar_propuesta(generar, entrada, "los factores")


@router.post("/factores/provisionales", response_model=RespuestaFactores)
def proponer_factores_provisionales(entrada: EntradaFactores):
    return calcular_factores(entrada, Evaluaciones(comunes=[], especificos=[]), "{}")


@router.post("/factores/comunes/provisionales", response_model=RespuestaComunes)
def proponer_comunes_provisionales(entrada: EntradaFactores):
    return calcular_comunes_provisionales(entrada)


@router.post("/testing", response_model=RespuestaTesting)
def proponer_testing(entrada: EntradaTesting):
    return _solicitar_propuesta(generar_testing, entrada, "el esfuerzo de Testing")


@router.post("/estaticos-ito", response_model=RespuestaF5)
def proponer_estaticos_ito(entrada: EntradaF5):
    return _solicitar_propuesta(generar_factores_estaticos, entrada, "las horas de Estáticos e ITO")


@router.post("/riesgos", response_model=RiesgoResponseDTO)
def proponer_riesgos(entrada: FactoresRequestDTO):
    return _solicitar_propuesta(generar_riesgos, entrada, "la evaluación de riesgos")


def _solicitar_propuesta(generador, entrada, tarea):
    try:
        return generador(entrada)
    except TimeoutException:
        raise HTTPException(504, f"Ollama tardó demasiado en generar {tarea}. Vuelve a intentar.") from None
    except (ConnectionError, RequestError):
        raise HTTPException(503, "No se pudo conectar con Ollama. Inícialo y pulsa Reintentar.") from None
    except ResponseError as error:
        log.error("Ollama rechazó la solicitud para generar %s: HTTP %s", tarea, error.status_code)
        if error.status_code == 404:
            modelo = obtener_modelo_estimacion()
            raise HTTPException(503, f"Ollama no encuentra el modelo {modelo}.") from None
        raise HTTPException(502, f"Ollama devolvió un error al generar {tarea}.") from None
    except ValueError as error:
        detalle = ([(e["loc"], e["type"]) for e in error.errors(include_input=False)]
                   if isinstance(error, ValidationError) else str(error))
        log.error("Respuesta inválida al generar %s: %s", tarea, detalle)
        raise HTTPException(502, "Ollama devolvió una propuesta incompleta o inválida. Pulsa Reintentar.") from None
