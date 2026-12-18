import pytest
from pathlib import Path
from fastapi.testclient import TestClient
from app.main import app
from app.schemas import ComponenteExtraido, ResultadoAnalisisDocumento

client = TestClient(app)

def test_health():
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"

def test_analisis_documento_texto(tmp_path):
    # Crear archivo de prueba con texto representativo de requerimientos
    archivo_prueba = tmp_path / "especificacion_bancaria.txt"
    archivo_prueba.write_text(
        "# Sistema de Pagos y Compensación\n\n"
        "## Módulo 1: Consulta de Saldos\n"
        "Caso de Uso: CU-001 Consulta Saldo AS400 en RPG\n"
        "Requiere conexión directa con bus MQ del AS400.\n\n"
        "## Módulo 2: Autorización de Transferencias\n"
        "Microservicio en Java Spring Boot con validación de tokens OAuth2.\n",
        encoding="utf-8"
    )

    with open(archivo_prueba, "rb") as f:
        res = client.post(
            "/api/documentos/analizar",
            files={"file": ("especificacion_bancaria.txt", f, "text/plain")}
        )

    assert res.status_code == 200
    data = res.json()
    resultado = ResultadoAnalisisDocumento.model_validate(data)
    assert len(resultado.componentes) >= 1
    assert any("AS400" in c.plataforma_lenguaje or "RPG" in c.plataforma_lenguaje or "Java" in c.plataforma_lenguaje for c in resultado.componentes)

def test_aprobacion_humana():
    comp = ComponenteExtraido(
        id="COMP-001",
        nombre="Módulo de Autorización de Pagos",
        tipo="Caso de Uso",
        descripcion="Valida el pago en el core bancario.",
        plataforma_lenguaje="RPG en AS400",
        complejidad_sugerida="Alta",
        factores_riesgo=["Latencia en MQ"],
        pagina_origen=1,
        fuente_extracto="CU-001 Consulta Saldo AS400",
        sugerido_por_ia=True,
        aprobado_humano=False
    )

    payload = {
        "archivo_nombre": "especificacion_bancaria.txt",
        "componentes": [comp.model_dump()],
        "analista": "Analista Senior TCS",
        "observaciones": "Revisado y conforme"
    }

    res = client.post("/api/documentos/aprobar", json=payload)
    assert res.status_code == 200
    assert res.json()["status"] == "aprobado"
    assert res.json()["componentes"][0]["aprobado_humano"] is True
