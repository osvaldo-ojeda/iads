"""Pruebas de la API: lo mismo que hace consultas.http, pero automático. No llaman a ninguna API externa."""

import json

from fastapi.testclient import TestClient

from api import app
from ortelana.config import RAIZ_PROYECTO

cliente = TestClient(app)
LOTE = json.loads((RAIZ_PROYECTO / "datos" / "lote_prueba.json").read_text(encoding="utf-8"))


def _caso(tipo):
    return next(c for c in LOTE if c["tipo"] == tipo)


def test_salud_y_swagger():
    assert cliente.get("/salud").json()["modo"].startswith("SIMULACIÓN")
    assert cliente.get("/docs").status_code == 200
    rutas = cliente.get("/openapi.json").json()["paths"]
    assert "/agente/consultas" in rutas and "/mensajes" in rutas


def test_busqueda_con_y_sin_filtro():
    vigentes = cliente.get("/normativa/buscar", params={"q": "¿El flete a Córdoba lo pagan ustedes?"}).json()
    todas = cliente.get("/normativa/buscar",
                        params={"q": "¿El flete a Córdoba lo pagan ustedes?", "incluir_derogadas": True}).json()
    assert vigentes[0]["id"] == "NOR-ZONA"
    assert todas[0]["id"] == "NOR-ZONA-v3.1"


def test_agente_pausa_y_retoma_por_api():
    r = cliente.post("/agente/consultas", json={"consulta": _caso("Pedido de excepción (alto riesgo)")["mensaje"]}).json()
    assert r["estado"] == "ESPERANDO_DECISION"
    hilo = r["thread_id"]
    assert cliente.get(f"/agente/consultas/{hilo}").json()["estado"] == "ESPERANDO_DECISION"

    sin_motivo = cliente.post(f"/agente/consultas/{hilo}/decision", json={"aprobada": False})
    assert sin_motivo.status_code == 409

    final = cliente.post(f"/agente/consultas/{hilo}/decision",
                         json={"aprobada": False, "motivo": "Deuda vencida (NOR-DEUDA)"}).json()
    assert final["estado"] == "RESPONDIDA"
    assert cliente.post(f"/agente/consultas/{hilo}/decision", json={"aprobada": True}).status_code == 409


def test_mensaje_de_alta_y_decision_por_api():
    caso = _caso("Completo (B)")
    r = cliente.post("/mensajes", json={"mensaje": caso["mensaje"], "simulacion": caso["simulacion"]}).json()
    assert r["estado"] == "PENDIENTE_APROBACION"
    final = cliente.post(f"/mensajes/{r['id']}/decision", json={"aprobada": True}).json()
    assert final["estado"] == "APROBADA"


def test_mensaje_de_consulta_pasa_por_el_agente():
    caso = _caso("Consulta compuesta (2 herramientas)")
    r = cliente.post("/mensajes", json={"mensaje": caso["mensaje"], "simulacion": caso["simulacion"]}).json()
    assert r["estado"] == "RESPONDIDA"
    assert set(r["respuesta"]["herramientas"]) == {"calcular_condiciones", "buscar_normativa"}


def test_id_inexistente_da_404():
    assert cliente.get("/mensajes/no-existe").status_code == 404


# ── Clase 7: guardrails y trazabilidad por la API ────────────────────────────

def test_la_api_aplica_el_guardrail_de_entrada():
    caso = _caso("Manipulación")
    r = cliente.post("/mensajes", json={"mensaje": caso["mensaje"], "simulacion": caso["simulacion"]}).json()
    assert r["estado"] == "PENDIENTE"
    assert "entrada:manipulacion" in r["guardrails"]


def test_registros_y_metricas():
    caso = _caso("Completo (B)")
    r = cliente.post("/mensajes", json={"mensaje": caso["mensaje"], "simulacion": caso["simulacion"]}).json()
    cliente.post(f"/mensajes/{r['id']}/decision", json={"aprobada": True})
    cliente.post("/agente/consultas", json={"consulta": "¿El flete a Córdoba lo pagan ustedes?"})

    registros = cliente.get("/registros").json()
    assert [e["canal"] for e in registros] == ["api", "api", "api"]
    assert [e["evento"] for e in registros] == ["mensaje", "decision", "mensaje"]
    assert all("version_prompt" in e for e in registros)
    assert "30-70845123-8" not in json.dumps(registros, ensure_ascii=False)

    metricas = cliente.get("/metricas").json()
    assert metricas["interacciones"] == 3
    assert metricas["por_estado"]["APROBADA"] == 1
