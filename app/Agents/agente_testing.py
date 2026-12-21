"""Evalúa la evidencia de Testing y calcula el esfuerzo con la matriz F4."""
import json
import logging
from collections import Counter
from time import perf_counter
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, StringConstraints, model_validator

from app.Config.configuracion import obtener_modelo_estimacion, obtener_timeout_segundos, opciones_inferencia
from app.Prompts.prompt_testing import PROMPT_TESTING
from app.Schemas.esquema_factores import ComunesResponseDTO, EspecificoResponseDTO, FactoresResponseDTO
from app.Services.cliente_ollama import MODELO_KEEP_ALIVE, obtener_cliente_ollama, solicitar_json


log = logging.getLogger("uvicorn.error")
CONTEXTO_TESTING = 4096
LIMITE_EVIDENCIA_BYTES = 5200
PESOS = dict(funcional=15, integraciones=15, criticidad=20, impacto=15,
             requisitos=10, ambiente=10, automatizacion=5, historial=10)
# Los ciclos de UAT tienen tasas fijas sobre la misma base de Desarrollo.
PORCENTAJE_UAT1 = 33
PORCENTAJE_UAT2 = 25
# La matriz sigue estimando las horas directas de regresión.
BANDAS = (
    ("muy bajo", 1, 1.5, (0, 8)),
    ("bajo", 1.5, 2.5, (8, 16)),
    ("medio", 2.5, 3.5, (16, 32)),
    ("alto", 3.5, 4.5, (32, 56)),
    ("muy alto", 4.5, 5, (56, 100)),
)
Evidencia = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=140)]
Comentario = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=220)]
Horas = Annotated[FiniteFloat, Field(ge=0)]
Puntaje = Annotated[int, Field(ge=1, le=5, strict=True)]


class Estricto(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SuiteRegresion(Estricto):
    casosAfectados: int = Field(ge=0, strict=True)
    minutosPorCaso: Horas
    corridas: int = Field(gt=0, strict=True)
    porcentajeAutomatizado: FiniteFloat = Field(ge=0, le=100)

    def horas(self):
        return self.casosAfectados * self.minutosPorCaso * self.corridas * (1 - self.porcentajeAutomatizado / 100) / 60


class EntradaTesting(Estricto):
    baseDesarrollo: Horas
    analisis: dict
    requerimientos: list[dict] = Field(min_length=1)
    factores: list[dict] | FactoresResponseDTO | ComunesResponseDTO | EspecificoResponseDTO = Field(default_factory=list)
    gestion: list[dict] = Field(default_factory=list)
    estaticos: list[dict] = Field(default_factory=list)
    suiteRegresion: SuiteRegresion | None = None

    @model_validator(mode="after")
    def validar_requerimientos(self):
        if any(not isinstance(fila.get("nombre"), str) or not fila["nombre"].strip() for fila in self.requerimientos):
            raise ValueError("Cada requerimiento necesita un nombre para documentar la evidencia F4.")
        return self


class Criterio(Estricto):
    puntaje: Puntaje | None
    evidencia: Evidencia


class Criterios(Estricto):
    funcional: Criterio
    integraciones: Criterio
    criticidad: Criterio
    impacto: Criterio
    requisitos: Criterio
    ambiente: Criterio
    automatizacion: Criterio
    historial: Criterio


class Decision(Estricto):
    estado: Literal["incluida", "por_confirmar", "excluida"]
    justificacion: Comentario
    citaExclusion: Evidencia | None

    @model_validator(mode="after")
    def validar_exclusion(self):
        if (self.estado == "excluida") != bool(self.citaExclusion):
            raise ValueError("Una exclusión necesita una cita literal del alcance.")
        return self

    @property
    def aplica(self):
        return self.estado != "excluida"

    @property
    def comentario(self):
        texto = self.justificacion
        if texto.endswith((".", "!", "?")):
            return texto
        completo, separador, _ = texto.rpartition(". ")
        if len(texto) >= 210 and separador:
            return completo + "."
        return texto


class Evaluacion(Estricto):
    criterios: Criterios
    uat1: Comentario
    uat2: Comentario
    regresion: Decision
    solapamiento: Evidencia | None

    def validar_citas(self, contexto: str):
        cita = self.regresion.citaExclusion
        if cita and json.dumps(cita, ensure_ascii=False)[1:-1].casefold() not in contexto.casefold():
            raise ValueError("La cita utilizada para excluir regresión no aparece en el contexto del proyecto.")


class Actividad(Estricto):
    id: str
    nombre: str
    metodo: Literal["desarrollo", "uat1", "fijo"]
    parametro: Horas
    referenciaUat1: bool = False
    origen: Literal["IA"] = "IA"
    equipo: Literal["Calidad"] = "Calidad"
    comentario: str
    aplica: bool
    horas: Horas


class RespuestaTesting(Estricto):
    actividades: list[Actividad]
    baseDesarrollo: Horas
    totalHoras: Horas
    puntaje: FiniteFloat
    nivel: str
    criterios: Criterios
    rangoHoras: tuple[Horas, Horas]
    avisos: list[str]


def _contexto(entrada: EntradaTesting) -> str:
    def compacto(valor, limite=120):
        if isinstance(valor, str):
            return " ".join(valor.split())[:limite]
        if isinstance(valor, list):
            return [compacto(item, limite) for item in valor[:3]]
        if isinstance(valor, dict):
            return {clave: compacto(item, limite) for clave, item in valor.items()}
        return valor

    def seleccionar(fila, campos):
        return {campo: fila[campo] for campo in campos if fila.get(campo)}

    campos = ("nombre", "descripcion", "alcance", "objetivo", "restricciones", "exclusiones", "observaciones",
              "lenguaje", "integraciones", "riesgos", "requisitosNoFuncionales", "necesidades")
    analisis = seleccionar(entrada.analisis, campos)
    necesidades = analisis.pop("necesidades", None)
    if isinstance(necesidades, list):
        analisis["necesidades"] = [seleccionar(fila, ("nombre", "detalle", "criteriosAceptacion"))
                                  for fila in necesidades[:3] if isinstance(fila, dict)]
    filas = sorted(entrada.requerimientos, key=lambda fila: "complejo" not in (
        fila.get("complejidadCodigo"), fila.get("complejidadRequerimiento")))
    campos_req = ("codigo", "nombre", "descripcion", "complejidadCodigo", "complejidadRequerimiento",
                  "usabilidad", "programa", "plataforma", "criteriosAceptacion")
    def resumen_filas(filas, campos, maximo):
        return [compacto(seleccionar(fila, campos), 100) for fila in filas[:maximo]]

    factores = entrada.factores
    if not isinstance(factores, list):
        factores = [
            {
                "grupo": grupo,
                "nombre": factor.nombre,
                "porcentajeBase": factor.porcentaje,
                "horasCalidad": entrada.baseDesarrollo * (factor.porcentaje / 100) * (factor.reparto.calidad / 100),
                "comentario": factor.justificacion,
            }
            for grupo in ("comunes", "especificos")
            for factor in getattr(factores, grupo, ())
        ]

    contexto = {"baseDesarrollo": entrada.baseDesarrollo, "analisis": compacto(analisis),
                "cantidadRequerimientos": len(filas), "requerimientos": [],
                "complejidades": {campo: Counter(str(fila.get(campo)) for fila in filas)
                                  for campo in ("complejidadCodigo", "complejidadRequerimiento")},
                "F1_F2": resumen_filas(factores, ("grupo", "nombre", "porcentajeBase", "horasCalidad", "comentario"), 10),
                "F3": resumen_filas(entrada.gestion, ("perfil", "etapa", "dias", "porcentaje"), 4),
                "F5": resumen_filas(entrada.estaticos, ("nombre", "horasCalidad", "comentario"), 6),
                "suiteRegresion": entrada.suiteRegresion.model_dump() if entrada.suiteRegresion else None}
    def codificar():
        return json.dumps(contexto, ensure_ascii=False, separators=(",", ":"))

    for fila in filas:
        contexto["requerimientos"].append(compacto(seleccionar(fila, campos_req)))
        if len(codificar().encode("utf-8")) > LIMITE_EVIDENCIA_BYTES and len(contexto["requerimientos"]) > 1:
            contexto["requerimientos"].pop()
            break
    return codificar()


def _puntaje(criterios: Criterios, variacion=0):
    # El valor central de la escala representa incertidumbre, no evidencia del proyecto.
    return round(sum(peso * min(5, max(1, (getattr(criterios, clave).puntaje or 3) + variacion))
                     for clave, peso in PESOS.items()) / 100, 2)


def _interpolar(puntaje):
    banda = next((banda for banda in BANDAS if puntaje < banda[2] or puntaje == banda[2] == 4.5), BANDAS[-1])
    nivel, inicio, fin, (minimo, maximo) = banda
    proporcion = (puntaje - inicio) / (fin - inicio)
    return nivel, round(minimo + proporcion * (maximo - minimo), 4)


def _comentario_uat(porcentaje, texto):
    completo, separador, _ = texto.rpartition(". ")
    if len(texto) >= 210 and not texto.endswith((".", "!", "?")) and separador:
        texto = completo + "."
    return f"Porcentaje fijo: {porcentaje} % de Desarrollo. {texto}"


def calcular(entrada: EntradaTesting, evaluacion: Evaluacion) -> RespuestaTesting:
    criterios = evaluacion.criterios
    puntaje = _puntaje(criterios)
    base = entrada.baseDesarrollo
    suite = entrada.suiteRegresion

    nivel, _ = _interpolar(puntaje)
    decision = evaluacion.regresion

    def horas_regresion(s):
        if not decision.aplica:
            return 0
        return suite.horas() if suite else _interpolar(s)[1]

    regresion = horas_regresion(puntaje)
    horas_uat1 = base * (PORCENTAJE_UAT1 / 100)
    horas_uat2 = base * (PORCENTAJE_UAT2 / 100)
    subtotal_uat = horas_uat1 + horas_uat2
    rango = tuple(subtotal_uat + horas_regresion(_puntaje(criterios, delta)) for delta in (-1, 1))
    avisos = []
    faltantes = [clave for clave in PESOS if getattr(criterios, clave).puntaje is None]
    if faltantes:
        avisos.append(f"Confirmar datos faltantes ({', '.join(faltantes)}). La matriz usa el punto medio mientras se validan.")
    if any(abs(puntaje - limite) <= 0.200001 for limite in (1.5, 2.5, 3.5, 4.5)):
        avisos.append("El puntaje está cerca de un límite entre bandas. Validar con Calidad.")
    if criterios.criticidad.puntaje == 5 or criterios.historial.puntaje == 5:
        avisos.append("Validar con Calidad la criticidad del proyecto y la experiencia del equipo.")
    if evaluacion.solapamiento:
        avisos.append(f"Revisar doble conteo: {evaluacion.solapamiento}")
    if decision.aplica and not suite:
        avisos.append("La regresión usa las horas orientativas de la matriz. Confirmar casos, duración, corridas y automatización.")

    metodo_regresion = "Suite informada" if suite else f"Matriz F4, nivel {nivel} ({puntaje:g}/5)"
    comentario_regresion = (f"{metodo_regresion}: {regresion:g} h directas. " if decision.aplica
                            else f"No aplica. Evidencia: «{decision.citaExclusion}». ")
    if decision.estado == "por_confirmar":
        comentario_regresion += "Alcance por confirmar con Calidad. "
    comentario_regresion += decision.comentario
    if avisos:
        comentario_regresion += " " + " ".join(avisos)
    actividades = [
        Actividad(id="f4-uat-1", nombre="UAT / System Testing & Certification", metodo="desarrollo",
                  parametro=PORCENTAJE_UAT1, referenciaUat1=True, aplica=True, horas=horas_uat1,
                  comentario=_comentario_uat(PORCENTAJE_UAT1, evaluacion.uat1)),
        Actividad(id="f4-uat-2", nombre="UAT Ciclo 2", metodo="desarrollo", parametro=PORCENTAJE_UAT2,
                  aplica=True, horas=horas_uat2, comentario=_comentario_uat(PORCENTAJE_UAT2, evaluacion.uat2)),
        Actividad(id="f4-regresion", nombre="Pruebas de regresión", metodo="fijo", parametro=regresion,
                  aplica=decision.aplica, horas=regresion, comentario=comentario_regresion),
    ]
    return RespuestaTesting(actividades=actividades, baseDesarrollo=base, totalHoras=subtotal_uat + regresion, puntaje=puntaje,
                            nivel=nivel, criterios=criterios, rangoHoras=rango, avisos=avisos)


def generar_testing(entrada: EntradaTesting) -> RespuestaTesting:
    timeout = obtener_timeout_segundos()
    contexto = _contexto(entrada)
    inicio = perf_counter()
    contenido = solicitar_json(obtener_cliente_ollama(), {
        "model": obtener_modelo_estimacion(), "think": False, "keep_alive": MODELO_KEEP_ALIVE,
        "format": Evaluacion.model_json_schema(),
        "options": {**opciones_inferencia(), "num_ctx": CONTEXTO_TESTING, "num_predict": 1050},
        "messages": [{"role": "system", "content": PROMPT_TESTING},
                     {"role": "user", "content": contexto}],
    }, timeout, al_fragmento=lambda _fragmento: None)
    evaluacion = Evaluacion.model_validate_json(contenido)
    evaluacion.validar_citas(contexto)
    log.info("Testing F4: evaluación validada en %.1f s con contexto de %s tokens.",
             perf_counter() - inicio, CONTEXTO_TESTING)
    return calcular(entrada, evaluacion)
