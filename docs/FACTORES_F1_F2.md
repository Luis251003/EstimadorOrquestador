# Metodología de estimación F1 y F2

F1 y F2 aplican sobre la misma base de horas de Desarrollo obtenida de Requerimientos. F1 cubre actividades comunes que generan esfuerzo adicional. F2 cubre trabajo incremental atribuible a condiciones del proyecto.

## Catálogo F1 de cuatro niveles

`GET /api/a2/factores-comunes/catalogo` publica los criterios de la propuesta de negocio. El agente devuelve la evaluación cualitativa. Si el consumidor adjunta esa evaluación en `evaluacionComunes` al calcular F1/F2, Python aplica esta matriz:

| ID | Factor | Ninguno | Bajo | Medio | Alto | Desarrollo / Calidad |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| FAC01 | Documentación | 0 % | 3 % | 6 % | 10 % | 90 / 10 |
| FAC02 | Quality Control | 0 % | 5 % | 8 % | 12 % | 100 / 0 |
| FAC03 | Entrenamiento de usuario | 0 % | 3 % | 5 % | 8 % | 100 / 0 |
| FAC04 | Developer Quality Assurance | 0 % | 5 % | 7 % | 10 % | 100 / 0 |
| FAC05 | Pruebas de rendimiento | 0 % | 3 % | 5 % | 8 % | 100 / 0 |
| FAC06 | Pruebas de seguridad (SSA) | 0 % | 3 % | 5 % | 8 % | 100 / 0 |

El 56 % es la suma de los seis niveles altos. La aprobación de un tope acumulado está pendiente.

## Escala histórica de F1

Las solicitudes F1/F2 sin `evaluacionComunes` conservan la escala interna 0 %, 1 %, 2 %, 3 %, 4 % y 5 %, con tope individual de 5 %. Las secciones y los escenarios F1 siguientes describen esa escala. El reparto se decide según la evidencia disponible.

## Evidencia y nivel de aplicación

1. Identificar el entregable o trabajo adicional, su responsable y el alcance. Contar componentes, flujos, interfaces, artefactos, perfiles, controles o juegos de datos según el factor. Relacionar ese volumen con la criticidad, el retrabajo y la complejidad que todavía falta cubrir.
2. Separar el alcance ya pagado por la base, F1, F2, F3 o F4. Registrar una actividad en el origen que la ejecuta. Por ejemplo, una revisión de diseño corresponde a Quality Control, la verificación técnica durante el desarrollo corresponde a Developer QA y la certificación de aceptación corresponde a F4.
3. Si una exclusión, cobertura previa o reutilización completa está acreditada, asignar 0 %. Si Ollama no aporta una evaluación verificable, F1 usa un porcentaje provisional de 1 % sin señales, 2 % con una señal moderada o 3 % con una señal fuerte del factor. La fila muestra una advertencia y distingue las señales detectadas de lo que falta confirmar. En F2, la falta de información deja el porcentaje pendiente y el total parcial.
4. Cuando se pueden desglosar horas por responsable, estimar las tareas y sumar sus horas. El porcentaje implícito es el esfuerzo adicional dividido entre la base, multiplicado por 100. Si el desglose de un común supera el 5 %, el sistema conserva 5 % y emite una advertencia para revisión. Una tasa total de F1 superior al 5 % puede resultar de varios factores válidos.
5. Aplicar la matriz al trabajo incremental y distribuirlo por responsabilidad. Los puntos F2 son una calibración interna provisional. Revisar desvíos con proyectos comparables, normalizando por alcance y equipo. Una condición favorable reduce o elimina el recargo dentro de este modelo. La evidencia disponible no permite atribuir porcentajes negativos al Excel original.

De Entrada provienen el código y nombre del componente, complejidad técnica y funcional, usabilidad, tamaño, lenguaje, plataforma, casos de uso y comentarios. Productividad aporta el esfuerzo por componente y la base. Cantidades y concentración se pueden inferir contando componentes o integraciones identificados. Se necesitan datos adicionales para experiencia del equipo y del usuario, disponibilidad de SME, estabilidad de requisitos, cobertura documental, herramienta obligatoria, volumen esperado, controles sectoriales, responsabilidades y productividad histórica.

## Matriz F1

Los niveles son 0 no aplica, 1 muy bajo, 2 bajo, 3 medio, 4 alto y 5 muy alto. Cada nivel aplica el mismo número de puntos porcentuales. Los anclajes de cada fila describen trabajo adicional, incluso cuando una actividad con el mismo nombre ya aparece en la base.

| Factor | 0 % | 1 % | 2 % | 3 % | 4 % | 5 % | Evidencia y reparto |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Documentación | Sin actualización adicional confirmada | Nota puntual | Actualizar un artefacto local | Varias guías técnicas con revisión | Artefactos cruzados y trazabilidad | Expediente de auditoría multicanal | Lista de guías y versiones. Desarrollo redacta. Calidad verifica evidencias o trazabilidad si tiene esa responsabilidad. |
| Quality Control | Revisión ya cubierta | Checklist local | Revisión de un flujo | Trazar varios entregables | Revisiones cruzadas de un proceso crítico | Puertas múltiples de control y evidencias regulatorias | Plan de revisiones, artefactos y aprobaciones. Desarrollo revisa sus entregables si es responsable. Calidad asume la revisión independiente asignada. |
| Entrenamiento de usuario | Flujo y roles intactos o capacitación excluida | Aviso orientado | Guía y demo para un perfil | Talleres con escenarios | Varios roles o sedes | Despliegue escalonado con prácticas y apoyo al aprendizaje | Perfiles, sedes, cambios y sesiones. Desarrollo prepara demos y materiales técnicos. Calidad valida ejercicios o procedimientos cuando corresponde. |
| Developer Quality Assurance | Aseguramiento técnico ya incluido | Revisión puntual de código | Controles de un módulo | Validaciones técnicas de varios módulos | Contratos críticos, fallos y automatización | Controles reforzados en varias plataformas | Componentes, contratos y cobertura técnica. Desarrollo ejecuta revisiones y controles preventivos. Calidad toma las revisiones independientes acordadas. |
| Pruebas de rendimiento | Fuera de alcance o capacidad intacta confirmada | Umbral puntual | Carga típica de un flujo | Carga y concurrencia de varios flujos | Estrés, picos o lotes críticos | Capacidad sistémica y resiliencia en varios ambientes | SLA, concurrencia, volumen, lotes y ambientes. Desarrollo instrumenta y diagnostica. Calidad diseña, ejecuta y valida la prueba especializada asignada. |
| Pruebas de seguridad (SSA) | Fuera de alcance con superficie intacta confirmada | Revisión puntual | Verificar un control | Varios controles en un perímetro | Datos sensibles o exposición nueva | Evaluación integral de fronteras y evidencia de remediación | Clasificación de datos, controles y evaluaciones exigidas. Desarrollo inventaría y corrige hallazgos. Calidad revisa evidencias y realiza la evaluación independiente asignada. |

El ejemplo transcrito usa 3 % para documentación y 5 % para Quality Control y Developer QA. Esas cifras son coherentes con guías técnicas revisadas y un alcance alto de revisión y prevención, respectivamente, si se confirman tales actividades. El 90/10 puede corresponder a redacción técnica con revisión acotada. El 100/0 corresponde a controles ejecutados íntegramente por Desarrollo. Los ceros del ejemplo requieren exclusión o cobertura confirmada. La captura muestra 10 % para Documentación y el texto 3 %. La regla actual establece el límite de 5 % y prevalece para el sistema.

## Matriz F2

Cada fila usa su escala de porcentajes para los niveles 1 a 5. El nivel 0 requiere evidencia de que no existe trabajo incremental del tipo descrito. Si falta el indicador, la evaluación sigue pendiente.

| ID y factor | Indicadores y anclajes crecientes para niveles 1 a 5 | Tasas % | Evidencia y responsables |
| --- | --- | --- | --- |
| F2-01 Experiencia empresarial del equipo | Duda puntual · regla local · varios flujos de un dominio · varios dominios · conocimiento regulatorio crítico | 0,5 / 1 / 2 / 3 / 4 | Historial y brechas verificadas. Desarrollo aprende y aclara reglas. Calidad revisa ejemplos y cobertura. |
| F2-02 Experiencia tecnológica del equipo / Nueva tecnología | Consulta · práctica acotada · prototipo · integración con componentes dependientes · adopción transversal | 0,5 / 1 / 2,5 / 4 / 6 | Experiencia confirmada, tecnologías y componentes. Desarrollo realiza prototipos. Calidad valida comportamientos y entornos. |
| F2-03 Herramientas utilizadas | Ajuste local · configuración de un flujo · adaptar varios flujos · automatización interequipos · cambio de cadena de entrega | 0,5 / 1 / 1,5 / 2,5 / 4 | Inventario y flujos existentes. Desarrollo modifica herramientas. Calidad verifica los flujos de validación afectados. |
| F2-04 Componentes reutilizables | Adaptación menor · adaptar un módulo · varios contratos · compatibilidad crítica · adaptación transversal | 0,5 / 1 / 2 / 3,5 / 5 | Inventario reutilizable y brechas. Desarrollo adapta. Calidad valida compatibilidad. La reutilización directa elimina el recargo. |
| F2-05 Reutilización de casos de uso / escenarios de prueba | Ajustar datos · revalidar una suite · varias suites · trazabilidad cruzada · revalidación transversal | 0,25 / 0,5 / 1 / 2 / 3 | Inventario y diferencias. Desarrollo prepara datos y adaptaciones. Calidad mapea y valida casos. |
| F2-06 Dependencias externas | Ajustar contrato · una dependencia con ajustes · varias interfaces · proveedores críticos · dependencias críticas múltiples con reintentos | 0,5 / 1,5 / 2,5 / 4 / 6 | Interfaces, dueños, acuerdos y bloqueos. Desarrollo integra y adapta. Calidad valida contratos, errores y evidencias. |
| F2-07 Comunicación | Aclaración local · un traspaso técnico · varios equipos · contrapartes desalineadas · retrabajo multisitio | 0,25 / 0,5 / 1 / 1,5 / 2,5 | Incidencias y artefactos que requieren aclaración. Desarrollo y Calidad imputan sus tareas técnicas, no reuniones ya cubiertas en Gestión. |
| F2-08 Requisito volátil | Cambio puntual · cambios en una regla · iteraciones de varios casos · retrabajo de procesos críticos · rediseño transversal | 0,5 / 1 / 2 / 3,5 / 5 | Historial de cambios, reglas y pruebas afectadas. Desarrollo reimplementa y Calidad revalida. |
| F2-09 Migración | Carga simple · mapeo local · varias fuentes · conciliación y reversión críticas · migración multifuente compleja con reversión | 1 / 2 / 4 / 6 / 8 | Inventario, reglas, ensayos y reversión. Desarrollo migra y automatiza. Calidad concilia y valida controles. |
| F2-10 Disponibilidad de SME (Subject Matter Expert) | Consulta alternativa · revisión adicional · múltiples supuestos · conocimiento crítico limitado · validación de varias áreas sin SME disponible | 0,25 / 0,75 / 1,5 / 2,5 / 4 | Disponibilidad confirmada y supuestos. Desarrollo documenta alternativas. Calidad valida evidencia independiente. |
| F2-11 Retraso en la respuesta del cliente | Corregir un artefacto · ajuste local · trabajo en varios artefactos · reejecución de flujo crítico · replanteamiento en varios equipos | 0,25 / 0,5 / 1 / 2 / 3 | Respuestas retrasadas y retrabajo observable. Imputar solo por equipo ejecutor del retrabajo. |
| F2-12 Requisito complejo | Prueba de concepto puntual · verificación técnica adicional · prototipo y validación extra · varias restricciones críticas · validación transversal extraordinaria | 0,5 / 1 / 2 / 3 / 4,5 | Casos de uso y desglose de trabajo fuera de base. Desarrollo realiza el trabajo técnico. Calidad valida casos o resultados adicionales. |
| F2-13 Disponibilidad de documentación | Revisar vacío puntual · reconstruir un artefacto · reconstrucción de varios flujos · recuperar reglas críticas · recuperar conocimiento multicanal | 0,5 / 1 / 2 / 3 / 4 | Inventario, vigencia y vacíos. Desarrollo reconstruye la información. Calidad contrasta resultados y trazabilidad. |
| F2-14 Gran volumen de datos | Muestra local · preparación de un lote · varios volúmenes representativos · partición o diseño para carga crítica · procesamiento transversal a escala | 0,5 / 1,5 / 3 / 4,5 / 6 | Tamaño, tasa, picos y límites. Desarrollo adapta datos y diseño. Calidad verifica consistencia bajo volumen. |
| F2-15 Presencia de herramienta específica | Configuración puntual · habilitación del equipo · integración en un flujo · certificación de varios flujos · despliegue transversal obligatorio | 0,5 / 1 / 2 / 3 / 5 | Exigencia de herramienta, habilitación e interfaces. Desarrollo instala la integración. Calidad califica su uso. |
| F2-16 Nivel de experiencia del usuario final | Aclaración · validar perfil local · adaptar varios escenarios · validar distintos perfiles · adaptación transversal de flujos | 0,25 / 0,5 / 1,5 / 2,5 / 4 | Perfil y brechas medibles. Desarrollo adapta flujos. Calidad evalúa resultados. Registrar la capacitación en F1. |
| F2-17 Documentos de Arquitectura y Gobierno de Datos | Anexo · inventario local · varios artefactos · linaje y aprobaciones múltiples · gobierno transversal | 0,5 / 1 / 2,5 / 4 / 6 | Entregables exigidos, fuentes y aprobadores. Desarrollo construye artefactos. Calidad revisa trazabilidad adicional. |
| F2-18 Generación de data de prueba | Datos puntuales · preparar un juego · varios escenarios o casos frontera · anonimizar y combinar fuentes · generación masiva sensible | 0,5 / 1 / 2,5 / 4 / 6 | Juegos, fuentes, privacidad y automatización. Desarrollo habilita generadores. Calidad diseña y valida datos. |
| F2-19 Transferencia al equipo ejecutor | Aclarar una entrega · guía local · ensayos de recepción · ensayos con varios equipos · transferencia de plataforma crítica | 0,25 / 0,75 / 1,5 / 2,5 / 4 | Plan, brechas y entregables. Desarrollo prepara el traspaso. Calidad verifica recepción y evidencias. |
| F2-20 Soporte de Developer a Planificación | Consulta · desglose local · análisis de varias dependencias · secuencia de entregas críticas · planificación técnica transversal | 0,25 / 0,5 / 1 / 2 / 3,5 | Plan y solicitudes técnicas. Desarrollo realiza el análisis técnico. Calidad imputa sus propias validaciones solo si se le asignan aparte. |

El 2 % de Requisito complejo coincide con el anclaje medio propuesto si se acredita trabajo fuera de la base. El 50/50 encaja cuando el prototipo de Desarrollo y la validación de Calidad consumen esfuerzos parecidos. El ejemplo por sí solo no demuestra esa asignación.

## Distribución y dependencias

| Reparto Desarrollo / Calidad | Evidencia para elegirlo |
| --- | --- |
| 100/0 | Todas las tareas incrementales requieren implementación, remediación o controles ejecutados por Desarrollo. |
| 90/10 o 75/25 | Predomina el trabajo técnico de Desarrollo con verificación de Calidad puntual o parcial. |
| 50/50 | Los desgloses de implementación y validación independiente tienen esfuerzos comparables. |
| 25/75 o 10/90 | Predomina verificación o evidencia de Calidad. Desarrollo aporta preparación o soporte limitado. |
| 0/100 | Todas las tareas incrementales se asignan a Calidad y Desarrollo ya cubre su trabajo en la base u otro factor. |

La relación matemática es independiente. Para cada factor, horas = base × tasa / 100, horas de Desarrollo = horas × reparto de Desarrollo / 100 y horas de Calidad = horas − horas de Desarrollo. Solo se redondea al mostrar. F2 no se calcula sobre F1. Los dos informan a F3 sobre coordinación y a F4 sobre alcance ya cubierto, pero sus horas no se convierten en la base para los porcentajes fijos de UAT. La especificación disponible aporta el ejemplo de C13. La fórmula exacta, los identificadores históricos y las explicaciones de la transcripción requieren el libro y la transcripción originales. Los IDs F1/F2 de esta guía identifican de manera estable el catálogo del sistema.

## Tres escenarios de control

La base se mantiene en 190,48 h. En **Baja**, se actualiza una tabla de tasas, se reutiliza un módulo con una adaptación puntual y las áreas confirman el resto de exclusiones. En **Media**, cambian varios flujos, hay una interfaz externa, documentación parcial, varios controles y datos de prueba por preparar. En **Alta**, intervienen varios equipos nuevos en el dominio, un flujo regulatorio crítico, tecnología con brecha acreditada, migración multifuente y pruebas especializadas obligatorias. Cada celda muestra porcentaje, horas del factor y reparto Desarrollo/Calidad. Para aislar el efecto de las condiciones, estos ejemplos suponen confirmación de los ceros.

| Factor | Baja | Media | Alta |
| --- | --- | --- | --- |
| F1-01 | 1,00 % · 1,90 h · 100/0 | 3,00 % · 5,71 h · 90/10 | 5,00 % · 9,52 h · 75/25 |
| F1-02 | 1,00 % · 1,90 h · 100/0 | 3,00 % · 5,71 h · 75/25 | 5,00 % · 9,52 h · 75/25 |
| F1-03 | 0 % confirmado | 2,00 % · 3,81 h · 75/25 | 4,00 % · 7,62 h · 50/50 |
| F1-04 | 1,00 % · 1,90 h · 100/0 | 3,00 % · 5,71 h · 100/0 | 5,00 % · 9,52 h · 90/10 |
| F1-05 | 0 % confirmado | 2,00 % · 3,81 h · 25/75 | 5,00 % · 9,52 h · 25/75 |
| F1-06 | 0 % confirmado | 2,00 % · 3,81 h · 25/75 | 5,00 % · 9,52 h · 25/75 |
| F2-01 | 0 % confirmado | 0 % confirmado | 2,00 % · 3,81 h · 75/25 |
| F2-02 | 0 % confirmado | 0 % confirmado | 4,00 % · 7,62 h · 75/25 |
| F2-03 | 0 % confirmado | 0,50 % · 0,95 h · 100/0 | 1,50 % · 2,86 h · 75/25 |
| F2-04 | 0,50 % · 0,95 h · 100/0 | 1,00 % · 1,90 h · 75/25 | 2,00 % · 3,81 h · 75/25 |
| F2-05 | 0 % confirmado | 0,50 % · 0,95 h · 25/75 | 1,00 % · 1,90 h · 25/75 |
| F2-06 | 0 % confirmado | 1,50 % · 2,86 h · 75/25 | 4,00 % · 7,62 h · 50/50 |
| F2-07 | 0 % confirmado | 0 % confirmado | 1,00 % · 1,90 h · 50/50 |
| F2-08 | 0 % confirmado | 0 % confirmado | 2,00 % · 3,81 h · 50/50 |
| F2-09 | 0 % confirmado | 0 % confirmado | 8,00 % · 15,24 h · 60/40 |
| F2-10 | 0 % confirmado | 0,25 % · 0,48 h · 50/50 | 1,50 % · 2,86 h · 50/50 |
| F2-11 | 0 % confirmado | 0 % confirmado | 0,50 % · 0,95 h · 50/50 |
| F2-12 | 0 % confirmado | 2,00 % · 3,81 h · 50/50 | 3,00 % · 5,71 h · 50/50 |
| F2-13 | 0 % confirmado | 1,00 % · 1,90 h · 100/0 | 2,00 % · 3,81 h · 75/25 |
| F2-14 | 0 % confirmado | 0,50 % · 0,95 h · 75/25 | 4,50 % · 8,57 h · 50/50 |
| F2-15 | 0 % confirmado | 0 % confirmado | 2,00 % · 3,81 h · 75/25 |
| F2-16 | 0 % confirmado | 0 % confirmado | 1,50 % · 2,86 h · 50/50 |
| F2-17 | 0 % confirmado | 1,00 % · 1,90 h · 75/25 | 4,00 % · 7,62 h · 75/25 |
| F2-18 | 0 % confirmado | 1,00 % · 1,90 h · 25/75 | 4,00 % · 7,62 h · 25/75 |
| F2-19 | 0 % confirmado | 0 % confirmado | 1,50 % · 2,86 h · 75/25 |
| F2-20 | 0 % confirmado | 0,25 % · 0,48 h · 100/0 | 1,00 % · 1,90 h · 100/0 |

| Escenario | F1 total / Desarrollo / Calidad (h) | F2 total / Desarrollo / Calidad (h) | Desarrollo con base (h) | Calidad (h) | Acumulado F1 y F2 con base (h) |
| --- | --- | --- | --- | --- | --- |
| Baja | 5,71 / 5,71 / 0,00 | 0,95 / 0,95 / 0,00 | 197,15 | 0,00 | 197,15 |
| Media | 28,57 / 19,91 / 8,67 | 18,10 / 11,91 / 6,19 | 222,29 | 14,86 | 237,15 |
| Alta | 55,24 / 31,43 / 23,81 | 97,14 / 57,72 / 39,43 | 279,62 | 63,24 | 342,86 |

## Implementación y revisión

`POST /api/a2/factores` recibe `baseDesarrollo`, `analisis`, `requerimientos` y, opcionalmente, `contextoAdicional` para registrar evidencia de equipo, historial o desglose. El agente propone niveles y repartos, cita una fuente y justifica el trabajo incremental. Python verifica el catálogo, la cita y los topes. La API devuelve las listas `comunes` y `especificos` con `nombre`, `porcentaje`, `reparto` y `justificacion`. Los específicos pendientes quedan fuera de la respuesta. Consulta los modos y los DTO en la [guía de integración](INTEGRACION_FRONTEND.md#factores-comunes-y-específicos-f1f2).

Los coeficientes actuales se revisan con horas reales de proyectos comparables. Agrupar por tecnología, tipo de trabajo y criticidad, comparar estimación con horas efectivamente imputadas por equipo y ajustar solo cuando exista una muestra suficiente. Registrar también las exclusiones y avisos de tope para detectar factores que necesiten separar su alcance.

- Identificar multiplicadores de esfuerzo y trabajo de adaptación de componentes con los criterios de COCOMO II. [Manual de COCOMO II](https://info.usherbrooke.ca/llavoie/enseignement/References/CocomoII_Model_Manual.pdf)
- Validar supuestos, analogías, estimación paramétrica e históricos mediante métodos de estimación documentados. [Guía de estimación de GAO](https://www.gao.gov/products/gao-20-195g)
- Usar el tamaño funcional para normalizar históricos por alcance, con unidades comunes a los proyectos comparados. [Metodología COSMIC](https://cosmic-sizing.org/cosmic-sizing/intro/)
- Organizar los requisitos de rendimiento, seguridad y aceptación con un modelo de calidad del producto. [ISO/IEC 25010](https://www.iso.org/standard/78176.html)
