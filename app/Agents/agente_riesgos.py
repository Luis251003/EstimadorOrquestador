"""Evalúa y consolida contingencias F6 en horas directas por disciplina."""
import json
import logging
import re
import unicodedata
from decimal import Decimal
from hashlib import sha256
from itertools import zip_longest
from typing import Annotated, Literal

from httpx import TimeoutException
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, StringConstraints, TypeAdapter, ValidationError, model_validator

from app.Config.configuracion import obtener_modelo_estimacion, obtener_timeout_segundos, opciones_inferencia
from app.Config.reglas_riesgos import CATALOGO_RIESGOS
from app.Prompts.prompt_riesgos import PROMPT_MITIGACION_DOCUMENTADA, PROMPT_RIESGOS, PROMPT_SELECCION
from app.Services.cliente_ollama import MODELO_KEEP_ALIVE, obtener_cliente_ollama, solicitar_json


DISCIPLINAS = ("gestion", "desarrollo", "calidad", "ito")
log = logging.getLogger("uvicorn.error")
CATALOGO = {clave: nombre for clave, nombre, _ in CATALOGO_RIESGOS}
NIVELES = ("Muy bajo", "Bajo", "Medio", "Alto", "Muy alto")
_CAMPOS_DOCUMENTADOS = re.compile(r"\s+\|\s+(ID|Impacto|Probabilidad|Mitigación|Responsable|Controles):\s*", re.I)
Texto = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Frase = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=260)]
Escala = Annotated[int, Field(strict=True, ge=1, le=5)]
HorasDirectas = Annotated[FiniteFloat, Field(strict=True, gt=0, multiple_of=0.1)]
EstadoVisible = Literal["con_esfuerzo", "sin_esfuerzo", "pendiente_estimacion"]


class Estricto(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TrabajoPrevio(Estricto):
    id: Texto
    nombre: Texto
    detalle: str = ""


class EntradaRiesgos(Estricto):
    baseDesarrollo: FiniteFloat | None = Field(default=None, ge=0)
    analisis: dict
    requerimientos: list[dict]
    trabajoPrevio: list[TrabajoPrevio] = Field(default_factory=list)
    documentos: dict[str, str] = Field(default_factory=dict)
    estimarSinPlan: bool = False
    esfuerzoPrevio: FiniteFloat | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validar_trabajos(self):
        if len({fila.id for fila in self.trabajoPrevio}) != len(self.trabajoPrevio):
            raise ValueError("Los identificadores de trabajo previo deben ser únicos.")
        return self


class Evidencia(Estricto):
    fuente: Texto
    cita: Frase


class Actividad(Estricto):
    clave: Texto
    nombre: Texto
    disciplina: Literal["gestion", "desarrollo", "calidad", "ito"]
    cantidad: int = Field(strict=True, gt=0)
    unidad: Texto
    horasPorUnidad: HorasDirectas
    fundamento: Frase
    cubiertaPor: Texto | None = None


class RiesgoEvaluado(Estricto):
    clave: Texto
    nombre: Texto | None = None
    causa: Frase
    efecto: Frase
    evidencia: Evidencia
    componentes: list[Texto] = Field(default_factory=list)
    probabilidad: Escala | None = None
    impacto: Escala | None = None
    justificacion: Frase
    faltante: Frase | None = None
    actividades: list[Actividad] = Field(default_factory=list)
    previas: list[Texto] = Field(default_factory=list)

    @property
    def estado(self) -> EstadoVisible:
        if self.actividades:
            return "con_esfuerzo"
        if self.faltante:
            return "pendiente_estimacion"
        return "sin_esfuerzo"


class Exclusion(Estricto):
    clave: Texto
    evidencia: Evidencia


class EvaluacionRiesgos(Estricto):
    riesgos: list[RiesgoEvaluado]
    noAplica: list[Exclusion] = Field(default_factory=list)


class AccionMitigacion(Estricto):
    nombre: Frase
    disciplina: Literal["gestion", "desarrollo", "calidad", "ito"]
    horas: HorasDirectas
    fundamento: Frase


class MitigacionDocumentada(Estricto):
    actividades: list[AccionMitigacion] = Field(min_length=1)
    justificacion: Frase
    previas: list[Texto] = Field(default_factory=list)
    faltante: Frase | None = None


class MitigacionCubierta(Estricto):
    previas: list[Texto] = Field(min_length=1)
    justificacion: Frase


_MITIGACION = TypeAdapter(MitigacionDocumentada | MitigacionCubierta)


class ActividadConsolidada(Actividad):
    horas: FiniteFloat = Field(ge=0)
    contabilizada: bool
    referencia: str | None = None


class Riesgo(Estricto):
    id: str
    nombre: str
    esIA: Literal[True] = True
    origen: Literal["IA"] = "IA"
    comentarios: str
    descripcion: str
    causa: str
    estado: EstadoVisible
    probabilidad: str | None
    impacto: str | None
    criticidad: str | None
    componentes: list[str]
    actividades: list[ActividadConsolidada]
    horas: dict[str, FiniteFloat]
    horasTotales: FiniteFloat | None
    justificacion: str
    evidencia: Evidencia
    informacionFaltante: str | None
    confianza: Literal["baja", "media", "alta"]
    requiereRevision: bool
    previas: list[str]


class Totales(Estricto):
    identificados: int
    conEsfuerzo: int
    sinEsfuerzo: int
    pendientes: int
    disciplinas: dict[str, FiniteFloat]
    esfuerzoRiesgos: FiniteFloat
    esfuerzoPrevio: FiniteFloat | None
    esfuerzoAcumulado: FiniteFloat | None


class RespuestaRiesgos(Estricto):
    riesgos: list[Riesgo]
    evaluacionCatalogo: dict[str, Literal["no_aplica", "pendiente_evaluacion", "con_esfuerzo", "sin_esfuerzo", "pendiente_estimacion"]]
    totales: Totales
    avisos: list[str] = Field(default_factory=list)


def _texto(valor):
    if isinstance(valor, str):
        return " ".join(valor.split())
    if isinstance(valor, list):
        return " | ".join(_texto(item) for item in valor if isinstance(item, str))
    return ""


def _normalizar(valor):
    sin_tildes = unicodedata.normalize("NFKD", valor.casefold())
    return " ".join(re.findall(r"[^\W_]+", "".join(c for c in sin_tildes if not unicodedata.combining(c))))


def _riesgo_documentado(texto):
    descripcion, *partes = _CAMPOS_DOCUMENTADOS.split(texto)
    return descripcion, dict(zip(map(_normalizar, partes[::2]), partes[1::2]))


def _contexto(entrada: EntradaRiesgos):
    fuentes = {}
    documentados = {}

    def agregar(id_fuente, contenido, limite):
        texto = _texto(contenido)
        if texto:
            fuentes[id_fuente] = texto[:limite]

    for campo in ("riesgos", "restricciones", "integraciones", "exclusiones", "alcance", "requisitosNoFuncionales",
                  "observaciones", "supuestos", "dependencias", "infraestructura", "ambientes", "historial",
                  "entregables", "nombre", "descripcion", "objetivo", "herramientas", "lenguaje", "frameworks", "basesDatos"):
        valor = entrada.analisis.get(campo)
        if isinstance(valor, list):
            for indice, item in enumerate(valor, 1):
                fuente = f"A-{campo}-{indice}"
                agregar(fuente, item, 240)
                if campo == "riesgos" and isinstance(item, str):
                    _, metadatos = _riesgo_documentado(item)
                    if metadatos or entrada.estimarSinPlan:
                        documentados[fuente] = _texto(item)
        else:
            agregar(f"A-{campo}", valor, 320)
    for indice, necesidad in enumerate(entrada.analisis.get("necesidades") or [], 1):
        if isinstance(necesidad, dict):
            agregar(f"CU-{indice}", _texto([necesidad.get("nombre"), necesidad.get("detalle"),
                                            _texto(necesidad.get("criteriosAceptacion"))]), 260)
    for indice, documento in enumerate(entrada.documentos.values(), 1):
        agregar(f"DOC-{indice}", documento, 420)
    for indice, fila in enumerate(entrada.requerimientos, 1):
        codigo = _texto(fila.get("codigo")) or f"REQ-{indice:03}"
        agregar(codigo, _texto([fila.get(campo) for campo in ("nombre", "descripcion", "programa", "plataforma",
                                                             "complejidadCodigo", "complejidadRequerimiento", "comentario")]
                                + [_texto(fila.get("criteriosAceptacion"))]), 235)
    # Intercala familias para que un documento extenso no desplace todos los requerimientos.
    directas, analisis, documentos, requerimientos = [], [], [], []
    for clave in fuentes:
        if clave.startswith(("A-riesgos", "A-restricciones", "A-integraciones", "A-observaciones")):
            directas.append(clave)
        elif clave.startswith("A-"):
            analisis.append(clave)
        elif clave.startswith("DOC-"):
            documentos.append(clave)
        else:
            requerimientos.append(clave)
    seleccion = {}
    for fila in zip_longest(directas, documentos, requerimientos, analisis):
        for clave in fila:
            if clave:
                seleccion[clave] = fuentes[clave]
                if len(json.dumps(seleccion, ensure_ascii=False).encode("utf-8")) > 3750:
                    del seleccion[clave]
    previas = {}
    grupos = {}
    for trabajo in entrada.trabajoPrevio:
        grupos.setdefault(trabajo.id.split(":", 1)[0], []).append(trabajo)
    for fila in zip_longest(*grupos.values()):
        for trabajo in fila:
            if trabajo:
                previas[trabajo.id] = _texto(f"{trabajo.nombre}. {trabajo.detalle}")[:140]
                if len(json.dumps(previas, ensure_ascii=False).encode("utf-8")) > 1800:
                    del previas[trabajo.id]
    return {"fuentes": seleccion, "trabajoPrevio": previas, "documentados": documentados}


def _validar_evidencia(evidencia, fuentes):
    fuente = fuentes.get(evidencia.fuente, "")
    if not fuente or _texto(evidencia.cita).casefold() not in fuente.casefold():
        raise ValueError("La cita de un riesgo no se encuentra en la fuente indicada.")


def _recuperar_evidencia(valor, fuentes):
    if not isinstance(valor, dict):
        return None
    cita = _texto(valor.get("cita")).strip('"“”«»').strip()[:260]
    if not cita:
        return None
    id_propuesto = _texto(valor.get("fuente")).casefold()
    coincidencias = [(id_fuente, texto) for id_fuente, texto in fuentes.items() if cita.casefold() in texto.casefold()]
    id_confirmado = next((id_fuente for id_fuente, _ in coincidencias if id_fuente.casefold() == id_propuesto), None)
    if id_confirmado is None and len(coincidencias) == 1:
        id_confirmado = coincidencias[0][0]
    if id_confirmado is None:
        return None
    # Copia el fragmento real para conservar su capitalización y puntuación.
    fuente = fuentes[id_confirmado]
    posicion = fuente.casefold().index(cita.casefold())
    return Evidencia(fuente=id_confirmado, cita=fuente[posicion:posicion + len(cita)])


def _lista(valor):
    return valor if isinstance(valor, list) else []


def _identificadores(valores, ids):
    por_nombre = {id_real.casefold(): id_real for id_real in ids}
    return list(dict.fromkeys(por_nombre[item] for valor in valores if (item := _texto(valor).casefold()) in por_nombre))


def _interpretar(contenido, entrada, contexto):
    datos = json.loads(contenido)
    if not isinstance(datos, dict) or not isinstance(datos.get("riesgos"), list):
        raise ValueError("La respuesta de F6 no contiene una lista de riesgos.")
    fuentes = contexto["fuentes"]
    previas = {fila.id for fila in entrada.trabajoPrevio}
    codigos = {_texto(fila.get("codigo")) or f"REQ-{indice:03}" for indice, fila in enumerate(entrada.requerimientos, 1)}
    claves = {_normalizar(valor): clave for clave, nombre in CATALOGO.items() for valor in (clave, nombre)}
    riesgos = {}
    omitidos = 0
    for bruto in datos["riesgos"]:
        if not isinstance(bruto, dict):
            omitidos += 1
            continue
        evidencia = _recuperar_evidencia(bruto.get("evidencia"), fuentes)
        nombre = _texto(bruto.get("nombre"))
        clave_original = _normalizar(_texto(bruto.get("clave")))
        clave = claves.get(clave_original) or claves.get(_normalizar(nombre))
        if evidencia is None or not (clave or (clave_original == "adicional" and _normalizar(nombre))):
            omitidos += 1
            continue
        actividades = []
        faltante = _texto(bruto.get("faltante"))
        causa = _texto(bruto.get("causa"))
        efecto = _texto(bruto.get("efecto"))
        justificacion = _texto(bruto.get("justificacion"))
        if not (causa and efecto and justificacion):
            faltante = faltante or "Completar la causa, el impacto y la justificación del riesgo."
        if bruto.get("actividades") is not None and not isinstance(bruto["actividades"], list):
            faltante = faltante or "Confirmar el desglose de actividades y horas."
        referencias = _identificadores(_lista(bruto.get("previas")), previas)
        campos_actividad = Actividad.model_fields
        for fila in _lista(bruto.get("actividades")):
            try:
                if not isinstance(fila, dict):
                    raise ValueError("Actividad incompleta.")
                datos_actividad = {campo: valor for campo, valor in fila.items() if campo in campos_actividad}
                disciplina = _normalizar(_texto(datos_actividad.get("disciplina") or fila.get("equipo")))
                datos_actividad["disciplina"] = "ito" if disciplina in ("infraestructura", "soporte ito") else disciplina
                cantidad = _texto(datos_actividad.get("cantidad"))
                if cantidad.isascii() and cantidad.isdigit() and len(cantidad) <= 10:
                    datos_actividad["cantidad"] = int(cantidad)
                horas = _texto(datos_actividad.get("horasPorUnidad"))
                if re.fullmatch(r"[0-9]+(?:[.,][0-9])?", horas):
                    datos_actividad["horasPorUnidad"] = float(horas.replace(",", "."))
                cubierta = datos_actividad.get("cubiertaPor")
                if cubierta:
                    coincidencias = _identificadores([cubierta], previas)
                    if not coincidencias:
                        raise ValueError("Trabajo previo sin confirmar.")
                    datos_actividad["cubiertaPor"] = coincidencias[0]
                actividad = Actividad.model_validate(datos_actividad)
                if not _normalizar(actividad.clave) or not _normalizar(actividad.nombre):
                    raise ValueError("Actividad sin identificar.")
                actividades.append(actividad)
            except ValueError:
                faltante = faltante or "Confirmar la actividad, sus horas y el trabajo previo que la cubre."
        if _lista(bruto.get("previas")) and not referencias:
            faltante = faltante or "Verificar qué trabajo anterior cubre la contingencia."
        if _normalizar(_texto(bruto.get("estado"))) == "pendiente estimacion":
            faltante = faltante or "Confirmar el alcance y las horas adicionales."
        if not actividades and not referencias and not faltante:
            faltante = "Confirmar las horas o identificar el trabajo previo que cubre el riesgo."
        try:
            riesgo = RiesgoEvaluado(
                clave=clave or "adicional", nombre=nombre[:300] or None,
                causa=(causa or evidencia.cita)[:260], efecto=(efecto or "Impacto por confirmar.")[:260],
                evidencia=evidencia, justificacion=(justificacion or "El estimador debe completar la evaluación.")[:260],
                componentes=_identificadores(_lista(bruto.get("componentes")), codigos), previas=referencias,
                actividades=actividades, faltante=faltante[:260] or None,
                probabilidad=_nivel_valido(bruto.get("probabilidad")), impacto=_nivel_valido(bruto.get("impacto")),
            )
        except ValidationError:
            omitidos += 1
            continue
        id_fila = clave or ("adicional", _normalizar(nombre))
        previa = riesgos.get(id_fila)
        if previa:
            riesgo = previa.model_copy(update={
                "actividades": [*previa.actividades, *riesgo.actividades],
                "componentes": list(dict.fromkeys([*previa.componentes, *riesgo.componentes])),
                "previas": list(dict.fromkeys([*previa.previas, *riesgo.previas])),
                "faltante": previa.faltante or riesgo.faltante,
            })
        riesgos[id_fila] = riesgo

    if omitidos and not riesgos:
        raise ValueError("No se pudo verificar la evidencia de los riesgos propuestos.")
    no_aplica = {}
    for fila in _lista(datos.get("noAplica")):
        if not isinstance(fila, dict):
            continue
        clave = claves.get(_normalizar(_texto(fila.get("clave"))))
        evidencia = _recuperar_evidencia(fila.get("evidencia"), fuentes)
        if clave and clave not in riesgos and evidencia:
            no_aplica[clave] = Exclusion(clave=clave, evidencia=evidencia)
    avisos = ["Algunos hallazgos de Ollama quedaron por verificar. La propuesta de Riesgos es parcial."] if omitidos else []
    return EvaluacionRiesgos(riesgos=list(riesgos.values()), noAplica=list(no_aplica.values())), avisos


def _nivel_valido(valor):
    return valor if type(valor) is int and 1 <= valor <= 5 else None


def _puntuacion(probabilidad, impacto):
    if probabilidad is None or impacto is None:
        return None
    producto = probabilidad * impacto
    return next(nivel for limite, nivel in zip((3, 6, 12, 19, 25), NIVELES) if producto <= limite)


def _comentarios(riesgo, actividad, estado, justificacion, criticidad, revisar, fuente):
    partes = [f"{riesgo.causa} Impacto: {riesgo.efecto}", justificacion,
              f"Evidencia [{riesgo.evidencia.fuente}]: «{riesgo.evidencia.cita}»." ]
    _, campos = _riesgo_documentado(fuente)
    if campos.get("id"):
        partes.append(f"Riesgo documentado: {campos['id']}.")
    if campos.get("mitigacion"):
        partes.append(f"Mitigación documentada: {campos['mitigacion']}")
    if criticidad:
        partes.append(f"Criticidad: {criticidad}.")
    if riesgo.componentes:
        partes.append("Componentes: " + ", ".join(riesgo.componentes) + ".")
    for fila in actividad:
        if fila.contabilizada:
            partes.append(f"{fila.nombre} ({fila.disciplina}): {fila.cantidad} × {fila.horasPorUnidad:g} h = {fila.horas} h. {fila.fundamento}")
        else:
            partes.append(f"{fila.nombre}: esfuerzo ya asignado en {fila.referencia}.")
    if riesgo.previas:
        partes.append("Trabajo previo relacionado: " + ", ".join(riesgo.previas) + ".")
    if riesgo.faltante:
        titulo = "Pendiente de estimación" if estado == "pendiente_estimacion" else "Dato por confirmar"
        partes.append(f"{titulo}: {riesgo.faltante}")
    if revisar:
        partes.append("Requiere revisión del estimador.")
    return "\n".join(partes)


def consolidar(entrada: EntradaRiesgos, evaluacion: EvaluacionRiesgos, contexto: dict) -> RespuestaRiesgos:
    fuentes = contexto["fuentes"]
    previas = {fila.id: fila for fila in entrada.trabajoPrevio}
    nombres_previos = {_normalizar(fila.nombre): fila.id for fila in entrada.trabajoPrevio}
    cobertura = dict.fromkeys(CATALOGO, "pendiente_evaluacion")
    for exclusion in evaluacion.noAplica:
        _validar_evidencia(exclusion.evidencia, fuentes)
        if exclusion.clave not in CATALOGO or cobertura[exclusion.clave] == "no_aplica":
            raise ValueError("La evaluación contiene una exclusión desconocida o repetida.")
        cita = _normalizar(exclusion.evidencia.cita)
        if re.search(r"\b(?:no|sin|excluid\w*|intact\w*|fuera de alcance)\b", cita):
            cobertura[exclusion.clave] = "no_aplica"

    # Una actividad cubierta en cualquier riesgo queda cubierta para todos los que la comparten.
    cubiertas = dict(nombres_previos)
    for riesgo in evaluacion.riesgos:
        if riesgo.estado == "pendiente_estimacion":
            continue
        for actividad in riesgo.actividades:
            if actividad.cubiertaPor:
                if actividad.cubiertaPor not in previas:
                    raise ValueError("Una actividad refiere a trabajo previo desconocido.")
                cubiertas[_normalizar(actividad.clave)] = actividad.cubiertaPor
                cubiertas[_normalizar(actividad.nombre)] = actividad.cubiertaPor

    riesgos = []
    vistos = {}
    ids = set()
    nombres_conocidos = {_normalizar(nombre) for nombre in CATALOGO.values()}
    total_por_disciplina = dict.fromkeys(DISCIPLINAS, Decimal(0))
    codigos = {_texto(fila.get("codigo")) or f"REQ-{indice:03}" for indice, fila in enumerate(entrada.requerimientos, 1)}
    for riesgo in evaluacion.riesgos:
        _validar_evidencia(riesgo.evidencia, fuentes)
        if any(id_previo not in previas for id_previo in riesgo.previas):
            raise ValueError("Un riesgo refiere a trabajo previo desconocido.")
        if any(componente not in codigos for componente in riesgo.componentes):
            raise ValueError("Un riesgo refiere a un requerimiento desconocido.")
        if riesgo.clave in CATALOGO:
            id_riesgo, nombre = riesgo.clave, CATALOGO[riesgo.clave]
            if cobertura[id_riesgo] == "no_aplica":
                raise ValueError("El riesgo está excluido y marcado como relevante.")
        elif riesgo.clave == "adicional" and riesgo.nombre and _normalizar(riesgo.nombre) not in nombres_conocidos:
            nombre = riesgo.nombre
            id_riesgo = "f6-adicional-" + sha256(_normalizar(nombre).encode()).hexdigest()[:12]
        else:
            raise ValueError("La propuesta contiene una clave de riesgo desconocida.")
        if id_riesgo in ids:
            raise ValueError("La propuesta contiene riesgos duplicados.")
        ids.add(id_riesgo)

        horas = dict.fromkeys(DISCIPLINAS, Decimal(0))
        actividades = []
        solapamiento = False
        for actividad in riesgo.actividades:
            claves = (_normalizar(actividad.clave), _normalizar(actividad.nombre))
            if not all(claves):
                raise ValueError("La actividad necesita un identificador y nombre válidos.")
            referencia = next((cubiertas[clave] for clave in claves if clave in cubiertas), None)
            claves_disciplina = [(actividad.disciplina, clave) for clave in claves]
            compartida = next((vistos[clave] for clave in claves_disciplina if clave in vistos), None)
            if not referencia and compartida:
                referencia = compartida
                solapamiento = True
            if not referencia:
                for clave in claves_disciplina:
                    vistos[clave] = id_riesgo
            trabajo = Decimal(str(actividad.horasPorUnidad)) * actividad.cantidad
            if referencia is None:
                horas[actividad.disciplina] += trabajo
            actividades.append(ActividadConsolidada(**actividad.model_dump(), horas=trabajo,
                                                      contabilizada=referencia is None, referencia=referencia))
        for disciplina, valor in horas.items():
            total_por_disciplina[disciplina] += valor
        estado = riesgo.estado
        justificacion = riesgo.justificacion
        if estado == "con_esfuerzo" and not sum(horas.values()):
            estado = "pendiente_estimacion" if riesgo.faltante else "sin_esfuerzo"
            justificacion += " Las actividades de mitigación ya están contabilizadas."
        if id_riesgo in CATALOGO:
            cobertura[id_riesgo] = estado
        criticidad = _puntuacion(riesgo.probabilidad, riesgo.impacto)
        revisar = bool(riesgo.faltante or solapamiento or criticidad in (None, "Alto", "Muy alto"))
        riesgos.append(Riesgo(
            id=id_riesgo, nombre=nombre, causa=riesgo.causa, descripcion=riesgo.efecto, estado=estado,
            probabilidad=NIVELES[riesgo.probabilidad - 1] if riesgo.probabilidad else None,
            impacto=NIVELES[riesgo.impacto - 1] if riesgo.impacto else None, criticidad=criticidad,
            componentes=riesgo.componentes, actividades=actividades, horas=horas,
            horasTotales=None if estado == "pendiente_estimacion" else sum(horas.values()),
            justificacion=justificacion, evidencia=riesgo.evidencia, informacionFaltante=riesgo.faltante,
            confianza="baja" if revisar else "media", requiereRevision=revisar, previas=riesgo.previas,
            comentarios=_comentarios(riesgo, actividades, estado, justificacion, criticidad, revisar,
                                     fuentes[riesgo.evidencia.fuente]),
        ))

    total = sum(total_por_disciplina.values())
    previo = entrada.esfuerzoPrevio
    return RespuestaRiesgos(riesgos=riesgos, evaluacionCatalogo=cobertura, totales=Totales(
        identificados=len(riesgos), conEsfuerzo=sum(r.estado == "con_esfuerzo" for r in riesgos),
        sinEsfuerzo=sum(r.estado == "sin_esfuerzo" for r in riesgos),
        pendientes=sum(r.estado == "pendiente_estimacion" for r in riesgos), disciplinas=total_por_disciplina,
        esfuerzoRiesgos=total, esfuerzoPrevio=previo,
        esfuerzoAcumulado=None if previo is None else Decimal(str(previo)) + total,
    ))


def _pedir(prompt, datos, formato, tokens):
    parametros = {
        "model": obtener_modelo_estimacion(), "think": False, "keep_alive": MODELO_KEEP_ALIVE,
        "format": formato, "options": {**opciones_inferencia(), "num_ctx": 4096, "num_predict": tokens},
        "messages": [{"role": "system", "content": prompt},
                     {"role": "user", "content": json.dumps(datos, ensure_ascii=False, separators=(",", ":"))}],
    }
    return solicitar_json(obtener_cliente_ollama(), parametros, obtener_timeout_segundos(),
                          al_fragmento=lambda _fragmento: None)


def _seleccionar(contexto, catalogo, adicionales=True):
    fuentes = contexto["fuentes"]
    referencia = {"type": "string", "enum": list(fuentes)}
    decision = {"anyOf": [referencia, {"type": "null"}]}
    propiedades = {clave: decision for clave, _, _ in catalogo}
    if adicionales:
        propiedades["adicionales"] = {"type": "array", "items": {
            "type": "object", "properties": {"nombre": {"type": "string"}, "fuente": referencia},
            "required": ["nombre", "fuente"], "additionalProperties": False}}
    formato = {"type": "object", "properties": propiedades, "required": list(propiedades),
               "additionalProperties": False}
    datos = {"catalogo": catalogo, "fuentes": fuentes}
    if adicionales and len(catalogo) != len(CATALOGO):
        datos["nombresDelCatalogoCompleto"] = list(CATALOGO.values())
    seleccion = json.loads(_pedir(PROMPT_SELECCION, datos, formato, 768))
    if not isinstance(seleccion, dict) or set(seleccion) != set(propiedades):
        raise ValueError("Falta la evaluación de una clave del catálogo F6.")
    candidatos = []
    for clave, nombre, _ in catalogo:
        fuente = seleccion[clave]
        if fuente is not None:
            if not isinstance(fuente, str) or fuente not in fuentes:
                raise ValueError("Referencia F6 desconocida.")
            candidatos.append((clave, nombre, fuente))
    if not isinstance(seleccion.get("adicionales", []), list):
        raise ValueError("Formato inválido de riesgos adicionales.")
    nombres = {_normalizar(nombre) for nombre in CATALOGO.values()}
    for fila in seleccion.get("adicionales", []):
        if not isinstance(fila, dict):
            raise ValueError("Riesgo adicional inválido.")
        nombre = _texto(fila.get("nombre"))
        fuente = _texto(fila.get("fuente"))
        if not _normalizar(nombre) or len(nombre) > 300 or fuente not in fuentes:
            raise ValueError("Riesgo adicional sin nombre o fuente verificable.")
        if _normalizar(nombre) not in nombres:
            candidatos.append(("adicional", nombre, fuente))
            nombres.add(_normalizar(nombre))
    return candidatos


def _seleccionar_por_lotes(contexto, catalogo, adicionales=True):
    try:
        return _seleccionar(contexto, catalogo, adicionales)
    except (ValueError, TimeoutException) as error:
        log.warning("F6: selección de %d criterios interrumpida (%s)", len(catalogo), type(error).__name__)
        if len(catalogo) <= 1:
            raise
    mitad = len(catalogo) // 2
    return (_seleccionar_por_lotes(contexto, catalogo[:mitad], False)
            + _seleccionar_por_lotes(contexto, catalogo[mitad:], adicionales))


def _incorporar_riesgos_documentados(candidatos, documentados):
    representados = {}
    resultado = []
    for clave, nombre, fuente in candidatos:
        if fuente not in documentados:
            resultado.append((clave, nombre, fuente))
        elif fuente not in representados:
            representados[fuente] = clave
    for fuente, texto in documentados.items():
        descripcion, campos = _riesgo_documentado(texto)
        nombre = " — ".join(filter(None, (campos.get("id"), descripcion)))[:300]
        resultado.append((representados.get(fuente, "adicional"), nombre, fuente))
    return resultado


def _nivel_documentado(texto):
    nivel = _normalizar(texto)
    niveles = tuple(map(_normalizar, NIVELES))
    if nivel in niveles:
        return niveles.index(nivel) + 1
    return int(nivel) if nivel in ("1", "2", "3", "4", "5") else None


def _base_documentada(contexto, candidato):
    clave, nombre, fuente = candidato
    descripcion, campos = _riesgo_documentado(contexto["documentados"][fuente])
    base = {
        "clave": clave, "nombre": nombre, "causa": descripcion[:260],
        "efecto": (campos.get("impacto") or descripcion)[:260],
        "evidencia": {"fuente": fuente, "cita": descripcion[:260]},
        "impacto": _nivel_documentado(campos.get("impacto", "")),
        "probabilidad": _nivel_documentado(campos.get("probabilidad", "")),
    }
    return base, campos


def _pedir_lote_mitigacion(contexto, lote, *, reintento=False):
    esquema = _MITIGACION.json_schema()
    definiciones = esquema.pop("$defs")
    claves = [candidato[2] for candidato in lote]
    formato = {"type": "object", "properties": dict.fromkeys(claves, esquema), "required": claves,
               "additionalProperties": False, "$defs": definiciones}
    riesgos = {}
    for candidato in lote:
        base, campos = _base_documentada(contexto, candidato)
        riesgos[candidato[2]] = {"riesgo": base["causa"], "mitigacion": None, **campos}
    instruccion = PROMPT_MITIGACION_DOCUMENTADA
    if reintento:
        instruccion += " Usa el mínimo de palabras. Cita cobertura previa únicamente si es completa."
    contenido = _pedir(instruccion, {"riesgos": riesgos, "trabajoPrevio": contexto["trabajoPrevio"]},
                       formato, 220 + 290 * len(lote))
    resultado = json.loads(contenido)
    if not isinstance(resultado, dict):
        raise ValueError("La mitigación debe contener las fichas por fuente.")
    return resultado


def _estimar_lote_documentado(entrada, contexto, lote, *, reintento=False):
    try:
        respuesta = _pedir_lote_mitigacion(contexto, lote, reintento=reintento)
    except (ValueError, TimeoutException):
        respuesta = {}
    estimadas, fallidas = {}, []
    for candidato in lote:
        _, _, fuente = candidato
        base, _ = _base_documentada(contexto, candidato)
        try:
            salida = _MITIGACION.validate_python(respuesta.get(fuente))
            if isinstance(salida, MitigacionCubierta) and (
                not set(salida.previas).issubset(contexto["trabajoPrevio"])
                or "parcial" in _normalizar(salida.justificacion)
            ):
                raise ValueError("La cobertura completa no está justificada.")
            propuesta = salida.model_dump()
            if isinstance(salida, MitigacionDocumentada):
                propuesta["actividades"] = [
                    Actividad(clave=fila.nombre, nombre=fila.nombre, disciplina=fila.disciplina, cantidad=1,
                              unidad="actividad", horasPorUnidad=fila.horas, fundamento=fila.fundamento).model_dump()
                    for fila in salida.actividades
                ]
            evaluacion, _ = _interpretar(json.dumps({"riesgos": [{**base, **propuesta}]}), entrada, contexto)
            estimadas[fuente] = evaluacion.riesgos[0]
        except ValueError as error:
            log.warning("F6: mitigación de %s (%s)", fuente, type(error).__name__)
            fallidas.append(candidato)
    return estimadas, fallidas


def _evaluar_mitigaciones(entrada, contexto, candidatos):
    estimadas = {}
    for inicio in range(0, len(candidatos), 3):
        lote = candidatos[inicio:inicio + 3]
        resueltas, fallidas = _estimar_lote_documentado(entrada, contexto, lote)
        estimadas.update(resueltas)
        for candidato in fallidas:
            resueltas, _ = _estimar_lote_documentado(entrada, contexto, [candidato], reintento=True)
            estimadas.update(resueltas)
    return estimadas


def _evaluar_factor(entrada, contexto, clave, nombre, fuente):
    formato = EvaluacionRiesgos.model_json_schema()
    esquema = formato["$defs"]["RiesgoEvaluado"]
    esquema["properties"]["clave"]["enum"] = [clave]
    esquema["required"].append("actividades")
    formato["$defs"]["Exclusion"]["properties"]["clave"]["enum"] = [clave]
    formato["properties"]["riesgos"]["maxItems"] = 1
    formato["properties"]["noAplica"]["maxItems"] = int(clave != "adicional")
    datos = {"factor": nombre, "clave": clave, "fuenteSeleccionada": fuente,
             "fuentes": contexto["fuentes"], "trabajoPrevio": contexto["trabajoPrevio"]}
    for intento in range(2):
        prompt = PROMPT_RIESGOS
        if intento:
            prompt += " Rehaz solo esta ficha con frases breves y una cita literal corta."
        try:
            contenido = _pedir(prompt, datos, formato, 1280)
            evaluacion, avisos = _interpretar(contenido, entrada, contexto)
            filas = [*evaluacion.riesgos, *evaluacion.noAplica]
            if avisos or len(filas) != 1 or filas[0].clave != clave:
                raise ValueError("La ficha debe justificar el factor solicitado.")
            if clave == "adicional" and (not evaluacion.riesgos or
                    _normalizar(filas[0].nombre or "") != _normalizar(nombre)):
                raise ValueError("El riesgo adicional difiere del solicitado.")
            if evaluacion.noAplica and consolidar(entrada, evaluacion, contexto).evaluacionCatalogo[clave] != "no_aplica":
                raise ValueError("La exclusión carece de evidencia explícita.")
            return evaluacion, None
        except (ValueError, TimeoutException) as error:
            log.warning("F6: detalle de %s, intento %d (%s)", clave, intento + 1, type(error).__name__)
            if intento == 0:
                datos = {**datos, "fuentes": {fuente: contexto["fuentes"][fuente]}}
                continue
    # La selección ya identificó una fuente real. Conserva el hallazgo para revisión
    # sin convertir una evaluación fallida en horas confirmadas o en una exclusión.
    cita = contexto["fuentes"][fuente][:260]
    pendiente = RiesgoEvaluado(clave=clave, nombre=nombre, causa=cita, efecto="Impacto por verificar.",
                              evidencia=Evidencia(fuente=fuente, cita=cita),
                              justificacion="Ollama identificó esta fuente al evaluar el catálogo.",
                              faltante="Revisar la propuesta y estimar las actividades de contingencia.")
    return EvaluacionRiesgos(riesgos=[pendiente]), f"{nombre}: el detalle requiere revisión."


def generar_riesgos(entrada: EntradaRiesgos) -> RespuestaRiesgos:
    contexto = _contexto(entrada)
    evaluacion = EvaluacionRiesgos(riesgos=[])
    avisos = []
    if contexto["fuentes"]:
        candidatos = _seleccionar_por_lotes(contexto, CATALOGO_RIESGOS)
        candidatos = _incorporar_riesgos_documentados(candidatos, contexto["documentados"])
        contexto["fuentes"].update(contexto["documentados"])
        declarados = [candidato for candidato in candidatos if candidato[2] in contexto["documentados"]
                      and (entrada.estimarSinPlan or
                           _riesgo_documentado(contexto["documentados"][candidato[2]])[1].get("mitigacion"))]
        estimadas = _evaluar_mitigaciones(entrada, contexto, declarados)
        fuentes_declaradas = {candidato[2] for candidato in declarados}
        for indice, candidato in enumerate(candidatos, 1):
            fuente = candidato[2]
            if fuente in estimadas:
                evaluacion.riesgos.append(estimadas[fuente])
                continue
            if fuente in fuentes_declaradas:
                base, campos = _base_documentada(contexto, candidato)
                evaluacion.riesgos.append(RiesgoEvaluado.model_validate({
                    **base, "justificacion": ("La mitigación figura en el documento." if campos.get("mitigacion")
                                              else "El riesgo consta en el análisis del proyecto."),
                    "faltante": "No se pudo validar una estimación de las actividades de contingencia.",
                }))
                avisos.append(f"{base['nombre']}: el detalle requiere revisión.")
                continue
            log.info("F6: evaluando %d/%d (%s)", indice, len(candidatos), candidato[0])
            parcial, aviso = _evaluar_factor(entrada, contexto, *candidato)
            evaluacion.riesgos.extend(parcial.riesgos)
            evaluacion.noAplica.extend(parcial.noAplica)
            if aviso:
                avisos.append(aviso)
    resultado = consolidar(entrada, evaluacion, contexto)
    avisos.extend(f"{fila.nombre}: el detalle requiere revisión."
                  for fila in resultado.riesgos if fila.estado == "con_esfuerzo" and fila.informacionFaltante)
    resultado.avisos = avisos
    return resultado
