# Orquestador de IA

A1 analiza proyectos y estima tamaños y esfuerzo. La lógica reutilizable está en
`app/`, el adaptador de consola en `terminal/` y los ejemplos en `ejemplos/`.

- [Uso e instalación](docs/USO.md)
- [Arquitectura y mapa de módulos](docs/ARQUITECTURA.md)
- [Integración con el frontend](docs/INTEGRACION_FRONTEND.md)
- [Metodología y matrices de los factores F1 y F2](docs/FACTORES_F1_F2.md)

```powershell
.\.venv\Scripts\python.exe main.py
```

También se puede ejecutar `python -m terminal`. Para la API se conserva
`python -m uvicorn app.api:app --host 127.0.0.1 --port 8002`.
