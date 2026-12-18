"""Vista provisional y métricas exclusivas de consola."""
import os
import sys
from app.Agents.agente_estimacion import generar

def habilitado():
    return os.getenv('OLLAMA_STREAMING', '1').strip().casefold() not in ('0', 'false', 'no', 'off')


def mostrar_rendimiento(respuesta):
    """Velocidad de salida según las métricas de Ollama, sin contar carga ni prompt."""
    tokens = getattr(respuesta, 'eval_count', None)
    duracion = getattr(respuesta, 'eval_duration', None)
    if tokens is None or duracion is None or tokens < 0 or duracion <= 0:
        print('Rendimiento: tokens/s no disponible (Ollama no informó métricas válidas).', flush=True)
        return
    segundos = duracion / 1_000_000_000
    print(f'Rendimiento: {tokens / segundos:.2f} tokens/s | '
          f'{tokens} tokens generados en {segundos:.2f} s de generación.', flush=True)

    def numero(campo):
        valor = getattr(respuesta, campo, None)
        return f'{valor / 1_000_000_000:.2f} s' if valor is not None else 'no disponible'
    entrada = getattr(respuesta, 'prompt_eval_count', None)
    lectura = getattr(respuesta, 'prompt_eval_duration', None)
    tasa = f'{entrada / (lectura / 1_000_000_000):.2f} tokens/s' if entrada is not None and lectura and lectura > 0 else 'no disponible'
    print(f'Ollama: total {numero("total_duration")} | carga {numero("load_duration")} | '
          f'entrada {entrada if entrada is not None else "no disponible"} tokens | lectura {tasa}.', flush=True)


def generar_en_terminal(entrada, reglas):
    """Conecta eventos del agente con la vista sin invertir la dependencia."""
    en_vivo = habilitado()
    def escribir(fragmento):
        sys.stdout.write(fragmento)
        sys.stdout.flush()
    def terminado(respuesta):
        if en_vivo:
            print('\n--- Recepción completa. Validando el bloque antes de guardarlo... ---', flush=True)
        mostrar_rendimiento(respuesta)
    if en_vivo:
        print('\n--- Vista en vivo: JSON provisional, todavía sin validar ni guardar ---', flush=True)
    try:
        return generar(entrada, reglas, al_fragmento=escribir if en_vivo else None, al_respuesta=terminado)
    except BaseException:
        if en_vivo:
            print('\n--- Recepción interrumpida: los fragmentos no se guardaron como resultado ---', flush=True)
        raise
