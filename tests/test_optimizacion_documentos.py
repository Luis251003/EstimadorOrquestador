from concurrent.futures import ThreadPoolExecutor
import unittest
from unittest.mock import patch

from app.Services import cliente_ollama
from app.Services.preparacion_documentos import preparar_documento


class PreparacionDocumentoTest(unittest.TestCase):
    def test_retira_ruido_y_mantiene_titulo_tabla_y_contenido(self):
        paginas = [
            {'pagina': 1, 'contenido': (
                'Sistema de ventas\n\nAviso de confidencialidad\n'
                'Este documento es confidencial y se distribuye internamente.\nPágina 1 de 4'
            )},
            {'pagina': 2, 'contenido': 'Índice de contenidos\nAlcance ........ 3\nCálculo mensual ........ 4'},
            {'pagina': 3, 'contenido': (
                '## 1. Control de versiones\n'
                '| Versión | Fecha | Autor |\n| --- | --- | --- |\n| 1.0 | 2026-01-01 | Equipo |\n'
                'Excluir exportación a Excel.\n'
                '| Estado | Acción |\n| --- | --- |\n| Pendiente | Revisar |\n'
                'El sistema incluye documentos confidenciales.'
            )},
            {'pagina': 4, 'contenido': 'Control de cambios\nEl usuario puede revertir el último movimiento.'},
        ]
        texto = preparar_documento(paginas)
        for dato in ('Sistema de ventas', 'Excluir exportación a Excel.', '| Pendiente | Revisar |',
                     'El sistema incluye documentos confidenciales.', 'Control de cambios',
                     'El usuario puede revertir el último movimiento.'):
            self.assertIn(dato, texto)
        for ruido in ('--- PÁGINA 2 ---', 'Índice de contenidos', 'Página 1 de 4',
                      'Aviso de confidencialidad', 'Control de versiones', '| 1.0'):
            self.assertNotIn(ruido, texto)

    def test_retira_citas_y_conserva_la_tabla_siguiente(self):
        texto = preparar_documento([{'pagina': 4, 'contenido': (
            'Referencias\n\nBiblioteca. Recuperado el 4 de abril de https://example.com/doc\n\n'
            '| Módulo | Responsabilidad |\n| --- | --- |\n| análisis | calcular ventas |'
        )}])
        self.assertNotIn('example.com', texto)
        self.assertIn('| análisis | calcular ventas |', texto)

    def test_filtra_antes_del_limite_y_restaura_la_fuente_si_solo_hay_metadatos(self):
        indice = {'pagina': 1, 'contenido': 'Índice\n' + 'Tema ........ 2\n' * 100}
        tecnica = {'pagina': 2, 'contenido': 'Calcular ventas y conservar el CSV.'}
        self.assertIn(tecnica['contenido'], preparar_documento([indice, tecnica], limite=100))
        self.assertIn('Tema ........ 2', preparar_documento([indice]))


class ClienteCompartidoTest(unittest.TestCase):
    def test_comparte_una_instancia_entre_hilos_y_registra_su_cierre(self):
        with (
            patch.object(cliente_ollama, '_cliente', None),
            patch.object(cliente_ollama, 'Client') as constructor,
            patch.object(cliente_ollama, 'register') as registrar,
            ThreadPoolExecutor(max_workers=4) as ejecutor,
        ):
            clientes = list(ejecutor.map(lambda _: cliente_ollama.obtener_cliente_ollama(), range(8)))
            constructor.assert_called_once()
            self.assertTrue(all(cliente is constructor.return_value for cliente in clientes))
            registrar.assert_called_once_with(constructor.return_value.close)
            constructor.return_value.close.assert_not_called()
