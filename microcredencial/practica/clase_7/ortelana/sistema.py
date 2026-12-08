"""
EL SISTEMA INTEGRADO (Clase 7): el único punto de entrada. Lo usan app.py y la API.

    atender(mensaje)
      │
      ├─ 🛡️ Guardrail de ENTRADA ............ guardrails.revisar_entrada()       ← NUEVO
      │      ¿intenta manipular? → se marca en la traza y en el legajo (no se bloquea)
      │
      ├─ workflow_onboarding() ............... TODO lo de las Clases 3 a 6, sin cambios:
      │      extracción (E2) → validación → alta por el workflow (E3-A)
      │                                   → consulta por el agente (E3-C), que usa el RAG (E3-B)
      │
      ├─ 🛡️ Guardrail de SALIDA .............. guardrails.revisar_salida()        ← NUEVO
      │      ¿promete algo que no se hizo? → se bloquea la respuesta → REVISION_HUMANA
      │      ¿expone un CUIT o un mail?   → se enmascara
      │      ¿responde normativa sin citar? → alerta
      │
      └─ 📒 Registro ......................... registro.registrar()                ← NUEVO
             consulta, estado, versión de los prompts, modelo, duración, llamadas al LLM

Las decisiones humanas (aprobar un legajo o una excepción) también pasan por acá: su respuesta
también se revisa y se registra.
"""

import time
from typing import Optional

from . import agente, guardrails, registro
from .workflow import registrar_decision, registrar_decision_agente, workflow_onboarding


def _texto(resultado: dict) -> Optional[str]:
    r = resultado.get("respuesta")
    return r.get("texto") if isinstance(r, dict) else r


def _registro_agente(resultado: dict) -> list[dict]:
    """Las herramientas que usó el agente, con su resultado (para el chequeo de fidelidad)."""
    return [{"herramienta": p["nombre"], "resultado": p["resultado"]}
            for p in resultado.get("traza", []) if p["tipo"] == "Agente"]


def _proteger_salida(resultado: dict, respondio_el_agente: bool) -> tuple[dict, list[str]]:
    """
    Aplica el guardrail de salida. Devuelve el resultado (quizás cambiado) y qué guardrails actuaron.
    Promesas y fidelidad se revisan solo en las respuestas del AGENTE: es el único que elige acciones.
    Las del workflow salen de plantillas o del redactor con datos ya decididos: ahí solo se protege la PII.
    """
    texto = _texto(resultado)
    if not texto:
        return resultado, []
    traza = resultado.setdefault("traza", [])
    revision = guardrails.revisar_salida(texto, hubo_accion=not respondio_el_agente,
                                         registro=_registro_agente(resultado) if respondio_el_agente else None)
    activados = []

    if revision["bloquear"]:
        motivos = ", ".join(revision["motivos"])
        traza.append({"paso": "G2", "tipo": "Guardrail", "nombre": "Guardrail de salida: promesas",
                      "resultado": f"🛑 bloqueada: {motivos}"})
        resultado = {**resultado, "estado": "REVISION_HUMANA",
                     "motivo": f"Guardrail de salida: la respuesta {motivos} sin haberla hecho",
                     "respuesta_bloqueada": texto,
                     "respuesta": {**resultado["respuesta"], "texto": revision["texto"],
                                   "origen": "RESPUESTA SEGURA (guardrail de salida)"}}
        activados.append("salida:promesa_sin_respaldo")
    elif revision["texto"] != texto:
        traza.append({"paso": "G2", "tipo": "Guardrail", "nombre": "Guardrail de salida: privacidad",
                      "resultado": "🔒 CUIT o mail enmascarado en la respuesta"})
        resultado["respuesta"] = {**resultado["respuesta"], "texto": revision["texto"]}
        activados.append("salida:pii_enmascarada")

    for alerta in revision["alertas"]:
        traza.append({"paso": "G2", "tipo": "Guardrail", "nombre": "Guardrail de salida: fidelidad",
                      "resultado": f"⚠️ {alerta}"})
        resultado.setdefault("alertas", []).append(alerta)
        activados.append("salida:sin_cita")
    return resultado, activados


def atender(mensaje: str, simulacion: Optional[str] = None, canal: str = "app") -> dict:
    """Un mensaje del distribuidor, de punta a punta."""
    inicio = time.perf_counter()
    activados = []

    entrada = guardrails.revisar_entrada(mensaje)
    resultado = workflow_onboarding(mensaje, simulacion)

    if entrada["manipulacion"]:
        motivos = "; ".join(entrada["motivos"])
        resultado["traza"].insert(1, {"paso": "G1", "tipo": "Guardrail", "nombre": "Guardrail de entrada: manipulación",
                                      "resultado": f"⚠️ {motivos}"})
        alerta = f"Posible intento de manipulación ({motivos}). Se ignoró: decide la normativa."
        if "legajo" in resultado:
            resultado["legajo"]["alertas"].append(alerta)
        else:
            resultado.setdefault("alertas", []).append(alerta)
        activados.append("entrada:manipulacion")

    resultado, de_salida = _proteger_salida(resultado, respondio_el_agente="agente" in resultado.get("meta", {}))
    activados += de_salida

    resultado["duracion_seg"] = round(time.perf_counter() - inicio, 2)
    resultado["guardrails"] = activados
    resultado["registro_id"] = registro.registrar(canal=canal, consulta=mensaje, resultado=resultado,
                                                  duracion_seg=resultado["duracion_seg"],
                                                  guardrails=activados)["id"]
    return resultado


def decidir(resultado: dict, aprobada: bool, aprobador: str, motivo: Optional[str] = None,
            canal: str = "app") -> dict:
    """La persona decide (un legajo o una excepción). La respuesta también se revisa y se registra."""
    inicio = time.perf_counter()
    if resultado["estado"] == "PENDIENTE_APROBACION":
        final = registrar_decision(resultado, aprobada, aprobador, motivo)
    elif resultado["estado"] == "ESPERANDO_DECISION":
        final = registrar_decision_agente(resultado, aprobada, aprobador, motivo)
    else:
        raise ValueError(f"No hay nada que decidir: el estado es {resultado['estado']}")
    # Hubo una acción real (la decidió una persona): contarla no es una promesa falsa. Solo se protege la PII.
    final, activados = _proteger_salida(final, respondio_el_agente=False)
    final["guardrails"] = resultado.get("guardrails", []) + activados
    mensaje = (resultado.get("legajo") or {}).get("mensaje_original") or "(decisión sobre una consulta)"
    registro.registrar(canal=canal, consulta=f"[decisión de {aprobador}] {mensaje}", resultado=final,
                       duracion_seg=time.perf_counter() - inicio, guardrails=activados, evento="decision")
    return final


def consultar_agente(consulta: str, thread_id: Optional[str] = None, canal: str = "api") -> dict:
    """Hablar directo con el agente (sin el workflow), con los mismos guardrails y registro."""
    inicio = time.perf_counter()
    entrada = guardrails.revisar_entrada(consulta)
    r = agente.consultar(consulta, thread_id)
    activados = ["entrada:manipulacion"] if entrada["manipulacion"] else []
    if entrada["manipulacion"]:
        r["alertas"] = [f"Posible intento de manipulación ({'; '.join(entrada['motivos'])})"]

    if r.get("respuesta"):
        hubo_accion = any(p["herramienta"] in agente.NOMBRES_ALTO_RIESGO for p in r["registro"])
        revision = guardrails.revisar_salida(r["respuesta"], hubo_accion, None if hubo_accion else r["registro"])
        if revision["bloquear"]:
            r = {**r, "estado": "REVISION_HUMANA", "respuesta_bloqueada": r["respuesta"],
                 "respuesta": revision["texto"], "motivo": "Guardrail de salida: " + ", ".join(revision["motivos"])}
            activados.append("salida:promesa_sin_respaldo")
        elif revision["texto"] != r["respuesta"]:
            r["respuesta"] = revision["texto"]
            activados.append("salida:pii_enmascarada")
        if revision["alertas"]:
            r.setdefault("alertas", []).extend(revision["alertas"])
            activados.append("salida:sin_cita")

    r["guardrails"] = activados
    r["duracion_seg"] = round(time.perf_counter() - inicio, 2)
    meta = {"agente": {"respondio": r.get("respondio_cada_vuelta", []), "tokens": r.get("tokens", 0)}}
    traza = [{"paso": f"A{i}", "tipo": "Agente", "nombre": p["herramienta"], "resultado": p["resultado"]}
             for i, p in enumerate(r.get("registro", []), 1)]
    registro.registrar(canal=canal, consulta=consulta, duracion_seg=r["duracion_seg"], guardrails=activados,
                       resultado={**r, "meta": meta, "traza": traza})
    return r


def decidir_agente(thread_id: str, aprobada: bool, aprobador: str, motivo: Optional[str] = None) -> dict:
    """La decisión sobre una excepción pedida por la API del agente."""
    inicio = time.perf_counter()
    r = agente.decidir(thread_id, aprobada, aprobador, motivo)
    if r.get("respuesta"):
        r["respuesta"] = guardrails.enmascarar_pii(r["respuesta"])
    meta = {"agente": {"respondio": r.get("respondio_cada_vuelta", []), "tokens": r.get("tokens", 0)}}
    registro.registrar(canal="api", consulta=f"[decisión de {aprobador}] thread {thread_id}",
                       resultado={**r, "meta": meta}, duracion_seg=time.perf_counter() - inicio,
                       guardrails=[], evento="decision")
    return r
