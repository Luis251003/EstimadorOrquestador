"""Captura y presentación; no contiene reglas de negocio."""
import textwrap
from app.Schemas.esquema_estimacion import Entrada

SECCIONES = {'nombre': '1.1 Información general', 'alcance': '1.2 Alcance',
    'funcionales': '1.3 Requerimientos', 'lenguajes': '1.4 Tecnologías',
    'integraciones': '1.5 Consideraciones adicionales'}

def capturar():
    datos = {}
    print('A1 — Análisis del proyecto\n(*) Obligatorio. Enter omite un campo opcional.')
    print('Para texto de varias líneas escribe << y termina con una línea .fin.')
    for nombre, campo in Entrada.model_fields.items():
        if nombre in SECCIONES: print('\n' + SECCIONES[nombre])
        while True:
            valor = input(f'{campo.alias}{" (*)" if campo.is_required() else " (opcional)"}: ').strip()
            if valor == '<<':
                lineas = []
                while True:
                    linea = input()
                    if linea.strip() == '.fin': break
                    lineas.append(linea)
                valor = '\n'.join(lineas).strip()
            if campo.is_required() and not valor:
                print('Este campo es obligatorio.'); continue
            datos[nombre] = valor
            break
    return Entrada.model_validate(datos)


def mostrar(resultado, avisos):
    print('\n2. Resultado de salida — Análisis generado por IA')
    claves = ['Código de requerimiento', 'Nombre', 'Descripción', 'Complejidad de código',
        'Complejidad del requerimiento', 'Usabilidad', 'Tamaño', 'Tamaño total', 'Esfuerzo programado (horas)']
    anchos = [8, 18, 32, 11, 11, 10, 6, 12, 12]
    def fila(valores):
        bloques = [textwrap.wrap(str(v), width=a, replace_whitespace=True) or [''] for v, a in zip(valores, anchos)]
        for n in range(max(map(len, bloques))):
            print(' | '.join((b[n] if n < len(b) else '').ljust(a) for b, a in zip(bloques, anchos)))
    fila(['Código', 'Nombre', 'Descripción', 'Complejidad código', 'Complejidad req.', 'Usabilidad', 'Tamaño', 'Tamaño total', 'Esfuerzo (h)'])
    separador = '-+-'.join('-' * a for a in anchos)
    print(separador)
    for req in resultado['Requerimientos']:
        valores = [req[k] for k in claves]
        valores[-1] = 'Pendiente' if valores[-1] is None else f'{valores[-1]:.2f}'
        fila(valores)
        print(separador)
    print('\n2.2 Resumen del análisis')
    for clave, valor in resultado['Resumen del análisis'].items():
        if valor is None: valor = 'Pendiente'
        elif isinstance(valor, float): valor = f'{valor:.2f} horas'
        print(f'{clave}: {valor}')
    print('\nClasificaciones de IA pendientes de revisión. Usabilidad = frecuencia de uso.')
    print('Tamaño total por requerimiento = usabilidad × tamaño. Esfuerzo = tamaño total ÷ productividad.')
    print('Tamaño total del resumen = suma de los tamaños totales de los requerimientos.')
    for aviso in avisos: print('Aviso:', aviso)
