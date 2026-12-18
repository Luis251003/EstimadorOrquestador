"""Estimación contextual F5 y consolidación determinista de horas directas."""

import json
import math
import re
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
from statistics import mean, median
from typing import get_args

from pydantic import ValidationError

from app.Config.configuracion import obtener_modelo_estimacion, obtener_timeout_segundos, opciones_inferencia
from app.Prompts.prompt_factores_estaticos import FORMATO_EQUIPO, FORMATO_ITO, PROMPT_FACTORES_ESTATICOS
from app.Schemas.esquema_factores_estaticos import (
    DecisionF5, EntradaF5, EtapaITO, FactorEstimadoF5, LoteF5, RespuestaF5, TotalesF5,
)
from app.Services.calculo_estimacion import normalizar
from app.Services.cliente_ollama import MODELO_KEEP_ALIVE, obtener_cliente_ollama, solicitar_json


LIMITE_HORAS = Decimal("120")
TAMANO_LOTE = 5
CAMPOS_ANALISIS = (
    "notasF5", "exclusiones", "alcance", "descripcion", "objetivo", "problema", "restricciones",
    "observaciones", "entregables", "integraciones", "lenguaje", "frameworks",
    "basesDatos", "herramientas", "requisitosNoFuncionales", "riesgos",
)
CLAVES_EVIDENCIA = frozenset(CAMPOS_ANALISIS) - {"lenguaje", "frameworks", "basesDatos", "herramientas"}
EXCLUSION = re.compile(r"\b(?:fuera del alcance|se excluy\w*|no (?:se )?(?:aplica|requiere|incluy\w*|realiz\w*|contempla)|queda excluid\w*)\b")
PALABRAS_GENERICAS = {"para", "del", "las", "los", "una", "con", "soporte", "administrador", "equipo"}


def redondear_media_hora(valor: float) -> float:
    if not math.isfinite(valor) or valor < 0:
        return 0.0
    acotado = min(LIMITE_HORAS, Decimal(str(valor)))
    return float((acotado * 2).quantize(Decimal(1), rounding=ROUND_HALF_UP) / 2)


def _resumen(entrada: EntradaF5, max_detalle: int = 25) -> dict:
    horas = [Decimal(str(fila.esfuerzoHoras or 0)) for fila in entrada.requerimientos]
    conteo = dict.fromkeys(("Simple", "Promedio", "Complejo"), 0)
    for fila in entrada.requerimientos:
        nivel = fila.complejidad.strip().capitalize()
        conteo[nivel if nivel in conteo else "Promedio"] += 1
    total = sum(horas) if entrada.baseDesarrollo is None else entrada.baseDesarrollo
    return {
        "cantidad": len(horas), "complejidad": conteo, "horas_totales": float(round(total, 2)),
        "media_h": float(round(mean(horas), 2)), "mediana_h": float(round(median(horas), 2)),
        "detalle": [
            {"codigo": fila.codigo, "nombre": fila.nombre[:110], "complejidad": fila.complejidad,
             "horas": fila.esfuerzoHoras, "alcance": " ".join(fila.detalle.split())[:100]}
            for fila in entrada.requerimientos[:max_detalle]
        ],
    }


def _contexto(entrada: EntradaF5, lote) -> dict:
    proyecto = {"nombre": str(entrada.analisis.get("nombre", ""))[:150]}
    evidencias = []

    def agregar_evidencia(fuente: str, texto: str):
        if len(evidencias) < 36:
            evidencias.append({"id": f"E{len(evidencias) + 1}", "fuente": fuente, "texto": texto})

    for campo in CAMPOS_ANALISIS:
        valor = entrada.analisis.get(campo)
        if isinstance(valor, list):
            valor = " | ".join(item for item in valor if isinstance(item, str))
        if isinstance(valor, str) and valor.strip():
            partes = re.split(r"(?<=[.!?])\s+|\n|\s+\|\s+", valor)
            if campo in CLAVES_EVIDENCIA:
                for parte in partes[:5]:
                    limpio = " ".join(parte.split())[:280]
                    if limpio:
                        agregar_evidencia(campo, limpio)
            else:
                proyecto[campo] = " ".join(valor.split())[:160]
    resumen = _resumen(entrada)
    for fila in resumen["detalle"][:10]:
        agregar_evidencia("requerimiento", " / ".join(parte for parte in (fila["nombre"], fila["alcance"]) if parte))
    if lote[0].estructura == "etapas":
        evidencias = [fila for fila in evidencias if _relacionada(lote[0].nombre, fila["texto"])]
    previo = [
        {"id": fila.id, "nombre": fila.nombre[:110], "alcance": " ".join(fila.detalle.split())[:115]}
        for fila in entrada.trabajoPrevio
        if any(_relacionada(factor.nombre, f"{fila.nombre} {fila.detalle}") for factor in lote)
    ][:20]
    factores = [
        {**fila.model_dump(), "evidencias_relacionadas": [
            elemento["id"] for elemento in evidencias if _relacionada(fila.nombre, elemento["texto"])
        ]}
        for fila in lote
    ]
    return {
        "proyecto": proyecto, "requerimientos": resumen, "trabajo_previo": previo, "evidencias": evidencias,
        "factores_a_evaluar": factores,
    }


def _relacionada(nombre: str, texto: str) -> bool:
    nombre = normalizar(nombre)
    texto = normalizar(texto)
    if "soporte ito" in nombre:
        if EXCLUSION.search(texto) and re.search(r"\b(?:ito|infraestructura)\b", texto):
            return True
        if "bd sql" in nombre and re.search(r"\b(?:postgresql|postgres|mysql|oracle)\b", texto):
            return True
        if nombre.endswith(" de fs") and re.search(r"\b(?:sistema de archivos|filesystem|file system)\b", texto):
            return True
    claves = {palabra[:5] for palabra in re.findall(r"\w{3,}", nombre) if palabra not in PALABRAS_GENERICAS}
    return any(palabra[:5] in claves for palabra in re.findall(r"\w{3,}", texto))


def _pendiente(id_factor: str, motivo: str) -> FactorEstimadoF5:
    return FactorEstimadoF5(id=id_factor, estado="pendiente", justificacion=motivo)


def _justificacion_legible(texto: str) -> str:
    if len(texto) < 280 or texto.endswith((".", "!", "?")):
        return texto
    ultimo_punto = max(texto.rfind(". "), texto.rfind("! "), texto.rfind("? "))
    return texto[:ultimo_punto + 1] if ultimo_punto > 0 else texto


def _resolver(factor, decision: DecisionF5, contexto: dict) -> FactorEstimadoF5:
    justificacion = _justificacion_legible(decision.justificacion)
    if decision.estado == "pendiente":
        return _pendiente(factor.id, justificacion)

    fuente = next((fila for fila in contexto["evidencias"] if fila["id"] == decision.evidencia_id), None)
    evidencia = fuente["texto"] if fuente else None
    if decision.estado == "no_aplica":
        exclusion_explicita = fuente and _relacionada(factor.nombre, evidencia) and (
            fuente["fuente"] == "exclusiones" or EXCLUSION.search(normalizar(evidencia))
        )
        cubierto_por = None
        if not exclusion_explicita and decision.cubierto_por:
            previo = next((fila for fila in contexto["trabajo_previo"] if fila["id"] == decision.cubierto_por), None)
            evidencia = " / ".join(parte for parte in (previo["nombre"], previo["alcance"]) if parte) if previo else None
            cubierto_por = decision.cubierto_por if previo else None
        elif not exclusion_explicita:
            evidencia = None
        if not evidencia:
            return _pendiente(factor.id, "Confirma la exclusión o el trabajo previo que cubre esta actividad.")
        return FactorEstimadoF5(id=factor.id, estado="no_aplica", justificacion=justificacion,
                               evidencia=evidencia, cubiertoPor=cubierto_por)

    if decision.cubierto_por and decision.cubierto_por != decision.evidencia_id:
        return _pendiente(factor.id, "Delimita el esfuerzo adicional frente al trabajo previo indicado.")
    if not fuente or fuente["fuente"] == "exclusiones" or not decision.nivel_esfuerzo:
        return _pendiente(factor.id, "Falta alcance documentado para justificar las horas de esta actividad.")
    desarrollo = calidad = 0.0
    etapas = {}
    if factor.estructura == "equipo":
        if decision.horas_desarrollo_sugeridas is None or decision.horas_calidad_sugeridas is None:
            return _pendiente(factor.id, "Falta la distribución de horas por equipo.")
        desarrollo = redondear_media_hora(decision.horas_desarrollo_sugeridas)
        if not normalizar(factor.nombre).startswith("soporte a implementacion"):
            calidad = redondear_media_hora(decision.horas_calidad_sugeridas)
    else:
        etapas = {etapa: redondear_media_hora(horas) for etapa, horas in (decision.horas_etapas or {}).items()}
        if sum(etapas.values()) > LIMITE_HORAS:
            return _pendiente(factor.id, "Confirma el alcance y las horas ITO por fase. La propuesta supera 120 h.")
    total = desarrollo + calidad + sum(etapas.values())
    if total == 0:
        return _pendiente(factor.id, "Confirma el esfuerzo directo o documenta que la actividad no aplica.")
    return FactorEstimadoF5(
        id=factor.id, estado="estimado", nivelEsfuerzo=decision.nivel_esfuerzo,
        horasDesarrollo=desarrollo, horasCalidad=calidad, horasEtapas=etapas,
        horasTotales=total, justificacion=justificacion, evidencia=evidencia,
    )


def _decisiones(texto: str, ids: set[str], es_equipo: bool) -> dict[str, DecisionF5]:
    filas = LoteF5.model_validate_json(texto).factores
    identificadores = Counter(fila.get("id") for fila in filas if isinstance(fila.get("id"), str))
    individuales = {}
    for fila in filas:
        id_factor = fila.get("id")
        if not isinstance(id_factor, str) or id_factor not in ids or identificadores[id_factor] != 1:
            continue
        sin_distribucion = {"horas_etapas": None} if es_equipo else {
            "horas_desarrollo_sugeridas": None, "horas_calidad_sugeridas": None,
        }
        try:
            individuales[id_factor] = DecisionF5.model_validate({**fila, **sin_distribucion})
        except ValidationError:
            continue
    return individuales


def _esquema_lote(lote, es_equipo: bool) -> dict:
    esquema = DecisionF5.model_json_schema()
    campos = esquema["properties"]
    campos["id"] = {"type": "string", "enum": [fila.id for fila in lote]}
    numero = {"type": "number", "minimum": 0}
    if es_equipo:
        campos.pop("horas_etapas")
        campos["horas_desarrollo_sugeridas"] = numero
        campos["horas_calidad_sugeridas"] = numero
    else:
        campos.pop("horas_desarrollo_sugeridas")
        campos.pop("horas_calidad_sugeridas")
        etapas = get_args(EtapaITO)
        campos["horas_etapas"] = {"type": "object", "additionalProperties": False, "required": list(etapas),
                                  "properties": dict.fromkeys(etapas, numero)}
    esquema["required"] = list(campos)
    return {"type": "object", "additionalProperties": False, "required": ["factores"],
            "properties": {"factores": {"type": "array", "items": esquema,
                                        "minItems": len(lote), "maxItems": len(lote)}}}


def _lotes(factores):
    for estructura in ("equipo", "etapas"):
        grupo = [fila for fila in factores if fila.estructura == estructura]
        tamano = TAMANO_LOTE if estructura == "equipo" else 1
        for inicio in range(0, len(grupo), tamano):
            yield estructura == "equipo", grupo[inicio:inicio + tamano]


def generar_factores_estaticos(entrada: EntradaF5) -> RespuestaF5:
    modelo = obtener_modelo_estimacion()
    cliente = obtener_cliente_ollama()
    timeout = obtener_timeout_segundos()
    por_id = {}
    for es_equipo, lote in _lotes(entrada.factores):
        contexto = _contexto(entrada, lote)
        if not es_equipo and not contexto["evidencias"] and not contexto["trabajo_previo"]:
            fila = lote[0]
            por_id[fila.id] = _pendiente(fila.id, "Confirma el trabajo de este perfil ITO y las fases en que interviene.")
            continue
        parametros = {
            "model": modelo, "format": _esquema_lote(lote, es_equipo), "think": False, "keep_alive": MODELO_KEEP_ALIVE,
            "messages": [
                {"role": "system", "content": PROMPT_FACTORES_ESTATICOS + "\n\n" + (FORMATO_EQUIPO if es_equipo else FORMATO_ITO)},
                {"role": "user", "content": json.dumps(contexto, ensure_ascii=False, separators=(",", ":"))},
            ],
            "options": {**opciones_inferencia(), "temperature": 0.15, "top_p": 0.9, "num_predict": 2000},
        }
        texto = solicitar_json(cliente, parametros, timeout)
        decisiones = _decisiones(texto, {fila.id for fila in lote}, es_equipo)
        for fila in lote:
            decision = decisiones.get(fila.id)
            por_id[fila.id] = _resolver(fila, decision, contexto) if decision else _pendiente(
                fila.id, "La respuesta no incluyó una propuesta válida para esta actividad.")
    resultados = [por_id[fila.id] for fila in entrada.factores]
    desarrollo = sum(fila.horasDesarrollo for fila in resultados)
    calidad = sum(fila.horasCalidad for fila in resultados)
    ito = sum(sum(fila.horasEtapas.values()) for fila in resultados)
    return RespuestaF5(factores=resultados, modeloUsado=modelo,
                       totales=TotalesF5(desarrollo=desarrollo, calidad=calidad, ito=ito, total=desarrollo + calidad + ito))
