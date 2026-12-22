# Integración del frontend con el Agente 1

## Arranque local

Con Ollama disponible y el modelo de `.env` instalado:

```powershell
# Desde orquestador
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# En otra terminal, desde frontend_ai
npm run dev
```

Abre http://127.0.0.1:5175. El arranque integrado inicia la API en el puerto 8002 y Vite reenvía `/api/` a `http://127.0.0.1:8002`. La vista previa usa el puerto 4175.
La API reutiliza `ServicioProyectos`, `Repositorio`, el grafo de tres bloques,
`AgenteAnalisis` y `ServicioOllama`. No usa respuestas de ejemplo ni ejecuta A2.
El backend Java hermano y los servicios de estimación/chat del frontend conservan sus contratos.

## Configuración

- Se conservan `OLLAMA_HOST`, `OLLAMA_MODEL`, `OLLAMA_TIMEOUT_SECONDS`,
  `OLLAMA_NUM_CTX`, `OLLAMA_MAX_CORRECCIONES` y `OLLAMA_STREAMING`.
- `VITE_API_BASE_URL` permite indicar un origen alternativo. Con el valor vacío, el frontend usa el proxy de Vite.
- `A1_DATABASE`: ruta alternativa de SQLite; por defecto `salidas/proyectos.sqlite3`.
- `A1_CORS_ORIGINS`: orígenes separados por coma. Por defecto permite `localhost` y `127.0.0.1` en los puertos 5175 y 4175.
- Ejecutar un worker de Uvicorn por base SQLite. Los trabajos son locales al proceso;
  al reiniciar se marcan interrumpidos y pueden reanudarse desde los bloques guardados.
- Para servir `dist`, configurar el mismo proxy `/api/a1` o el origen del orquestador
  antes de compilar, y autorizar el origen correspondiente en CORS.
- La API está pensada para uso local. Un despliegue multiusuario requiere autenticación,
  autorización por proyecto y una cola de trabajos compartida.

## Contrato HTTP

Base: `/api/a1/projects`. OpenAPI: `/openapi.json`; explorador: `/docs` en el puerto 8002.

| Método y ruta | Entrada | Resultado |
|---|---|---|
| PUT `/{uuid}` | `{revision: null o entero, formulario}` | Crea o guarda los datos originales |
| GET `/{uuid}` | — | Recupera proyecto, ficha, revisión y trabajo |
| POST `/{uuid}/analyze` | `{revision, solicitud_id: UUID, reiniciar: boolean}` | 202 y estado del trabajo |
| POST `/{uuid}/confirm` | `{revision, ficha}` | Guarda la ficha editada y confirma revisión humana |
| GET `/{uuid}/handoff` | — | Contrato preparado para A2; exige confirmación |

`formulario`:

```json
{
  "nombre": "Catálogo de biblioteca",
  "tipo": "new",
  "cliente": "Biblioteca",
  "soporte": false,
  "descripcion": "Portal web para registrar libros y consultar su disponibilidad.",
  "objetivo": "Centralizar el catálogo",
  "necesidades": "Registrar libros y consultar su disponibilidad",
  "perfiles": ["Bibliotecarios"],
  "dentro_alcance": "Registro y consulta de libros",
  "fuera_alcance": "Pagos y aplicación móvil",
  "restricciones": "",
  "usuarios_activos": null,
  "usuarios_concurrentes": null
}
```

`tipo`: `new`/`ongoing`. Se mantienen los límites existentes de la interfaz: nombre
3–140 y descripción 30–5000 caracteres. Los perfiles deben ser no vacíos y contener
al menos un elemento. Los volúmenes opcionales son enteros estrictamente positivos;
no se aceptan cadenas, booleanos, fracciones ni cero. Soporte predeterminado: false.

La respuesta tiene `{proyecto_id, sesion_id, proyecto, trabajo}`. La sesión de análisis
es estable por proyecto y usa el mismo UUID. `proyecto` conserva `datos`, `ficha`,
`datos_analizados`, `revision`, `revision_humana`, `analisis_parcial`,
`bloques_completados` y `ficha_anterior`. Los campos originales adicionales se
almacenan como JSON en `datos.contexto_formulario`; el agente recibe todos los datos.
La IA nunca modifica los originales.

`trabajo` es null o `{solicitud_id, estado, error}`; estado: `en_curso`, `completo`,
`error`. El cliente consulta GET cada 1,5 segundos mientras el trabajo está activo.
Las llamadas HTTP tienen timeout de 30 segundos; la generación continúa en el servidor
y se recupera con «Recuperar sesión del servidor». No hay una solicitud HTTP abierta
durante toda la generación.

`ficha` reutiliza requisitos, tecnologías, integraciones, infraestructura, restricciones,
pendientes, contradicciones, supuestos y observaciones de validación. RF/RNF conservan
ID, nombre, descripción, prioridad, categoría, estado, justificación y fuentes.
Las tecnologías e integraciones distinguen origen declarado/propuesto y estado.
`caracteristicas` añade:

```json
{
  "plataformas": ["Web"],
  "migracion": null,
  "descripcion_migracion": "",
  "entregables": [],
  "hitos": "",
  "fecha_objetivo": null,
  "evidencia_fecha": "",
  "presupuesto": null,
  "moneda": null,
  "evidencia_presupuesto": ""
}
```

Migración null significa pendiente de confirmación. Plataformas permitidas: Web,
App móvil nativa, Escritorio, API / Microservicios. Presupuesto positivo y moneda
USD/PEN/EUR/COP. La generación solo conserva fechas ISO y presupuestos con evidencia
textual verificable (importe y moneda incluidos); el usuario puede definirlos después.
Se retiran plataformas expresamente excluidas cuando la exclusión es general.
La validación semántica conserva las dudas y requiere revisión humana; no garantiza
que todas las propuestas de un modelo pequeño sean correctas.

Los esquemas Pydantic son la fuente del contrato. El frontend valida JSON antes de
aplicarlo. Regenerar los tipos/esquemas TypeScript tras cambiar el contrato:

```powershell
.\.venv\Scripts\python.exe scripts/exportar_contrato.py
# También acepta la ruta del archivo TypeScript como primer argumento.
```

## Edición, persistencia y concurrencia

El formulario y las ediciones se autoguardan en los borradores existentes de
localStorage. Las ediciones incompletas se conservan, pero se validan antes de confirmar.
«Guardar borrador» guarda localmente; «Continuar a etapa y actividades» guarda y confirma
la ficha en SQLite antes de navegar. GET permite recuperarla después de reiniciar.
La recuperación advierte antes de reemplazar cambios locales.

Los datos derivados que usa el WBS se actualizan desde la ficha editada. Se conserva
la ficha estructurada completa en `analysis.a1`. La navegación permanece bloqueada
hasta confirmar. Cambiar la entrada exige analizar nuevamente; cambiar resultados
exige volver a confirmar. No se inventan actividades ni estimaciones.

PUT es idempotente para el mismo UUID y contenido. El trabajo se identifica por
`solicitud_id`: repetirlo devuelve su estado, sin invocar de nuevo al agente. Hay un
solo análisis activo por proyecto y se rechazan escrituras durante su ejecución.
Las revisiones optimistas rechazan conflictos con 409. El frontend bloquea doble clic
con una referencia sincrónica y deshabilita el formulario durante la operación.
Regenerar requiere advertencia explícita y conserva la ficha anterior en el servidor.
Los errores del modelo conservan bloques válidos; una reanudación evita repetirlos.

Errores: 404 desconocido, 409 revisión/trabajo incompatible, 422 entrada o ficha inválida.
Los errores del proveedor se registran por clase e ID de proyecto, sin devolver prompts
ni credenciales. Los campos de error de validación no incluyen los valores originales.

## Extracción de documentos A1

`POST /api/a1/documentos/extraer` recibe un archivo como `multipart/form-data`
en el campo `archivo` (PDF, Excel, Word o texto). Devuelve por defecto la respuesta
estructurada para integración: nombre, descripción, alcance, restricciones, entregables,
necesidades, requisitos no funcionales, tecnologías, integraciones, riesgos y observaciones.
Para obtener el formato anterior con `exito`, `total_paginas` y `datos`, envía
`?formato=actual`.

## Verificación

```powershell
# frontend_ai
npm test
npm run build
```

La aplicación usa Ollama real.


## Contrato de estimación compartido con la terminal

Las rutas existentes `/api/a1/projects/...` mantienen su contrato y su grafo por
bloques. No se convierten automáticamente los proyectos ni las bases de datos.
Para consumir el contrato de 16 campos con tamaños y esfuerzos, se añaden:

| Método | Ruta | Resultado |
|---|---|---|
| POST | `/api/a1/estimaciones` | Crea y completa un análisis; devuelve 201 con id, estado, resultado y avisos |
| GET | `/api/a1/estimaciones` | Lista id, nombre y estado |
| GET | `/api/a1/estimaciones/{id}` | Consulta el resultado o estado pendiente, sin llamar a IA |
| POST | `/api/a1/estimaciones/{id}/reanudar` | Reintenta el pendiente o recupera el resultado sin repetir IA |

El cuerpo de POST es el objeto de `ejemplos/entrada_etapa1.json`. Los nombres
internos también son válidos; OpenAPI documenta los nombres en español.
El resultado contiene Requerimientos y Resumen del análisis, con las mismas nueve
columnas y fórmulas que la terminal. La respuesta incluye un id para recuperar el
análisis. Si Ollama falla, responde 502 con el id y un mensaje genérico, conserva
la entrada y permite reintentar. Un id desconocido devuelve 404, entradas inválidas
422. Las rutas de estimación son síncronas; configura el tiempo de espera del
cliente/proxy según OLLAMA_TIMEOUT_SECONDS. Las rutas projects conservan sus
trabajos en segundo plano. No hay importaciones de terminal desde la API.

Las tablas de referencia se cargan desde `app/Config/reglas_etapa1.json`. Cada
análisis guarda una instantánea de las reglas. La persistencia sigue en
`salidas/etapa1/a1_analisis.sqlite3`; los datos existentes continúan disponibles.
El exportador `scripts/exportar_contrato.py` sigue generando el contrato projects
del frontend existente. El contrato de estimaciones está descrito en `/openapi.json`.

## Factores comunes y específicos (F1/F2)

`POST /api/a2/factores` devuelve `{ comunes, especificos }` en los modos
`evaluado` (por defecto) y `provisional`. Con `modo=comunes_provisionales`
devuelve `{ comunes }`. Los dos modos provisionales funcionan sin Ollama.

```ts
export interface RepartoDTO {
  desarrollo: number;
  calidad: number;
}

export interface EspecificoDTO {
  nombre: string;
  porcentaje: number;
  reparto: RepartoDTO;
  justificacion: string;
}

export type ComunDTO = EspecificoDTO;

export interface EspecificoResponseDTO {
  especificos: EspecificoDTO[];
}

export interface ComunesResponseDTO {
  comunes: ComunDTO[];
}

export interface FactoresResponseDTO extends ComunesResponseDTO, EspecificoResponseDTO {}
```

Los nombres provienen del catálogo F1/F2. Un `porcentaje` de `3` equivale al
3 % de `baseDesarrollo`. Los valores del reparto van de 0 a 100 y deben sumar
100, con tolerancia de 0,01 puntos porcentuales. Para calcular horas de un
equipo, multiplica `baseDesarrollo × porcentaje / 100 × repartoDelEquipo / 100`.

Los específicos pendientes se omiten y los factores evaluados como fuera de
alcance o ya cubiertos se devuelven con porcentaje 0. En modo provisional,
`especificos` es una lista vacía. Testing acepta este objeto agrupado en el
campo `factores`.

## Evaluación cualitativa de factores comunes (F1)

`POST /api/a2/factores-comunes` recibe `{ proyecto, requerimientos, catalogo }`.
Consulta `FactorComunRequestDTO` y `FactorEvaluadoResponse` en `/openapi.json`.
Cada entrada del catálogo incluye `id`, `nombre`, `descripcion` y `criterios`
con los textos de `ninguno`, `bajo`, `medio` y `alto`. La respuesta es
`{ factores: [{ factorId, justificacion, nivel }] }` en el orden del catálogo.
La evaluación usa el catálogo enviado y devuelve un nivel cualitativo por factor.

Para usar datos de A1, proyecta los campos de proyecto y requerimiento
indicados en OpenAPI. En la respuesta estructurada, convierte `promedio` a
`medio` en las dos complejidades y convierte la usabilidad `1`, `2` y `3`
a `baja`, `media` y `alta`, respectivamente. Para datos de la estimación
detallada, los valores `Simple`, `Promedio` y `Completo` se convierten a
`simple`, `medio` y `complejo`. Completa los valores nulos antes de llamar
al agente. Para usar la propuesta de cuatro niveles del estimador, llama
`GET /api/a2/factores-comunes/catalogo` y copia su respuesta completa en
`catalogo`. Devuelve los seis factores `FAC01` a `FAC06` con sus criterios.

Para aplicar sus tasas, envía la respuesta completa de la evaluación en
`evaluacionComunes` de `POST /api/a2/factores?modo=evaluado`, además de
`baseDesarrollo`, `analisis` y `requerimientos`. Se requieren los seis IDs
del catálogo del estimador. La API calcula F1 con la propuesta y evalúa F2
con su lógica habitual. Pega la respuesta agrupada en el campo `factores`
de `POST /api/a2/testing`. Si omites `evaluacionComunes`, el cálculo F1
utiliza la escala histórica. Con `modo=provisional` puedes comprobar la
conversión de `evaluacionComunes` sin invocar Ollama para F2.

La API responde `422` por una entrada inválida y `502` si Ollama produce
una propuesta inválida o incompleta. El agente puede dividir el catálogo
en lotes y conserva el proyecto y los requerimientos en cada lote. Con
`413`, el proyecto y un factor superan el presupuesto de contexto estimado.
Reduce el texto o ajusta `OLLAMA_NUM_CTX` según la capacidad del modelo.

## Factores de riesgos F6

`POST /api/a2/riesgos` recibe `analisis`, `requerimientos`, `trabajoPrevio` y `esfuerzoPrevio`.
El frontend envía los resultados disponibles de la base y F1 a F5. Un consumidor de la API también
puede suministrar extractos de documentos en `documentos`. El agente verifica cada cita contra la
fuente que recibió y devuelve la evaluación de los 21 factores del catálogo. La lista `riesgos`
contiene los hallazgos relevantes, incluidos los de cero horas y los pendientes de estimación.

Python multiplica cantidad por horas por unidad y suma las actividades por disciplina. Una actividad
previa o compartida conserva su referencia para revisión y contribuye una sola vez al esfuerzo total.
La criticidad combina probabilidad e impacto para priorización. El subtotal de F6 suma únicamente
horas estimadas y se agrega al acumulado previo. El frontend conserva el estado, las horas y los
comentarios de cada riesgo en el borrador para su revisión y edición.

## Factores Estáticos e ITO (F5)

`POST /api/a2/estaticos-ito` recibe el contrato unificado `camelCase` (`baseDesarrollo`, `analisis`, `requerimientos`, `trabajoPrevio` y `factores` opcional con catálogo por defecto F5; también acepta los alias previos `horas_totales_requerimientos` y `trabajo_previo`). Devuelve `factores` (`id`, `estado`, `nivelEsfuerzo`, `horasDesarrollo`, `horasCalidad`, `horasEtapas`, `horasTotales`, `justificacion`, `evidencia`, `cubiertoPor`), `totales` y `modeloUsado`. Usa el modelo de estimación configurado.

Cada fila queda estimada, pendiente por falta de evidencia o marcada como no
aplicable por exclusión o cobertura previa. Los totales solo suman las horas
estimadas o manuales. Desarrollo y Calidad conservan el redondeo a 0,5 horas y
el límite de 120 horas por disciplina del miniagente. Para ITO se usa la distribución por fases del frontend y se exige evidencia del perfil y de las fases con trabajo directo.

## Contrato unificado (camelCase) de extremos A1 y A2

Todos los endpoints principales aceptan y devuelven claves en `camelCase` y errores HTTP estándar (`400`, `404`, `409`, `422`, `502`, `503`, `504` con `detail`):

| Paso | Método y ruta | Entrada principal | Salida principal |
|---|---|---|---|
| Salud | `GET /api/health` | — | `{ status: "ok" }` |
| 1. Extraer | `POST /api/a1/documentos/extraer` | `multipart/form-data` (`archivo`) | `DatosAnalisisExtraccionDTO` (`camelCase`) |
| 2. Requerimientos | `POST /api/a1/estimaciones` | Salida de Paso 1 (`DatosAnalisisResponseDTO`) | Arreglo `RequerimientoResponseDTO[]`. El encabezado `Location` identifica la estimación. |
| 2b. Consultar / Reanudar | `GET /api/a1/estimaciones/{id}`, `POST /api/a1/estimaciones/{id}/reanudar` | `?formato=estructurado` o `actual` | Arreglo de requerimientos o respuesta anterior |
| 3. Factores F1/F2 | `POST /api/a2/factores` (modo: evaluado, provisional o comunes_provisionales) | `{ baseDesarrollo, analisis, requerimientos, contextoAdicional? }` | `{ comunes, especificos }` o `{ comunes }` según el modo |
| 3a. Evaluación cualitativa F1 | `POST /api/a2/factores-comunes` | `FactorComunRequestDTO` | `FactorEvaluadoResponse` |
| 4. Testing F4 | `POST /api/a2/testing` | `{ baseDesarrollo, analisis, requerimientos, factores?, gestion?, estaticos?, suiteRegresion? }` | `{ actividades, baseDesarrollo, totalHoras, puntaje, nivel, criterios, rangoHoras, avisos }` |
| 5. Estáticos e ITO F5 | `POST /api/a2/estaticos-ito` | `{ baseDesarrollo?, analisis, requerimientos, trabajoPrevio?, factores? }` | `{ factores, totales, modeloUsado }` |
| 6. Riesgos F6 | `POST /api/a2/riesgos` | `{ baseDesarrollo?, analisis, requerimientos, trabajoPrevio?, documentos?, estimarSinPlan?, esfuerzoPrevio? }` | `{ riesgos, evaluacionCatalogo, totales, avisos }` |
