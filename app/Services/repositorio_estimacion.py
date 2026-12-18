"""Persistencia de análisis de estimación; conserva la base y el esquema existentes."""
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4
from app.Config.rutas import SALIDAS_ESTIMACION
from app.Schemas.esquema_estimacion import EntradaGuardada


class RepositorioEstimacion:
    def __init__(self, directorio=None):
        self.archivo = (Path(directorio) if directorio else SALIDAS_ESTIMACION) / 'a1_analisis.sqlite3'

    @contextmanager
    def conectar(self):
        self.archivo.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.archivo)
        db.row_factory = sqlite3.Row
        try:
            with db:
                db.execute('CREATE TABLE IF NOT EXISTS analisis (id TEXT PRIMARY KEY, entrada TEXT NOT NULL, reglas TEXT NOT NULL, generacion TEXT, salida TEXT, avisos TEXT)')
                yield db
        finally:
            db.close()

    def crear(self, entrada, reglas):
        identificador = str(uuid4())
        with self.conectar() as db:
            db.execute('INSERT INTO analisis(id, entrada, reglas) VALUES (?, ?, ?)',
                (identificador, entrada.model_dump_json(by_alias=True), reglas.model_dump_json()))
        return identificador

    def leer(self, identificador):
        if not self.archivo.exists():
            raise KeyError('No hay análisis guardados en el formato nuevo.')
        with self.conectar() as db:
            fila = db.execute('SELECT * FROM analisis WHERE id=?', (str(identificador),)).fetchone()
        if fila is None:
            raise KeyError('ID de análisis no encontrado.')
        return dict(fila)

    def guardar_generacion(self, identificador, generacion):
        with self.conectar() as db:
            db.execute('UPDATE analisis SET generacion=? WHERE id=?',
                (generacion.model_dump_json(), str(identificador)))

    def guardar_resultado(self, identificador, resultado, avisos, *, reglas=None):
        salida = json.dumps(resultado, ensure_ascii=False, allow_nan=False)
        alertas = json.dumps(avisos, ensure_ascii=False)
        with self.conectar() as db:
            if reglas is None:
                db.execute('UPDATE analisis SET salida=?, avisos=? WHERE id=?',
                           (salida, alertas, str(identificador)))
            else:
                db.execute('UPDATE analisis SET salida=?, avisos=?, reglas=? WHERE id=?',
                           (salida, alertas, reglas.model_dump_json(), str(identificador)))

    def listar(self):
        if not self.archivo.exists():
            return []
        with self.conectar() as db:
            filas = db.execute('SELECT id, entrada, salida FROM analisis ORDER BY rowid DESC').fetchall()
        return [{'id': f['id'], 'nombre': EntradaGuardada.model_validate_json(f['entrada']).nombre,
                 'estado': 'completo' if f['salida'] is not None else 'pendiente'} for f in filas]
