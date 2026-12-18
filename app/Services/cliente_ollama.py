"""Transporte JSON de Ollama compartido por los agentes; no imprime ni importa UI."""
import time
from atexit import register
from threading import Lock

from httpx import Limits, ReadTimeout
from ollama import Client

from app.Config.configuracion import obtener_host, obtener_timeout_segundos

MODELO_KEEP_ALIVE = '15m'
_cliente = None
_bloqueo_cliente = Lock()


class LimiteRespuestaOllama(ValueError):
    """El modelo agotó el contexto o el límite de generación."""


def obtener_cliente_ollama() -> Client:
    """Comparte el pool HTTP entre los agentes del mismo proceso."""
    global _cliente
    with _bloqueo_cliente:
        if _cliente is None:
            _cliente = Client(
                host=obtener_host(), timeout=obtener_timeout_segundos(),
                limits=Limits(max_connections=100, max_keepalive_connections=20, keepalive_expiry=60),
            )
            register(_cliente.close)
        return _cliente


def solicitar_json(cliente, parametros, timeout, *, al_fragmento=None, al_respuesta=None):
    """Devuelve solo respuestas completas. Los adaptadores pueden observar eventos.

    Sin observador de fragmentos usa respuesta única; con él aplica también el
    plazo total durante el streaming. El esquema lo valida el agente consumidor.
    """
    if al_fragmento is None:
        respuesta = cliente.chat(**{**parametros, 'stream': False})
        if getattr(respuesta, 'done_reason', None) == 'length':
            raise LimiteRespuestaOllama('Ollama devolvió una respuesta incompleta; el JSON no se guardó.')
        if getattr(respuesta, 'done', True) is False:
            raise ValueError('Ollama devolvió una respuesta incompleta; el JSON no se guardó.')
        contenido = respuesta.message.content
    else:
        inicio = time.monotonic()
        fragmentos, completo = [], False
        flujo = cliente.chat(**{**parametros, 'stream': True})
        try:
            for respuesta in flujo:
                if time.monotonic() - inicio >= timeout:
                    raise ReadTimeout('Se agotó el tiempo total durante la recepción de Ollama.')
                contenido = respuesta.message.content or ''
                if contenido:
                    fragmentos.append(contenido)
                    al_fragmento(contenido)
                if respuesta.done:
                    if getattr(respuesta, 'done_reason', None) == 'length':
                        raise LimiteRespuestaOllama('Ollama cortó la respuesta; el JSON no se guardó.')
                    completo = True
                    break
            if not completo:
                raise ValueError('La transmisión terminó incompleta; el JSON no se guardó.')
            contenido = ''.join(fragmentos)
        finally:
            cerrar = getattr(flujo, 'close', None)
            if cerrar is not None:
                cerrar()
    if not contenido or not contenido.strip():
        raise ValueError('Ollama terminó sin devolver contenido JSON.')
    if al_respuesta is not None:
        al_respuesta(respuesta)
    return contenido