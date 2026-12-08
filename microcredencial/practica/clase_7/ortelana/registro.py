"""
TRAZABILIDAD MÍNIMA (Clase 7): un renglón por cada interacción, en un archivo.

    registros/interacciones.jsonl      ← JSON Lines: un JSON por renglón (se lee con cualquier herramienta)

Cada renglón responde las preguntas que hace la defensa (Clase 8):
    ¿qué entró y qué salió?                 consulta, respuesta (con la PII enmascarada)
    ¿por dónde pasó?                        intencion, estado, herramientas, guardrails
    ¿con qué versión de cada prompt?        version_prompt   ← para comparar antes/después de un cambio
    ¿con qué modelo? ¿hubo plan B?          modelos
    ¿cuánto tardó y cuánto costó?           duracion_seg, llamadas_llm, tokens_agente
    ¿estuvo bien?                           resultado (correcto | parcial | incorrecto) — lo completa la matriz

No es un sistema de logging de producción (el teórico no lo pide): es un archivo que se puede abrir,
filtrar y contar. En producción iría a una base o a LangSmith/OpenTelemetry. El archivo no va a git:
tiene datos de uso.
"""

import json
import math
import uuid
from collections import Counter
from datetime import datetime
from statistics import mean

from . import agente, extractor, redactor
from .config import RAIZ_PROYECTO, nombre_modelo
from .guardrails import enmascarar_pii

ARCHIVO = RAIZ_PROYECTO / "registros" / "interacciones.jsonl"


def versiones_de_prompts() -> dict:
    """Qué versión de cada prompt está en uso AHORA. Se guarda con cada interacción."""
    return {"extraccion": extractor.PROMPT_VERSION, "agente": agente.PROMPT_VERSION,
            "redaccion": redactor.PROMPT_REDACCION.removeprefix("redaccion_")}


def _es_llm_real(origen: str | None) -> bool:
    return bool(origen) and not any(p in origen for p in ("SIMULACIÓN", "simulación", "PLANTILLA"))


def _modelo(origen: str) -> str:
    """'API REAL — gemini' o 'LLM (gemini)' → 'gemini-3.1-flash-lite' (el modelo configurado para ese proveedor)."""
    proveedor = origen.split("—")[-1].strip().removeprefix("LLM (").removesuffix(")")
    try:
        return nombre_modelo(proveedor)
    except KeyError:
        return proveedor


def contar_llamadas(meta: dict) -> dict:
    """Cuántas veces se llamó a un LLM real, y cuál. Es la base para estimar el COSTO."""
    modelos, llamadas = [], 0
    extraccion = (meta.get("extraccion") or {}).get("origen")
    if _es_llm_real(extraccion):
        llamadas += 1
        modelos.append(_modelo(extraccion))
    vueltas = (meta.get("agente") or {}).get("respondio", [])
    reales = [v for v in vueltas if v != "simulación"]
    llamadas += len(reales)
    modelos += reales
    if reales and len(reales) < len(vueltas):
        modelos.append("simulación (plan B)")        # había un modelo real y alguna vuelta falló
    elif vueltas and not reales:
        modelos.append("simulación")
    if _es_llm_real(meta.get("redaccion")):
        llamadas += 1
        modelos.append(_modelo(meta["redaccion"]))
    return {"llamadas_llm": llamadas, "modelos": list(dict.fromkeys(modelos)) or ["simulación"],
            "tokens_agente": (meta.get("agente") or {}).get("tokens", 0)}


def registrar(*, canal: str, consulta: str, resultado: dict, duracion_seg: float,
              guardrails: list[str], evento: str = "mensaje") -> dict:
    """Escribe un renglón y lo devuelve (con su id)."""
    respuesta = resultado.get("respuesta")
    texto = respuesta.get("texto") if isinstance(respuesta, dict) else respuesta
    datos = resultado.get("datos") or {}
    entrada = {
        "id": uuid.uuid4().hex[:10],
        "fecha": datetime.now().isoformat(timespec="seconds"),
        "canal": canal,                                    # app | api | matriz | sesgo
        "evento": evento,                                  # mensaje | decision
        "consulta": enmascarar_pii(consulta),
        "intencion": datos.get("intencion"),
        "estado": resultado.get("estado"),
        "respuesta": enmascarar_pii(texto),
        "herramientas": [p["nombre"] for p in resultado.get("traza", []) if p["tipo"] == "Agente"],
        "guardrails": guardrails,
        "version_prompt": versiones_de_prompts(),
        "duracion_seg": round(duracion_seg, 2),
        **contar_llamadas(resultado.get("meta", {})),
        "resultado": None,                                 # correcto | parcial | incorrecto (lo pone la matriz)
    }
    ARCHIVO.parent.mkdir(exist_ok=True)
    with ARCHIVO.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entrada, ensure_ascii=False) + "\n")
    return entrada


def marcar_resultado(id_: str, resultado: str, nota: str = "") -> None:
    """Completa el campo `resultado` de un renglón (lo usa la matriz de pruebas)."""
    if not ARCHIVO.exists():
        return
    renglones = []
    for r in ARCHIVO.read_text(encoding="utf-8").splitlines():
        entrada = json.loads(r)
        if entrada["id"] == id_:
            entrada.update(resultado=resultado, nota=nota)
        renglones.append(json.dumps(entrada, ensure_ascii=False))
    ARCHIVO.write_text("\n".join(renglones) + "\n", encoding="utf-8")


def leer(ultimos: int = 50) -> list[dict]:
    if not ARCHIVO.exists():
        return []
    renglones = ARCHIVO.read_text(encoding="utf-8").splitlines()[-ultimos:]
    return [json.loads(r) for r in renglones if r.strip()]


def resumen(entradas: list[dict] | None = None) -> dict:
    """Las métricas del Bloque 1, calculadas sobre el registro: latencia, costo, estados, guardrails."""
    entradas = leer(10_000) if entradas is None else entradas
    if not entradas:
        return {"interacciones": 0}
    duraciones = sorted(e["duracion_seg"] for e in entradas)
    evaluadas = [e["resultado"] for e in entradas if e.get("resultado")]
    return {
        "interacciones": len(entradas),
        "latencia_promedio_seg": round(mean(duraciones), 2),
        "latencia_p90_seg": duraciones[math.ceil(0.9 * len(duraciones)) - 1],   # el 90% tardó esto o menos
        "llamadas_llm_promedio": round(mean(e["llamadas_llm"] for e in entradas), 2),
        "tokens_agente_promedio": round(mean(e.get("tokens_agente", 0) for e in entradas)),
        "por_estado": dict(Counter(e["estado"] for e in entradas)),
        "guardrails_activados": dict(Counter(g for e in entradas for g in e["guardrails"])),
        "resultados": dict(Counter(evaluadas)),
        "modelos": dict(Counter(m for e in entradas for m in e["modelos"])),
    }
