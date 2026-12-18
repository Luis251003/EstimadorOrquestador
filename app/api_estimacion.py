"""Rutas del contrato de estimación; usan el mismo servicio que el terminal."""
import logging
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from pydantic import TypeAdapter

from app.Schemas.esquema_estimacion import RespuestaEstimacion, ResumenEstimacion
from app.Schemas.esquema_integracion_estimacion import (
    DatosAnalisisResponseDTO, RequerimientoResponseDTO, listar_requerimientos,
)
from app.Services.servicio_estimacion import ServicioEstimacion

log = logging.getLogger(__name__)
consola = logging.getLogger('uvicorn.error')

Formato = Literal['estructurado', 'actual']
Respuesta = list[RequerimientoResponseDTO] | RespuestaEstimacion
_serializador = TypeAdapter(Respuesta)


def crear_router_estimacion(servicio=None):
    router = APIRouter(prefix='/api/a1/estimaciones', tags=['A1 - Estimación'])
    servicio = servicio if servicio is not None else ServicioEstimacion()

    def formatear_respuesta(identificador, respuesta: RespuestaEstimacion, formato: Formato | None):
        if formato == 'actual' or respuesta.resultado is None:
            return respuesta
        entrada = servicio.obtener_entrada(identificador)
        if formato is None and not entrada.ids_necesidades:
            return respuesta
        return listar_requerimientos(respuesta.resultado, entrada)

    def completar(identificador, formato: Formato | None):
        try:
            servicio.completar(identificador)
        except KeyError:
            raise HTTPException(404, 'Análisis no encontrado.') from None
        except Exception as error:
            log.error('Fallo estimación id=%s tipo=%s', identificador, type(error).__name__)
            raise HTTPException(502, detail={
                'id': str(identificador),
                'mensaje': 'No se pudo completar el análisis. La entrada se conserva para reintentar.',
            }) from None

        guardada = RespuestaEstimacion.model_validate(servicio.consultar(identificador))
        respuesta = formatear_respuesta(identificador, guardada, formato)
        consola.info('[Estimación A1 %s] JSON final\n%s', identificador,
                     _serializador.dump_json(respuesta, indent=2, by_alias=True).decode('utf-8'))
        return respuesta

    @router.post('', response_model=list[RequerimientoResponseDTO], status_code=201)
    def crear(entrada: DatosAnalisisResponseDTO, response: Response):
        """Genera los requerimientos y devuelve el contrato estructurado."""
        identificador = servicio.crear(entrada.como_entrada())
        salida = completar(identificador, 'estructurado')
        response.headers['Location'] = f'/api/a1/estimaciones/{identificador}'
        return salida

    @router.get('', response_model=list[ResumenEstimacion])
    def listar():
        return servicio.repo.listar()

    @router.get('/{id}', response_model=Respuesta)
    def consultar(id: UUID, formato: Formato = 'estructurado'):
        try:
            respuesta = RespuestaEstimacion.model_validate(servicio.consultar(id))
        except KeyError:
            raise HTTPException(404, 'Análisis no encontrado.') from None
        return formatear_respuesta(id, respuesta, formato)

    @router.post('/{id}/reanudar', response_model=Respuesta)
    def reanudar(id: UUID, formato: Formato | None = None):
        return completar(id, formato)

    return router
