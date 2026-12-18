"""Comandos y coordinación de la ejecución manual de A1."""
import argparse
import json
from pathlib import Path
from app.Config.reglas_estimacion import cargar_reglas
from app.Schemas.esquema_estimacion import Entrada
from app.Services.servicio_estimacion import ServicioEstimacion
from terminal.consola import capturar, mostrar
from terminal.streaming import generar_en_terminal


def main(argv=None, *, servicio=None):
    parser = argparse.ArgumentParser(description='A1 — Análisis del proyecto según el PDF, por terminal')
    fuente = parser.add_mutually_exclusive_group()
    fuente.add_argument('--entrada', type=Path, help='JSON con los 16 campos de entrada del PDF (5 obligatorios)')
    fuente.add_argument('--reanudar', metavar='ID', help='Recuperar o reintentar un análisis guardado')
    fuente.add_argument('--listar', action='store_true', help='Mostrar los ID de los análisis guardados')
    parser.add_argument('--salida', type=Path, help='Exportar tabla y resumen en JSON')
    parser.add_argument('--reglas', type=Path, help='Tabla de tamaños, productividad y escala de frecuencia en JSON')
    args = parser.parse_args(argv)
    if args.reglas and (args.reanudar or args.listar):
        parser.error('--reglas solo se usa al crear un análisis; al reanudar se conserva su configuración guardada.')
    servicio = servicio if servicio is not None else ServicioEstimacion(proveedor=generar_en_terminal)
    try:
        if args.listar:
            filas = servicio.repo.listar()
            if not filas: print('No hay análisis guardados en el formato nuevo.')
            for fila in filas:
                print(f'{fila["id"]} | {fila["nombre"]} | {fila["estado"]}')
            return 0
        if args.reanudar:
            identificador = args.reanudar
        else:
            reglas = cargar_reglas(args.reglas)
            entrada = Entrada.model_validate_json(args.entrada.read_text(encoding='utf-8-sig')) if args.entrada else capturar()
            print('Analizando con IA. Se guardará la entrada antes de llamar a Ollama.', flush=True)
            identificador = servicio.crear(entrada, reglas)
            print(f'ID del análisis guardado: {identificador}', flush=True)
            print(f'Para recuperarlo o reintentar: main.py --reanudar {identificador}', flush=True)
        resultado, avisos = servicio.completar(identificador)
        mostrar(resultado, avisos)
        resultado_json = json.dumps(resultado, ensure_ascii=False, indent=2, allow_nan=False)
        print('\nJSON final de estimación A1\n' + resultado_json)
        if args.salida:
            args.salida.parent.mkdir(parents=True, exist_ok=True)
            args.salida.write_text(resultado_json, encoding='utf-8')
            print('Resultado exportado:', args.salida.resolve())
        return 0
    except (EOFError, KeyboardInterrupt):
        print('\nEjecución interrumpida. Si se mostró un ID, la entrada sigue guardada.'); return 130
    except Exception as error:
        print(f'No se completó la operación: {error}')
        print('Si se mostró un ID, reintenta con --reanudar ID; consulta --listar para encontrarlo.'); return 1
