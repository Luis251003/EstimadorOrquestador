import os
import json
import logging
from typing import List, Dict, Any, Optional
import httpx
from pydantic import ValidationError

from app.schemas import ResultadoAnalisisDocumento, ComponenteExtraido

logger = logging.getLogger(__name__)
consola = logging.getLogger('uvicorn.error')

PROMPT_ANALISTA = """
Eres un Agente Analista Funcional Senior de TI experto en consultoría y análisis de especificaciones de proyectos.
Tu tarea es leer el contenido extraído de un documento de software (que incluye texto y tablas en Markdown organizados por página) y estructurar con MÁXIMA PRECISIÓN:

1. **Casos de Uso (CU) o Componentes Funcionales**:
   - Nombre claro y conciso.
   - Tipo exacto: "Caso de Uso", "Microservicio", "Proceso Batch", "Integración", "Interfaz UI", "Base de Datos", "Reporte".
   - Lenguaje / Plataforma requerida (ejemplos: RPG en AS400, Java Spring Boot, React TypeScript, Python, Angular, COBOL, etc.). Si no está explícito en la página, infiérelo del contexto técnico.
   - Complejidad sugerida: "Baja", "Media", "Alta", "Muy Alta".
   - Factores de riesgo o dependencias (ej. "Conexión a base de datos legada AS400", "Volumen alto de transacciones", etc.).
   - Número de página exacta de donde se detectó el componente.
   - Un breve extracto o cita textual de la página como evidencia.

2. **Resumen General**:
   - Resumen del objetivo del proyecto.
   - Plataformas técnicas globales detectadas.
   - Riesgos globales del proyecto.

Devuelve ÚNICAMENTE un objeto JSON válido que cumpla estrictamente con la siguiente estructura (sin rodeos, sin markdown extra, solo el JSON):

{
  "archivo_nombre": "nombre_archivo",
  "total_paginas": 1,
  "resumen_proyecto": "Breve descripción general...",
  "plataformas_detectadas": ["RPG en AS400", "Java Spring Boot"],
  "factores_riesgo_generales": ["Integración con core bancario legado"],
  "componentes": [
    {
      "id": "CU-001",
      "nombre": "Consulta de Saldo en Línea",
      "tipo": "Caso de Uso",
      "descripcion": "Permite consultar el saldo actual contra el core AS400.",
      "plataforma_lenguaje": "RPG en AS400",
      "complejidad_sugerida": "Media",
      "factores_riesgo": ["Latencia en el bus MQ", "Disponibilidad del mainframe"],
      "pagina_origen": 1,
      "fuente_extracto": "Tabla 2.1: Requisitos de consulta de saldo",
      "sugerido_por_ia": true,
      "aprobado_humano": false
    }
  ]
}
"""

class AgenteAnalistaOllama:
    """
    Paso 4 y 5: Orquestador con Agente Analista (Ollama) y Molde Estricto (Pydantic).
    """

    def __init__(self, host: Optional[str] = None, modelo: Optional[str] = None):
        self.host = host or os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
        # Modelos sugeridos: qwen2.5:14b, qwen2.5:32b, o el que esté disponible
        self.modelo = modelo or os.getenv("OLLAMA_MODEL", "qwen2.5:14b")

    async def obtener_modelo_activo(self, client: httpx.AsyncClient) -> str:
        """Verifica los modelos disponibles en Ollama y selecciona el mejor disponible"""
        try:
            res = await client.get(f"{self.host}/api/tags", timeout=5.0)
            if res.status_code == 200:
                modelos = [m.get("name", "") for m in res.json().get("models", [])]
                # Si el modelo deseado está, usarlo
                for m in modelos:
                    if self.modelo.split(":")[0] in m:
                        return m
                # Si hay alguno disponible, usar el primero
                if modelos:
                    return modelos[0]
        except Exception:
            pass
        return self.modelo

    async def analizar_documento(self, archivo_nombre: str, paginas_md: List[Dict[str, Any]]) -> ResultadoAnalisisDocumento:
        total_paginas = len(paginas_md)

        # Preparar texto completo con etiquetas de página
        contexto_paginas = []
        for p in paginas_md:
            contexto_paginas.append(f"--- [PÁGINA {p['pagina']}] ---\n{p['contenido']}\n")
        texto_unificado = "\n".join(contexto_paginas)

        prompt_usuario = (
            f"Archivo a analizar: '{archivo_nombre}' (Total {total_paginas} páginas)\n\n"
            f"Contenido extraído del documento:\n{texto_unificado}\n\n"
            "Analiza y devuelve el JSON estricto con todos los componentes detectados:"
        )

        async with httpx.AsyncClient(timeout=35.0) as client:
            modelo_a_usar = await self.obtener_modelo_activo(client)
            logger.info(f"Invocando Ollama ({modelo_a_usar}) para analizar '{archivo_nombre}'...")

            # Limitar contexto si es muy largo para que no demore en hardware modesto
            if len(texto_unificado) > 5000:
                texto_enviado = texto_unificado[:5000] + "\n... [Contexto truncado para optimización] ..."
            else:
                texto_enviado = texto_unificado

            prompt_usuario = (
                f"Archivo: '{archivo_nombre}' ({total_paginas} páginas)\n"
                f"Contenido:\n{texto_enviado}\n\n"
                "Extrae Casos de Uso, componentes y devuelve el JSON requerido:"
            )

            try:
                payload = {
                    "model": modelo_a_usar,
                    "messages": [
                        {"role": "system", "content": PROMPT_ANALISTA},
                        {"role": "user", "content": prompt_usuario}
                    ],
                    "stream": False,
                    "format": "json",
                    "options": {
                        "temperature": 0.1,
                        "num_predict": 1024
                    }
                }
                res = await client.post(f"{self.host}/api/chat", json=payload)
                if res.status_code == 200:
                    respuesta_ollama = res.json()
                    contenido_json_str = respuesta_ollama.get("message", {}).get("content", "").strip()

                    # Limpieza por si trae bloques ```json
                    if contenido_json_str.startswith("```"):
                        contenido_json_str = contenido_json_str.split("```")[1]
                        if contenido_json_str.startswith("json"):
                            contenido_json_str = contenido_json_str[4:]
                        contenido_json_str = contenido_json_str.strip()

                    datos_dict = json.loads(contenido_json_str)
                    datos_dict["archivo_nombre"] = archivo_nombre
                    datos_dict["total_paginas"] = total_paginas

                    # Molde estricto Pydantic (Paso 5)
                    resultado = ResultadoAnalisisDocumento.model_validate(datos_dict)
                    consola.info('[Analista de documentos] JSON final\n%s', resultado.model_dump_json(indent=2))
                    return resultado

            except Exception as e:
                logger.warning(f"Fallo al invocar Ollama o timeout alcanzado ({e}). Aplicando fallback analítico inteligente...")

        # Fallback analítico estructurado e inmediato
        resultado = self._analisis_fallback_heuristico(archivo_nombre, paginas_md)
        consola.info('[Analista de documentos] JSON final del análisis heurístico\n%s',
                     resultado.model_dump_json(indent=2))
        return resultado

    def _analisis_fallback_heuristico(self, archivo_nombre: str, paginas_md: List[Dict[str, Any]]) -> ResultadoAnalisisDocumento:
        """
        Extracción heurística de seguridad que identifica componentes y páginas
        mientras el usuario descarga el modelo pesado de Ollama.
        """
        componentes: List[ComponenteExtraido] = []
        plataformas = set()
        riesgos = set()

        cont = 1
        for p in paginas_md:
            num_pag = p["pagina"]
            contenido = p["contenido"]
            lineas = contenido.split("\n")

            for linea in lineas:
                linea_l = linea.lower()
                # Detectar tecnologías
                if "as400" in linea_l or "rpg" in linea_l:
                    plataformas.add("RPG en AS400")
                    riesgos.add("Dependencia con Core AS400 / MQ Series")
                if "spring" in linea_l or "java" in linea_l:
                    plataformas.add("Java Spring Boot")
                if "react" in linea_l:
                    plataformas.add("React TypeScript")

                # Detectar Casos de Uso o Componentes
                if any(k in linea_l for k in ["caso de uso", "cu-", "req-", "módulo", "proceso", "interfaz", "servicio"]):
                    comp_name = linea.replace("#", "").replace("*", "").replace("|", "").strip()
                    if len(comp_name) > 5 and len(comp_name) < 100:
                        plat = "RPG en AS400" if ("as400" in linea_l or "rpg" in linea_l) else "Java Spring Boot"
                        comp = ComponenteExtraido(
                            id=f"COMP-{cont:03d}",
                            nombre=comp_name,
                            tipo="Caso de Uso" if "caso de uso" in linea_l or "cu" in linea_l else "Microservicio",
                            descripcion=f"Componente extraído del documento en la página {num_pag}.",
                            plataforma_lenguaje=plat,
                            complejidad_sugerida="Alta" if "as400" in plat.lower() else "Media",
                            factores_riesgo=["Riesgo de integración con sistema legado"] if "as400" in plat.lower() else [],
                            pagina_origen=num_pag,
                            fuente_extracto=linea[:120],
                            sugerido_por_ia=True,
                            aprobado_humano=False
                        )
                        componentes.append(comp)
                        cont += 1

        if not componentes:
            # Componente mínimo garantizado
            componentes.append(
                ComponenteExtraido(
                    id="COMP-001",
                    nombre="Módulo Principal de Procesamiento",
                    tipo="Microservicio",
                    descripcion="Componente general identificado a partir de la especificación técnica.",
                    plataforma_lenguaje="RPG en AS400" if "AS400" in plataformas else "Java Spring Boot",
                    complejidad_sugerida="Media",
                    factores_riesgo=["Verificar compatibilidad de interfaces"],
                    pagina_origen=1,
                    fuente_extracto=paginas_md[0]["contenido"][:100] if paginas_md else "",
                    sugerido_por_ia=True,
                    aprobado_humano=False
                )
            )

        return ResultadoAnalisisDocumento(
            archivo_nombre=archivo_nombre,
            total_paginas=len(paginas_md),
            resumen_proyecto=f"Proyecto analizado a partir del documento '{archivo_nombre}'.",
            plataformas_detectadas=list(plataformas) or ["Java Spring Boot", "RPG en AS400"],
            factores_riesgo_generales=list(riesgos) or ["Complejidad de integración de servicios"],
            componentes=componentes
        )
