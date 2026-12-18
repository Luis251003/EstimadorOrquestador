"""Catálogos F1 y F2. Los porcentajes F2 son puntos de partida para calibración interna."""

MAXIMO_F1 = 5
NIVELES = ("No aplica", "Muy bajo", "Bajo", "Medio", "Alto", "Muy alto")

# Reparto provisional de Desarrollo e indicadores que justifican subir del mínimo orientativo.
INDICADORES_PROVISIONALES_F1 = {
    "documentacion": (90, ("manual de", "manuales", "guia operativa", "especificacion tecnica", "documentacion tecnica", "trazabilidad documental"), ("expediente de auditoria", "documentacion regulatoria")),
    "control_calidad": (75, ("criterios de aceptacion", "conciliacion", "validacion de saldos", "motor de reglas", "controles de auditoria"), ("puerta de control", "evidencias regulatorias")),
    "entrenamiento": (75, ("capacitacion", "manual de usuario", "formacion de usuarios"), ("talleres", "capacitacion de varios roles")),
    "calidad_desarrollo": (100, ("pruebas unitarias", "revision de codigo", "automatizacion de pruebas"), ("pruebas de contrato", "tolerancia a fallos")),
    "rendimiento": (25, ("latencia", "concurrencia", "tiempo de respuesta", "tiempo real"), ("pruebas de carga", "pruebas de estres", "transacciones por segundo")),
    "seguridad": (25, ("autenticacion", "control de acceso", "datos sensibles", "datos personales", "datos crediticios"), ("pruebas de seguridad", "evaluacion de seguridad", "fronteras de confianza")),
}

# Cada secuencia corresponde a los niveles 0 a 5, en orden.
COMUNES = (
    ("documentacion", "Documentación", "Sin actualización adicional | una nota técnica | un artefacto local | varias guías técnicas y revisión QA | documentación cruzada y trazabilidad | expediente de auditoría multicanal"),
    ("control_calidad", "Quality Control", "Revisión ya cubierta | checklist local | revisión de un flujo | trazabilidad de varios entregables | revisiones cruzadas de un proceso crítico | múltiples puertas de control y evidencias regulatorias"),
    ("entrenamiento", "Entrenamiento de usuario", "Flujo y roles intactos | aviso orientado | guía y demo para un perfil | talleres con escenarios | capacitación de varios roles o sedes | despliegue escalonado con prácticas y apoyo al aprendizaje"),
    ("calidad_desarrollo", "Developer Quality Assurance", "Aseguramiento técnico ya cubierto | revisión puntual de código | controles de un módulo | validaciones técnicas de varios módulos | contratos críticos, fallos y automatización | controles reforzados de varias plataformas"),
    ("rendimiento", "Pruebas de rendimiento", "Fuera de alcance o capacidad intacta confirmada | umbral puntual | carga típica de un flujo | carga y concurrencia de varios flujos | picos, estrés o lotes críticos | capacidad sistémica y resiliencia con varios ambientes"),
    ("seguridad", "Pruebas de seguridad (SSA)", "Fuera de alcance con superficie intacta confirmada | revisión puntual | verificación de un control | varios controles en un perímetro | datos sensibles o exposición nueva | evaluación integral de fronteras y evidencias de remediación"),
)

# Clave de evaluación, nombre del encargo, indicador y tasas de nivel 1 a 5.
ESPECIFICOS = (
    ("negocio", "Experiencia empresarial del equipo", "brecha demostrada de dominio bancario y reglas por validar", (0.5, 1, 2, 3, 4)),
    ("tecnologia", "Experiencia tecnológica del equipo / Nueva tecnología", "brecha de dominio demostrada, prototipos y componentes afectados", (0.5, 1, 2.5, 4, 6)),
    ("herramientas", "Herramientas utilizadas", "adaptar flujos y automatización de herramientas existentes", (0.5, 1, 1.5, 2.5, 4)),
    ("componentes", "Componentes reutilizables", "adaptación o compatibilidad de componentes reutilizados", (0.5, 1, 2, 3.5, 5)),
    ("casos", "Reutilización de casos de uso / escenarios de prueba", "casos reutilizados que requieren revalidación, datos o mapeos", (0.25, 0.5, 1, 2, 3)),
    ("dependencias", "Dependencias externas", "interfaces y terceros que exigen integración o reintentos adicionales", (0.5, 1.5, 2.5, 4, 6)),
    ("comunicacion", "Comunicación", "desalineación entre equipos que requiere aclaración técnica adicional", (0.25, 0.5, 1, 1.5, 2.5)),
    ("volatilidad", "Requisito volátil", "cambios documentados que provocan retrabajo de reglas o casos", (0.5, 1, 2, 3.5, 5)),
    ("migracion", "Migración", "fuentes, transformaciones, conciliación y reversibilidad adicionales", (1, 2, 4, 6, 8)),
    ("sme", "Disponibilidad de SME (Subject Matter Expert)", "restricción confirmada de especialistas y validación extra de supuestos", (0.25, 0.75, 1.5, 2.5, 4)),
    ("cliente", "Retraso en la respuesta del cliente", "retraso documentado que genera cambios verificables de artefactos", (0.25, 0.5, 1, 2, 3)),
    ("complejidad", "Requisito complejo", "prototipos, conciliación o validación extra fuera de la complejidad base", (0.5, 1, 2, 3, 4.5)),
    ("documentacion", "Disponibilidad de documentación", "faltantes confirmados que obligan a reconstruir conocimiento existente", (0.5, 1, 2, 3, 4)),
    ("volumen", "Gran volumen de datos", "volumen o crecimiento cuantificado que exige preparación o diseño extra", (0.5, 1.5, 3, 4.5, 6)),
    ("herramienta_especifica", "Presencia de herramienta específica", "incorporación obligatoria de herramienta especial, configuración y habilitación", (0.5, 1, 2, 3, 5)),
    ("usuarios", "Nivel de experiencia del usuario final", "brecha demostrada que requiere adaptación o validación de flujos", (0.25, 0.5, 1.5, 2.5, 4)),
    ("gobierno", "Documentos de Arquitectura y Gobierno de Datos", "inventarios, linaje o evidencias de gobierno adicionales al F1", (0.5, 1, 2.5, 4, 6)),
    ("datos_prueba", "Generación de data de prueba", "juegos extra, anonimización, casos frontera o generación multifuente", (0.5, 1, 2.5, 4, 6)),
    ("transferencia", "Transferencia al equipo ejecutor", "brecha de traspaso que exige ensayos, guías o validación de recepción", (0.25, 0.75, 1.5, 2.5, 4)),
    ("planificacion", "Soporte de Developer a Planificación", "análisis técnico adicional para dimensionar dependencias y preparar entregas", (0.25, 0.5, 1, 2, 3.5)),
)

# Conceptos que deben aparecer junto a la exclusión o cobertura acreditada.
CONCEPTOS_EXCLUSION = {
    "documentacion": ("document", "manual", "guia"), "control_calidad": ("quality control", "control de calidad", "revision de entregables"),
    "entrenamiento": ("entrenamiento", "capacitacion", "formacion", "roles intactos"),
    "calidad_desarrollo": ("developer qa", "developer quality assurance", "aseguramiento tecnico", "revision de codigo"),
    "rendimiento": ("rendimiento", "carga", "capacidad"), "seguridad": ("seguridad", "ssa", "superficie"),
    "negocio": ("negocio", "dominio bancario", "experiencia empresarial"), "tecnologia": ("tecnolog", "experiencia tecnica"),
    "herramientas": ("herramienta", "automatizacion existente"), "componentes": ("component", "reutiliza"),
    "casos": ("casos de uso", "escenarios de prueba", "suite"), "dependencias": ("dependencia", "proveedor", "tercero", "interfaz"),
    "comunicacion": ("comunicacion", "coordinacion", "desalineacion"), "volatilidad": ("volatil", "requisitos estables", "retrabajo"),
    "migracion": ("migracion", "traspaso de datos"), "sme": ("sme", "especialista"), "cliente": ("retraso", "respuesta del cliente"),
    "complejidad": ("complej", "prototipo", "validacion extra"), "volumen": ("volumen", "concurrencia", "lote"),
    "herramienta_especifica": ("herramienta especifica", "herramienta obligatoria"), "usuarios": ("usuario final", "experiencia de usuario"),
    "gobierno": ("gobierno de datos", "arquitectura", "linaje"), "datos_prueba": ("datos de prueba", "data de prueba", "anonimizacion"),
    "transferencia": ("transferencia", "traspaso", "equipo ejecutor"), "planificacion": ("planificacion", "desglose tecnico"),
}
