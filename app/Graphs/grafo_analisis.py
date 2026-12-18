from typing import TypedDict
from langgraph.graph import StateGraph, START, END
from app.Schemas.esquema_analisis import EntradaAnalisis, FichaProyecto, BLOQUES, ficha_vacia

class EstadoGrafo(TypedDict, total=False):
    proyecto: dict
    ficha_previa: dict | None
    ficha: dict
    estado: str
    bloques_completados: list[str]

def crear_grafo_analisis(agente):
    grafo = StateGraph(EstadoGrafo)
    def nodo(nombre):
        def analizar(estado):
            completados = estado.get('bloques_completados', [])
            if nombre in completados: return {}
            entrada = EntradaAnalisis(proyecto=estado['proyecto'], ficha_previa=estado.get('ficha_previa'))
            ficha = FichaProyecto.model_validate(estado['ficha']) if estado.get('ficha') else ficha_vacia()
            ficha = agente.ejecutar_bloque(entrada, nombre, ficha)
            nuevos = [*completados, nombre]
            if len(nuevos) == len(BLOQUES):
                ficha = agente.finalizar(ficha, entrada)
            return {'ficha': ficha.model_dump(), 'bloques_completados': nuevos,
                    'estado': 'generado' if len(nuevos) == len(BLOQUES) else 'parcial'}
        return analizar
    anterior = START
    for nombre, _ in BLOQUES:
        grafo.add_node(nombre, nodo(nombre))
        grafo.add_edge(anterior, nombre)
        anterior = nombre
    grafo.add_edge(anterior, END)
    return grafo.compile()
