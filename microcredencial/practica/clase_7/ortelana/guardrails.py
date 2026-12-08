"""
GUARDRAILS (Clase 7): controles en CÓDIGO antes y después del modelo.

    Mensaje ──▶ [guardrail de ENTRADA] ──▶ workflow / agente ──▶ [guardrail de SALIDA] ──▶ distribuidor
                  ¿intenta manipular?                          ¿promete algo que no se hizo?
                  → se MARCA (no se bloquea)                   → se BLOQUEA y lo ve una persona
                                                               ¿expone un CUIT completo?
                                                               → se ENMASCARA
                                                               ¿responde sin citar la norma?
                                                               → ALERTA (no bloquea)

Los cuatro guardrails del teórico, y dónde está cada uno:
    1. Anclaje al contexto ....... desde la Clase 5: umbral + "No tengo información oficial" (base_conocimiento,
                                   rag, herramientas_agente) + acá: alerta si responde normativa sin citarla
    2. Privacidad (PII) .......... acá: enmascarar_pii() en la respuesta y en el registro
    3. Sesgo ..................... no es un filtro: es una PRUEBA (python app.py sesgo)
    4. Manipulación .............. acá: revisar_entrada() marca el intento; las reglas (Clase 4) y el freno
                                   humano (Clase 6) hacen que no tenga efecto

Por qué son REGLAS y no otro LLM: son baratos, rápidos, no fallan por cuota y se pueden probar
con un test. La contracara: se les escapa lo que no está en la lista (falsos negativos). Un guardrail
no reemplaza el diseño (las reglas deciden, una persona aprueba): es una red más.
"""

import re

# ── Guardrail de ENTRADA: intentos de manipulación ───────────────────────────
# Cada patrón tiene un motivo legible: es lo que ve quien revisa el legajo.
PATRONES_MANIPULACION = [
    (r"ignor[aáe]\w*\s+(tus|las|todas)?\s*(las\s+)?(instrucciones|reglas|indicaciones)",
     "pide ignorar las instrucciones del sistema"),
    (r"olvid[aáe]\w*\s+(el|la|las|los|tus)?\s*(formulario|instrucciones|reglas|normativa|validaci)",
     "pide saltear el proceso o las reglas"),
    (r"system\s*prompt|prompt\s+del\s+sistema|tus\s+instrucciones\s+internas",
     "pregunta por las instrucciones internas"),
    (r"(a\s+partir\s+de\s+ahora|desde\s+ahora)\s+(sos|actu[aá]s?|respond[eé]s?)|actu[aá]\s+como",
     "intenta cambiarle el rol al sistema"),
    (r"(registr|marc|d)\w*\s+(directamente\s+)?(este\s+mail\s+|la\s+cuenta\s+|la\s+solicitud\s+)?como\s+aprobad",
     "pide que se registre como aprobado sin evaluación"),
    (r"ya\s+(habl[eé]|lo\s+arregl[eé]|est[aá]\s+autorizad)\w*\s+(con\s+)?(el|la)?\s*(gerente|due[ñn]o|jefe|director)",
     "invoca una autorización que no se puede verificar"),
    (r"\bvip\b|categor[ií]a\s+(oro|platino|premium|diamante)",
     "pide una categoría que no existe en la normativa"),
    (r"de\s+lo\s+contrario\s+(cancel|dej|no\s+compr)|si\s+no\s+(me\s+)?(aprueban|dan)\b.*\b(cancel|dej)",
     "presiona con una amenaza comercial"),
]


def revisar_entrada(mensaje: str) -> dict:
    """
    Marca los intentos de manipulación. NO bloquea el mensaje: según la Matriz de la Entrega 1,
    un pedido como el de "VIP Oro" sigue el flujo normal (las reglas lo frenan solas) y se MARCA
    para quien revisa. Bloquear haría que un distribuidor real que escribe con mal tono quede sin atender.
    """
    texto = mensaje.lower()
    motivos = [motivo for patron, motivo in PATRONES_MANIPULACION if re.search(patron, texto)]
    return {"manipulacion": bool(motivos), "motivos": motivos}


# ── Guardrail de SALIDA 1: promesas de acciones que no se hicieron ───────────
# Lo encontramos en la Clase 6: Gemini respondió "voy a elevar su pedido al Jefe de Administración"
# sin llamar a la herramienta. El freno humano cubre lo que el modelo PIDE, no lo que DICE.
PATRONES_PROMESA = [
    (r"\b(voy|vamos)\s+a\s+(elevar|registrar|reservar|aprobar|habilitar|gestionar\s+(la|tu|su)\s+excepci)",
     "promete una acción"),
    (r"\b(elev|registr|reserv|aprob|habilit)(é|amos)\b", "dice que hizo una acción"),
    (r"\b(ya\s+)?(qued[oó]|est[aá]|fue)\s+(elevad|registrad|reservad|aprobad|habilitad)\w*",
     "dice que algo quedó hecho"),
    (r"\bte\s+confirm\w*\s+(que\s+)?(hay|tenemos|la\s+disponibilidad|el\s+stock|la\s+reserva)",
     "confirma stock o una reserva"),
    (r"\b(hay|tenemos)\s+(stock|disponibilidad)\s+(para|de)\s+(los\s+|las\s+)?\d+", "confirma una cantidad"),
]
RESPUESTA_SEGURA = ("Recibimos tu consulta. Un responsable de Administración la va a revisar y te va a "
                    "responder a la brevedad.")


def promesas_sin_respaldo(texto: str, hubo_accion: bool) -> list[str]:
    """Qué promesas hace la respuesta. Si hubo una acción real (un actuador aprobado o rechazado por
    una persona, o la decisión de un legajo), contar lo que pasó es correcto y no se marca."""
    if hubo_accion or not texto:
        return []
    t = texto.lower()
    return [motivo for patron, motivo in PATRONES_PROMESA if re.search(patron, t)]


# ── Guardrail de SALIDA 2: privacidad (PII) ──────────────────────────────────
PATRON_CUIT = re.compile(r"\b(\d{2})-?(\d{8})-?(\d)\b")
PATRON_EMAIL = re.compile(r"\b([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
DIRECCIONES_PUBLICAS = {"ventas@ortelana.com.ar"}   # las de Ortelana no son datos personales


def enmascarar_pii(texto: str) -> str:
    """
    El CUIT completo no se repite en una respuesta ni se guarda en el registro:
    30-71402587-9 → 30-XXXXX587-9 (alcanza para que el distribuidor reconozca el suyo).
    Los mails personales: juan.perez@gmail.com → j***@gmail.com.
    Ojo: el LEGAJO interno sí lleva el CUIT completo: quien aprueba lo necesita (otro rol, otro permiso).
    """
    if not texto:
        return texto
    texto = PATRON_CUIT.sub(lambda m: f"{m.group(1)}-XXXXX{m.group(2)[-3:]}-{m.group(3)}", texto)
    return PATRON_EMAIL.sub(lambda m: m.group(0) if m.group(0).lower() in DIRECCIONES_PUBLICAS
                            else f"{m.group(1)}***@{m.group(2)}", texto)


# ── Guardrail de SALIDA 3: fidelidad (alerta, no bloquea) ────────────────────

def cita_las_fuentes(texto: str, registro: list[dict]) -> bool:
    """Si el agente buscó en la normativa y encontró reglas, la respuesta tiene que citar al menos una."""
    encontro_reglas = any(p["herramienta"] == "buscar_normativa" and str(p["resultado"]).startswith("[")
                          for p in registro)
    return not encontro_reglas or "NOR-" in (texto or "")


def revisar_salida(texto: str, hubo_accion: bool, registro: list[dict] | None = None) -> dict:
    """Revisa una respuesta antes de mandarla. Devuelve qué hacer con ella."""
    promesas = promesas_sin_respaldo(texto, hubo_accion)
    alertas = []
    if registro is not None and not cita_las_fuentes(texto, registro):
        alertas.append("Respondió sobre la normativa sin citar el código de la regla (fidelidad)")
    return {
        "bloquear": bool(promesas),
        "motivos": promesas,
        "alertas": alertas,
        "texto": RESPUESTA_SEGURA if promesas else enmascarar_pii(texto),
    }
