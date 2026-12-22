"""Ruta de generación de factores del agente 2."""
import logging
from typing import Literal

from fastapi import APIRouter, HTTPException
from httpx import RequestError, TimeoutException
from ollama import ResponseError
from pydantic import ValidationError

from app.Config.catalogo_factores_comunes import REGLAS_F1
from app.Config.configuracion import obtener_modelo_estimacion

from app.Agents.agente_factores import EntradaFactores, Evaluaciones, calcular_factores, generar
from app.Agents.agente_factores_comunes import ContextoFactoresComunesExcedido, generar_factores_comunes
from app.Agents.agente_testing import EntradaTesting, RespuestaTesting, generar_testing
from app.Agents.agente_factores_estaticos import generar_factores_estaticos
from app.Agents.agente_riesgos import EntradaRiesgos, RespuestaRiesgos, generar_riesgos
from app.Schemas.esquema_factores import ComunesResponseDTO, FactoresResponseDTO
from app.Schemas.esquema_factores_comunes import FactorCatalogoAgente, FactorComunRequestDTO, FactorEvaluadoResponse
from app.Schemas.esquema_factores_estaticos import EntradaF5, RespuestaF5

router = APIRouter(prefix="/api/a2", tags=["A2 - Factores"])
log = logging.getLogger(__name__)


@router.post("/factores", response_model=FactoresResponseDTO | ComunesResponseDTO)
def proponer_factores(
    entrada: EntradaFactores,
    modo: Literal["evaluado", "provisional", "comunes_provisionales"] = "evaluado",
):
    solo_comunes = modo == "comunes_provisionales"
    if modo == "evaluado":
        resultado = _solicitar_propuesta(generar, entrada, "los factores")
    else:
        resultado = calcular_factores(
            entrada, Evaluaciones(comunes=[], especificos=[]), "{}", solo_comunes=solo_comunes,
        )

    grupos = {"comunes": [], "especificos": []}
    for factor in resultado.factores:
        if factor.porcentajeBase is None:
            continue
        grupos[factor.grupo].append({
            "nombre": factor.nombre,
            "porcentaje": factor.porcentajeBase,
            "reparto": {"desarrollo": factor.porcentajeDesarrollo, "calidad": factor.porcentajeCalidad},
            "justificacion": " ".join(filter(None, (factor.comentario, factor.aviso))),
        })
    if solo_comunes:
        return ComunesResponseDTO.model_validate({"comunes": grupos["comunes"]})
    return FactoresResponseDTO.model_validate(grupos)


@router.post("/factores-comunes", response_model=FactorEvaluadoResponse)
def evaluar_factores_comunes(entrada: FactorComunRequestDTO):
    try:
        return _solicitar_propuesta(generar_factores_comunes, entrada, "los factores comunes")
    except ContextoFactoresComunesExcedido as error:
        raise HTTPException(413, str(error)) from None


@router.get("/factores-comunes/catalogo", response_model=list[FactorCatalogoAgente])
def consultar_catalogo_factores_comunes():
    return [regla.factor for regla in REGLAS_F1.values()]


@router.post("/testing", response_model=RespuestaTesting)
def proponer_testing(entrada: EntradaTesting):
    return _solicitar_propuesta(generar_testing, entrada, "el esfuerzo de Testing")


@router.post("/estaticos-ito", response_model=RespuestaF5)
def proponer_estaticos_ito(entrada: EntradaF5):
    return _solicitar_propuesta(generar_factores_estaticos, entrada, "las horas de Estáticos e ITO")


@router.post("/riesgos", response_model=RespuestaRiesgos)
def proponer_riesgos(entrada: EntradaRiesgos):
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
