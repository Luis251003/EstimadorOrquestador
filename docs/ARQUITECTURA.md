# Arquitectura de A1

La refactorización separa los adaptadores de consola y HTTP de la lógica de
clasificación, cálculo y almacenamiento. Conserva los dos contratos existentes:
la ficha por bloques que usa el frontend y la estimación del PDF de 16 entradas.
La ficha no se convierte en una estimación de forma implícita.

## Estructura

```text
orquestador/
  main.py                         Entrada compatible: python main.py
  terminal/
    __main__.py                   Alternativa: python -m terminal
    cli.py                        Argumentos, ejecución manual y exportación JSON
    consola.py                    Captura y tabla de resultados
    streaming.py                  Vista provisional y métricas de consola
  app/
    api.py                        API existente de proyectos y montaje de rutas
    api_estimacion.py             Adaptador HTTP del servicio compartido
    Agents/
      agente_analisis.py          Ficha por bloques existente
      validacion_analisis.py      Reglas de coherencia de esa ficha
      agente_estimacion.py        Clasificación del contrato de estimación
    Config/
      configuracion.py            Variables .env de Ollama
      rutas.py                    Rutas relativas al proyecto, no al cwd
      reglas_estimacion.py        Carga de las tablas validadas
      reglas_etapa1.json          Tabla de tamaños, productividad y frecuencias
    Prompts/
      prompt_analisis.py          Instrucciones de la ficha por bloques
      prompt_estimacion.py        Instrucciones de clasificación del PDF
    Schemas/
      esquema_analisis.py         Contratos de la ficha y sus proyectos
      esquema_web.py             Contrato del frontend existente
      esquema_estimacion.py      Entrada, clasificación, reglas y respuesta HTTP
    Services/
      servicio_ollama.py          Proveedor de la ficha por bloques
      cliente_ollama.py           Transporte JSON compartido, sin UI
      proyectos.py               Casos de uso y persistencia de la ficha
      servicio_estimacion.py      Crear, completar y consultar una estimación
      calculo_estimacion.py       Tamaños, productividad y esfuerzo sin efectos IO
      repositorio_estimacion.py   SQLite, instantáneas y recuperación
    Graphs/
      grafo_analisis.py           Secuencia de bloques de la ficha
  ejemplos/
    entrada_etapa1.json           Ejecución manual de un caso completo
  docs/
    USO.md                        Instalación y comandos
    INTEGRACION_FRONTEND.md       Contratos y arranque de la API
    ARQUITECTURA.md               Este mapa y decisiones
  scripts/
    exportar_contrato.py          Generador del contrato TypeScript existente
  salidas/                        Bases y resultados existentes, sin mover
  requirements.txt
  .env y .env.example
```

Los archivos `__init__.py` marcan paquetes y se omiten en el esquema por brevedad.
El README de la raíz se mantiene únicamente como índice de entrada.

## Dirección de dependencias

`main.py → terminal → servicio_estimacion → agente / cálculo / repositorio`

`api_estimacion → servicio_estimacion → agente / cálculo / repositorio`

`api → proyectos → grafo → agente_analisis → servicio_ollama`

Ambos proveedores de IA usan `cliente_ollama.solicitar_json`. El transporte no
imprime ni conoce terminal o FastAPI. Recibe callbacks opcionales para fragmentos
y respuesta completa. Solo `terminal/streaming.py` conecta esos eventos con stdout
y decide si habilitar la vista mediante OLLAMA_STREAMING. Los agentes de negocio
no leen esa preferencia de presentación. Los mensajes técnicos de la ficha pasan
a logging, que el proceso anfitrión puede configurar.

Los módulos de `app/` no importan `terminal/`. El servicio de estimación acepta un
repositorio y un proveedor, permitiendo verificar terminal y HTTP sin llamar a IA.
No se añadió un contenedor de dependencias, jerarquías de clases ni un framework
adicional. Las carpetas existentes de `app/` mantienen sus nombres para limitar
cambios en importaciones y preservar consumidores actuales.

## División del archivo anterior

`etapa1_terminal.py` reunía siete responsabilidades: modelos, tablas de referencia,
prompt y llamada a IA, cálculos, SQLite, captura/presentación y argumentos CLI.
Su contenido se distribuyó entre los módulos indicados. No se conserva una segunda
implementación en la raíz. `main.py` mantiene el comando habitual y solo delega.
`streaming_terminal.py` se dividió entre el transporte reutilizable y la vista de
consola. La API ya no importa opcionalmente esa vista.

El validador de la ficha permanece en su módulo actual: sus reglas son cohesivas
y forman parte del contrato del frontend. Cambiar o fragmentar sus algoritmos
en esta reorganización añadiría riesgo sin resolver el acoplamiento de la consola.

## Compatibilidad y rutas

Las bases conservan sus ubicaciones y esquemas: `salidas/proyectos.sqlite3` para
la ficha y `salidas/etapa1/a1_analisis.sqlite3` para la estimación. Las instantáneas
de reglas y los resultados previos siguen siendo recuperables. Las clasificaciones,
aliases, restricciones de entrada, tamaño total y cálculo de esfuerzo no cambian.

Las rutas `/api/a1/projects/...` mantienen sus cinco operaciones y contratos.
Las nuevas rutas `/api/a1/estimaciones` permiten al frontend consumir exactamente
el servicio de estimación de la consola. No requieren que el frontend existente
cambie; su adopción es opcional. Se documentan en INTEGRACION_FRONTEND.md y OpenAPI.

La configuración de reglas se trasladó a `app/Config/reglas_etapa1.json`. Los
argumentos `--entrada`, `--salida` y `--reglas` siguen aceptando rutas del usuario
relativas al directorio desde el que se invoca el comando. Las rutas internas y
la búsqueda de .env se calculan desde la ubicación del proyecto.

El exportador TypeScript resuelve ahora la raíz sin depender de que la carpeta
se llame orquestador. Conserva su destino predeterminado en el frontend hermano
y permite indicar un archivo de destino explícito.

## Verificación

La reorganización se verificó fuera del árbol del proyecto para no restaurar la
carpeta de tests retirada a petición del usuario. Se comparan los esquemas y
189 combinaciones de cálculo con la implementación previa; se comprueban captura,
JSON, SQLite, reglas guardadas, fallos recuperables y transporte sin inferencia real.
También se comprueban dependencias de importación y ausencia de importaciones UI
desde app. Los resultados de la verificación son:

| Comprobación | Resultado |
|---|---|
| 189 combinaciones frente a la implementación anterior | Idénticas |
| Esquemas de entrada y clasificación | Idénticos |
| 17 comprobaciones HTTP del contrato projects existente | Correctas |
| Rutas HTTP nuevas, CORS, errores y recuperación | Correctas |
| Resultado compartido HTTP → consola → JSON | Idéntico, sin otra inferencia |
| OpenAPI de todas las operaciones y modelos anteriores | Sin cambios |
| Contrato TypeScript generado | Idéntico en bytes al usado por el frontend |
| TypeScript del frontend, sin emitir archivos | Correcto |
| Importaciones de UI desde app y ciclos estáticos de carga | Ninguno |

Las verificaciones de análisis usan un proveedor simulado. No se mide calidad
semántica ni rendimiento de una inferencia real con Ollama. Los prompts y parámetros
de modelo se conservan. No se modificaron el frontend ni sus archivos generados.
