"""Agente de Riesgos (F6): triaje del catálogo, estimación por lotes y consolidación determinista."""
import json
import logging
import re
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from itertools import zip_longest

from httpx import TimeoutException
from pydantic import ValidationError

from app.Config.configuracion import obtener_modelo_estimacion, obtener_timeout_segundos, opciones_inferencia
from app.Config.reglas_riesgos import CATALOGO_RIESGOS
from app.Prompts.prompt_riesgos import PROMPT_ESTIMACION_RIESGOS, PROMPT_SELECCION
from app.Schemas.esquema_factores_entrada import FactoresRequestDTO
from app.Schemas.esquema_riesgos import (
    EvaluacionRiesgoIA,
    EvidenciaRiesgo,
    HorasPorGrupoDTO,
    LoteEvaluacionRiesgos,
    RiesgoDTO,
    RiesgoResponseDTO,
)
from app.Services.calculo_estimacion import normalizar
from app.Services.cliente_ollama import MODELO_KEEP_ALIVE, obtener_cliente_ollama, solicitar_json


log = logging.getLogger("uvicorn.error")
CATALOGO = {clave: nombre for clave, nombre, _ in CATALOGO_RIESGOS}
TAMANO_LOTE = 4
CONTEXTO_RIESGOS = 4096
LIMITE_FUENTES_BYTES = 3750
_CAMPOS_DOCUMENTADOS = re.compile(r"\s+\|\s+(ID|Impacto|Probabilidad|Mitigación|Responsable|Controles):\s*", re.I)
_EXCLUSION = re.compile(r"\b(?:no|sin|excluid\w*|intact\w*|fuera de alcance)\b")
_CAMPOS_PROYECTO = (
    "riesgos", "restricciones", "integraciones", "exclusiones", "alcance", "requisitosNoFuncionales",
    "nombre", "descripcion", "objetivo", "herramientas", "lenguaje", "frameworks", "basesDatos",
)


@dataclass(frozen=True)
class _Candidato:
    id: str
    clave: str
    nombre: str
    fuente: str
    mitigacion: str | None = None
    es_documentado: bool = False


def _texto(valor) -> str:
    if isinstance(valor, str):
        return " ".join(valor.split())
    if isinstance(valor, list):
        return " | ".join(_texto(item) for item in valor if isinstance(item, str))
    return ""


def _normalizar_clave(valor: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", normalizar(valor)))


def _redondear_1(valor: float | int | None) -> float:
    if valor is None or isinstance(valor, bool):
        return 0.0
    try:
        dec = Decimal(str(valor))
    except Exception:
        return 0.0
    if not dec.is_finite() or dec <= 0:
        return 0.0
    return float(dec.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def _riesgo_documentado(texto: str) -> tuple[str, dict[str, str]]:
    descripcion, *partes = _CAMPOS_DOCUMENTADOS.split(texto)
    return descripcion, dict(zip(map(_normalizar_clave, partes[::2]), partes[1::2]))


def _id_riesgo(clave: str, nombre: str) -> str:
    if clave in CATALOGO:
        return clave
    return "f6-adicional-" + sha256(_normalizar_clave(nombre).encode()).hexdigest()[:12]


# ---------------------------------------------------------------------------
# 1. Armado de contexto desde FactoresRequestDTO
# ---------------------------------------------------------------------------

def _contexto(entrada: FactoresRequestDTO) -> dict:
    fuentes: dict[str, str] = {}
    documentados: dict[str, str] = {}
    proyecto = entrada.proyecto

    def agregar(id_fuente: str, contenido, limite: int) -> None:
        texto = _texto(contenido)
        if texto:
            fuentes[id_fuente] = texto[:limite]

    for campo in _CAMPOS_PROYECTO:
        valor = getattr(proyecto, campo)
        if isinstance(valor, list):
            for indice, item in enumerate(valor, 1):
                fuente = f"A-{campo}-{indice}"
                agregar(fuente, item, 240)
                if campo == "riesgos" and isinstance(item, str):
                    _, metadatos = _riesgo_documentado(item)
                    if metadatos:
                        documentados[fuente] = _texto(item)
        else:
            agregar(f"A-{campo}", valor, 320)

    for indice, necesidad in enumerate(proyecto.necesidades, 1):
        agregar(
            f"CU-{indice}",
            _texto([
                necesidad.nombre,
                necesidad.detalle,
                _texto(necesidad.aplicaciones),
                _texto(necesidad.criterios),
            ]),
            260,
        )

    for indice, req in enumerate(entrada.requerimientos, 1):
        codigo = _texto(req.codigo) or f"REQ-{indice:03}"
        agregar(
            codigo,
            _texto([
                req.nombre,
                req.descripcion,
                req.lenguaje,
                req.plataforma,
                req.complejidadCodigo,
                req.complejidadRequerimiento,
                f"usabilidad {req.usabilidad}",
                f"esfuerzo {req.esfuerzo} h",
            ]),
            235,
        )

    directas, analisis, requerimientos = [], [], []
    for clave in fuentes:
        if clave.startswith(("A-riesgos", "A-restricciones", "A-integraciones")):
            directas.append(clave)
        elif clave.startswith("A-"):
            analisis.append(clave)
        else:
            requerimientos.append(clave)

    seleccion: dict[str, str] = {}
    for fila in zip_longest(directas, requerimientos, analisis):
        for clave in fila:
            if clave:
                seleccion[clave] = fuentes[clave]
                if len(json.dumps(seleccion, ensure_ascii=False).encode("utf-8")) > LIMITE_FUENTES_BYTES:
                    del seleccion[clave]

    resumen = {
        "totalRequerimientos": entrada.resumen.totalRequerimientos,
        "horasDesarrolloTotal": entrada.resumen.horasDesarrolloTotal,
    }
    return {"fuentes": seleccion, "documentados": documentados, "resumen": resumen}


# ---------------------------------------------------------------------------
# 2. Transporte Ollama (streaming silencioso para aplicar timeout total real)
# ---------------------------------------------------------------------------

def _pedir(prompt: str, datos: dict, formato: dict, tokens: int) -> str:
    parametros = {
        "model": obtener_modelo_estimacion(),
        "think": False,
        "keep_alive": MODELO_KEEP_ALIVE,
        "format": formato,
        "options": {**opciones_inferencia(), "num_ctx": CONTEXTO_RIESGOS, "num_predict": tokens},
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": json.dumps(datos, ensure_ascii=False, separators=(",", ":"))},
        ],
    }
    return solicitar_json(
        obtener_cliente_ollama(), parametros, obtener_timeout_segundos(),
        al_fragmento=lambda _fragmento: None,
    )


# ---------------------------------------------------------------------------
# 3. Fase 1 — Triaje rápido del catálogo F6 (con división ante truncamiento)
# ---------------------------------------------------------------------------

def _seleccionar(contexto: dict, catalogo: tuple, adicionales: bool = True) -> list[_Candidato]:
    fuentes = contexto["fuentes"]
    referencia = {"type": "string", "enum": list(fuentes)}
    decision = {"anyOf": [referencia, {"type": "null"}]}
    propiedades = {clave: decision for clave, _, _ in catalogo}
    if adicionales:
        propiedades["adicionales"] = {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"nombre": {"type": "string"}, "fuente": referencia},
                "required": ["nombre", "fuente"],
                "additionalProperties": False,
            },
        }
    formato = {
        "type": "object",
        "properties": propiedades,
        "required": list(propiedades),
        "additionalProperties": False,
    }
    datos: dict = {"catalogo": catalogo, "fuentes": fuentes}
    if adicionales and len(catalogo) != len(CATALOGO):
        datos["nombresDelCatalogoCompleto"] = list(CATALOGO.values())
    seleccion = json.loads(_pedir(PROMPT_SELECCION, datos, formato, 512))
    if not isinstance(seleccion, dict) or set(seleccion) != set(propiedades):
        raise ValueError("Falta la evaluación de una clave del catálogo F6.")

    candidatos: list[_Candidato] = []
    for clave, nombre, _ in catalogo:
        fuente = seleccion[clave]
        if fuente is not None:
            if not isinstance(fuente, str) or fuente not in fuentes:
                raise ValueError("Referencia F6 desconocida.")
            candidatos.append(_Candidato(id=clave, clave=clave, nombre=nombre, fuente=fuente))

    if not isinstance(seleccion.get("adicionales", []), list):
        raise ValueError("Formato inválido de riesgos adicionales.")
    nombres = {_normalizar_clave(nombre) for nombre in CATALOGO.values()}
    for fila in seleccion.get("adicionales", []):
        if not isinstance(fila, dict):
            raise ValueError("Riesgo adicional inválido.")
        nombre = _texto(fila.get("nombre"))
        fuente = _texto(fila.get("fuente"))
        clave_norm = _normalizar_clave(nombre)
        if not clave_norm or len(nombre) > 300 or fuente not in fuentes:
            raise ValueError("Riesgo adicional sin nombre o fuente verificable.")
        if clave_norm not in nombres:
            candidatos.append(_Candidato(id=_id_riesgo("adicional", nombre), clave="adicional", nombre=nombre, fuente=fuente))
            nombres.add(clave_norm)
    return candidatos


def _seleccionar_por_lotes(contexto: dict, catalogo: tuple, adicionales: bool = True) -> list[_Candidato]:
    try:
        return _seleccionar(contexto, catalogo, adicionales)
    except (ValueError, TimeoutException) as error:
        log.warning("F6: selección de %d criterios interrumpida (%s)", len(catalogo), type(error).__name__)
        if len(catalogo) <= 1:
            raise
    mitad = len(catalogo) // 2
    return (
        _seleccionar_por_lotes(contexto, catalogo[:mitad], False)
        + _seleccionar_por_lotes(contexto, catalogo[mitad:], adicionales)
    )


def _incorporar_documentados(candidatos: list[_Candidato], documentados: dict[str, str]) -> list[_Candidato]:
    por_fuente: dict[str, str] = {}
    resultado: dict[str, _Candidato] = {}
    for candidato in candidatos:
        if candidato.fuente not in documentados:
            resultado.setdefault(candidato.id, candidato)
        elif candidato.fuente not in por_fuente:
            por_fuente[candidato.fuente] = candidato.clave

    for fuente, texto in documentados.items():
        descripcion, campos = _riesgo_documentado(texto)
        clave = por_fuente.get(fuente, "adicional")
        nombre = CATALOGO[clave] if clave in CATALOGO else " — ".join(filter(None, (campos.get("id"), descripcion)))[:300]
        id_fila = _id_riesgo(clave, nombre)
        resultado.setdefault(
            id_fila,
            _Candidato(
                id=id_fila, clave=clave, nombre=nombre, fuente=fuente,
                mitigacion=campos.get("mitigacion"), es_documentado=True,
            ),
        )
    return list(resultado.values())


# ---------------------------------------------------------------------------
# 4. Fase 2 — Estimación unificada en lotes de 4 (baja latencia)
# ---------------------------------------------------------------------------

def _esquema_lote(lote: list[_Candidato]) -> dict:
    esquema_fila = EvaluacionRiesgoIA.model_json_schema()
    definiciones = esquema_fila.pop("$defs", {})
    esquema_fila["properties"]["id"] = {"type": "string", "enum": [item.id for item in lote]}
    esquema_fila["required"] = ["id", "estado", "fuente", "cita", "horas", "justificacion"]
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["riesgos"],
        "properties": {
            "riesgos": {
                "type": "array",
                "items": esquema_fila,
                "minItems": len(lote),
                "maxItems": len(lote),
            }
        },
        **({"$defs": definiciones} if definiciones else {}),
    }


def _pedir_lote(contexto: dict, lote: list[_Candidato], *, reintento: bool = False) -> dict[str, EvaluacionRiesgoIA]:
    fuentes_lote = {item.fuente: contexto["fuentes"][item.fuente] for item in lote if item.fuente in contexto["fuentes"]}
    riesgos_lote = [
        {
            "id": item.id,
            "nombre": item.nombre,
            "fuente": item.fuente,
            **({"mitigacion": item.mitigacion} if item.mitigacion else {}),
        }
        for item in lote
    ]
    datos: dict = {
        "riesgos_a_evaluar": riesgos_lote,
        "fuentes": fuentes_lote,
        "resumen": contexto["resumen"],
    }
    prompt = PROMPT_ESTIMACION_RIESGOS
    if reintento:
        prompt += " Usa frases muy breves y copia la cita literal exacta de la fuente."

    contenido = _pedir(prompt, datos, _esquema_lote(lote), 120 + 160 * len(lote))
    filas = LoteEvaluacionRiesgos.model_validate_json(contenido).riesgos
    ids_esperados = {item.id for item in lote}
    evaluaciones: dict[str, EvaluacionRiesgoIA] = {}
    for fila in filas:
        if not isinstance(fila, dict):
            continue
        id_fila = fila.get("id")
        if not isinstance(id_fila, str) or id_fila not in ids_esperados or id_fila in evaluaciones:
            continue
        try:
            evaluaciones[id_fila] = EvaluacionRiesgoIA.model_validate(fila)
        except ValidationError:
            continue
    return evaluaciones


def _estimar_lotes(contexto: dict, candidatos: list[_Candidato]) -> dict[str, EvaluacionRiesgoIA]:
    evaluaciones: dict[str, EvaluacionRiesgoIA] = {}
    for inicio in range(0, len(candidatos), TAMANO_LOTE):
        lote = candidatos[inicio:inicio + TAMANO_LOTE]
        log.info("F6: estimando lote %d-%d de %d riesgos", inicio + 1, inicio + len(lote), len(candidatos))
        try:
            resueltas = _pedir_lote(contexto, lote)
        except (ValueError, TimeoutException) as error:
            log.warning("F6: lote de %d riesgos falló (%s)", len(lote), type(error).__name__)
            resueltas = {}
        evaluaciones.update(resueltas)

        for faltante in [item for item in lote if item.id not in resueltas]:
            try:
                individual = _pedir_lote(contexto, [faltante], reintento=True)
            except (ValueError, TimeoutException) as error:
                log.warning("F6: reintento individual de %s falló (%s)", faltante.id, type(error).__name__)
                individual = {}
            if faltante.id in individual:
                evaluaciones[faltante.id] = individual[faltante.id]
    return evaluaciones


# ---------------------------------------------------------------------------
# 5. Fase 3 — Validación interna de evidencia y consolidación a RiesgoResponseDTO
# ---------------------------------------------------------------------------

def _recuperar_evidencia(
    fuente_id: str | None,
    cita: str | None,
    fuentes: dict[str, str],
    fuente_respaldo: str,
) -> EvidenciaRiesgo | None:
    texto_cita = _texto(cita).strip('"“”«»').strip()[:260]
    if texto_cita:
        id_propuesto = _texto(fuente_id).casefold()
        coincidencias = [
            (clave, texto) for clave, texto in fuentes.items() if texto_cita.casefold() in texto.casefold()
        ]
        confirmado = next((clave for clave, _ in coincidencias if clave.casefold() == id_propuesto), None)
        if confirmado is None and any(clave == fuente_respaldo for clave, _ in coincidencias):
            confirmado = fuente_respaldo
        if confirmado is None and len(coincidencias) == 1:
            confirmado = coincidencias[0][0]
        if confirmado is not None:
            fuente_real = fuentes[confirmado]
            inicio = fuente_real.casefold().index(texto_cita.casefold())
            return EvidenciaRiesgo(fuente=confirmado, cita=fuente_real[inicio:inicio + len(texto_cita)])
    return None


def _normalizar_horas(horas: HorasPorGrupoDTO | None) -> HorasPorGrupoDTO:
    if horas is None:
        return HorasPorGrupoDTO()
    return HorasPorGrupoDTO(
        gestion=_redondear_1(horas.gestion),
        desarrollo=_redondear_1(horas.desarrollo),
        calidad=_redondear_1(horas.calidad),
        ito=_redondear_1(horas.ito),
    )


def consolidar(
    candidatos: list[_Candidato],
    evaluaciones: dict[str, EvaluacionRiesgoIA],
    contexto: dict,
) -> RiesgoResponseDTO:
    fuentes = contexto["fuentes"]
    riesgos: list[RiesgoDTO] = []

    for candidato in candidatos:
        ev = evaluaciones.get(candidato.id)
        if ev is None:
            riesgos.append(RiesgoDTO(
                nombre=candidato.nombre,
                horas=HorasPorGrupoDTO(),
                justificacion="Riesgo identificado en el proyecto; requiere estimación manual del equipo.",
            ))
            continue

        evidencia = _recuperar_evidencia(ev.fuente, ev.cita, fuentes, candidato.fuente)
        if ev.estado == "no_aplica":
            if evidencia and (
                evidencia.fuente.startswith("A-exclusiones") or _EXCLUSION.search(_normalizar_clave(evidencia.cita))
            ):
                continue
            riesgos.append(RiesgoDTO(
                nombre=candidato.nombre,
                horas=HorasPorGrupoDTO(),
                justificacion="No se confirmó exclusión explícita; revisar si requiere contingencia.",
            ))
            continue

        if ev.estado == "con_esfuerzo":
            horas = _normalizar_horas(ev.horas)
            if horas.total > 0:
                riesgos.append(RiesgoDTO(
                    nombre=candidato.nombre,
                    horas=horas,
                    justificacion=ev.justificacion,
                ))
                continue

        riesgos.append(RiesgoDTO(
            nombre=candidato.nombre,
            horas=HorasPorGrupoDTO(),
            justificacion=ev.justificacion,
        ))

    return RiesgoResponseDTO(riesgos=riesgos)


# ---------------------------------------------------------------------------
# 6. Punto de entrada principal
# ---------------------------------------------------------------------------

def generar_riesgos(entrada: FactoresRequestDTO) -> RiesgoResponseDTO:
    contexto = _contexto(entrada)
    if not contexto["fuentes"]:
        return RiesgoResponseDTO(riesgos=[])

    candidatos = _seleccionar_por_lotes(contexto, CATALOGO_RIESGOS)
    candidatos = _incorporar_documentados(candidatos, contexto["documentados"])
    contexto["fuentes"].update(contexto["documentados"])

    if not candidatos:
        return RiesgoResponseDTO(riesgos=[])

    evaluaciones = _estimar_lotes(contexto, candidatos)
    return consolidar(candidatos, evaluaciones, contexto)
