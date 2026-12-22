"""Evalúa el catálogo de factores comunes con el modelo de estimación de Ollama."""

from app.Config.configuracion import obtener_modelo_estimacion, obtener_timeout_segundos, opciones_inferencia
from app.Prompts.prompt_factores_comunes import PROMPT_FACTORES_COMUNES
from app.Schemas.esquema_factores_comunes import FactorComunRequestDTO, FactorEvaluadoResponse, validar_respuesta
from app.Services.cliente_ollama import MODELO_KEEP_ALIVE, obtener_cliente_ollama, solicitar_json


class ContextoFactoresComunesExcedido(Exception):
    """La entrada y la respuesta esperada exceden el contexto disponible."""


def generar_factores_comunes(entrada: FactorComunRequestDTO) -> FactorEvaluadoResponse:
    opciones = opciones_inferencia()
    lotes = _preparar_lotes(entrada, opciones["num_ctx"])
    cliente = obtener_cliente_ollama()
    modelo = obtener_modelo_estimacion()
    timeout = obtener_timeout_segundos()
    factores = []
    for lote, contexto, tokens_disponibles in lotes:
        ids = [factor.id for factor in lote.catalogo]
        esquema = FactorEvaluadoResponse.model_json_schema()
        esquema["properties"]["factores"].update(minItems=len(ids), maxItems=len(ids))
        esquema["$defs"]["FactorEvaluadoAgente"]["properties"]["factorId"]["enum"] = ids

        contenido = solicitar_json(
            cliente,
            {
                "model": modelo,
                "keep_alive": MODELO_KEEP_ALIVE,
                "format": esquema,
                "options": {**opciones, "num_predict": tokens_disponibles},
                "messages": [
                    {"role": "system", "content": PROMPT_FACTORES_COMUNES},
                    {"role": "user", "content": contexto},
                ],
            },
            timeout,
        )
        respuesta = FactorEvaluadoResponse.model_validate_json(contenido)
        validar_respuesta(lote, respuesta)
        evaluados = {factor.factorId: factor for factor in respuesta.factores}
        factores.extend(evaluados[identificador] for identificador in ids)
    return FactorEvaluadoResponse(factores=factores)


def _preparar_lotes(entrada: FactorComunRequestDTO, num_ctx: int):
    contexto = entrada.model_dump_json(exclude_defaults=True)
    # Presupuesto conservador para Qwen: hasta un token por byte de entrada,
    # más margen para la plantilla de chat, el razonamiento y la respuesta.
    cantidad = len(entrada.catalogo)
    bytes_entrada = len((PROMPT_FACTORES_COMUNES + contexto).encode("utf-8"))
    tokens_disponibles = num_ctx - bytes_entrada - 128
    if tokens_disponibles >= 512 + 160 * cantidad:
        return [(entrada, contexto, tokens_disponibles)]
    if cantidad == 1:
        raise ContextoFactoresComunesExcedido(
            "El proyecto y un factor del catálogo superan el contexto disponible. "
            "Reduce el texto enviado o amplía OLLAMA_NUM_CTX."
        )
    mitad = cantidad // 2
    primero = entrada.model_copy(update={"catalogo": entrada.catalogo[:mitad]})
    segundo = entrada.model_copy(update={"catalogo": entrada.catalogo[mitad:]})
    return _preparar_lotes(primero, num_ctx) + _preparar_lotes(segundo, num_ctx)
