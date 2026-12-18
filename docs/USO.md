# A1 — Análisis del proyecto por terminal

El flujo predeterminado sigue `A1 - Análisis del proyecto (1).pdf`. La ejecución
usa Ollama local y la configuración de `.env`, conservando el modelo configurado.

```powershell
cd "C:\Users\Guillermo\Documents\Proyecto Orquestadores de IA\orquestador"
.\.venv\Scripts\python.exe main.py
```

La terminal organiza los 16 campos de texto en cinco secciones: información
general, alcance, requerimientos, tecnologías y consideraciones adicionales.
Solo son obligatorios Nombre del proyecto, Descripción, Objetivo principal,
Requerimientos funcionales y Lenguajes de programación. Enter omite los demás.
Los campos opcionales también se pueden omitir del JSON. Para introducir varias
líneas escribe `<<`, introduce el texto y termina con una línea `.fin`.

No se solicita código del proyecto, cliente, soporte ni contadores de usuarios
como campos separados. Esos datos, si son relevantes, pueden declararse dentro
de la descripción, restricciones u observaciones.

## Tabla y resumen

Cada fila muestra los campos del PDF y la columna calculada Tamaño total: Código de requerimiento, Nombre,
Descripción, Complejidad de código, Complejidad del requerimiento, Usabilidad,
Tamaño, Tamaño total y Esfuerzo programado (horas). La aplicación asigna los códigos REQ-001,
REQ-002, etc. al resultado validado, omitiendo duplicados textuales. Los códigos
son únicos dentro de cada análisis. La IA no asigna códigos ni calcula horas.

Los niveles son Simple, Promedio y **Completo**, respetando la etiqueta del PDF.
La escala de usabilidad se interpreta como frecuencia de uso: 1 baja, 2 media y
3 alta. Esta correspondencia se declara como configuración; el PDF no define
umbrales de frecuencia. No representa cantidad de interfaces. Las clasificaciones
son estimaciones de IA pendientes de revisión humana.

Se conserva la fórmula confirmada por el usuario:

`Tamaño total por requerimiento = Usabilidad × Tamaño`

`Esfuerzo programado (horas) = Tamaño total / Productividad`

El resumen contiene Total de requerimientos identificados, Tamaño total (suma de
los tamaños totales de los requerimientos) y Esfuerzo total de programación (suma de las horas).
Las horas se muestran con dos decimales en consola; los cálculos y el JSON no se
redondean antes de sumarse. Las descripciones largas se muestran completas con
saltos de línea en la tabla.

## Tablas de referencia guardadas

`app/Config/reglas_etapa1.json` guarda las nueve combinaciones de tamaño, la productividad
uniforme y la escala de frecuencia. La matriz de tamaños es la siguiente.

| Código / Requerimiento | Simple | Promedio | Completo |
|---|---:|---:|---:|
| Simple | 1 | 2 | 3 |
| Promedio | 2 | 4 | 6 |
| Completo | 4 | 7 | 10 |

Las horas de todos los requerimientos se calculan como **tamaño total ÷ 0.115**.
Al consultar un análisis guardado, A1 aplica ese mismo factor a los tamaños
registrados.

## JSON, guardado y recuperación

El ejemplo actualizado contiene los 16 campos y un sistema de citas en C#:

```powershell
.\.venv\Scripts\python.exe main.py --entrada ejemplos/entrada_etapa1.json --salida salidas\resultado_a1.json
```

Para una configuración alternativa:

```powershell
.\.venv\Scripts\python.exe main.py --entrada ejemplos/entrada_etapa1.json --reglas app/Config/reglas_etapa1.json
```

Cada análisis recibe un ID automático y guarda la entrada y una copia de las reglas
antes de consultar a Ollama. La base del formato nuevo es
`salidas/etapa1/a1_analisis.sqlite3`. Después se guardan la clasificación validada,
el resultado y los avisos. Si falla el proveedor, la entrada permanece disponible:

```powershell
.\.venv\Scripts\python.exe main.py --listar
.\.venv\Scripts\python.exe main.py --reanudar ID_MOSTRADO --salida salidas\resultado_a1.json
```

Al reanudar se usa la copia de reglas del análisis, aunque el archivo se haya
editado después. Si ya tiene resultado, se recupera sin otra llamada a IA. Los resultados anteriores
se completan con Tamaño total por fila y el resumen actualizado, conservando las horas.
Las respuestas incompletas o inválidas no se guardan como clasificación final.
Al terminar, la terminal muestra la tabla, el resumen y el JSON final formateado.
La opción `--salida` guarda ese mismo JSON en un archivo.

## Frontend

Se conserva FastAPI en `app/api.py`, CORS, los contratos de entrada/salida, el
exportador TypeScript y sus servicios, esquemas, agentes y grafo. Consulta
[INTEGRACION_FRONTEND.md](INTEGRACION_FRONTEND.md) para iniciar el servidor.
Las rutas `/api/a1/projects/...` conservan su contrato de ficha. Las rutas
`/api/a1/estimaciones` usan los mismos modelos y el mismo servicio de estimación
que el terminal. Consulta [ARQUITECTURA.md](ARQUITECTURA.md) para el mapa de módulos.

## Instalación

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

`requirements.txt` declara las dependencias directas de ejecución. Pip instala
sus dependencias transitivas.

Se retiraron las consolas antiguas y `--legacy`. Los archivos de análisis guardados
en `salidas/` se conservan; el flujo actual usa `main.py --listar` y `--reanudar ID`.
