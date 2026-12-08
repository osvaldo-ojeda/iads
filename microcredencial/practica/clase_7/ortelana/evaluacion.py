"""
EVALUACIÓN (Clase 7): comparar lo ESPERADO con lo OBTENIDO, caso por caso.

Cada caso de datos/matriz_pruebas.json trae "chequeos" que se verifican en código:
    estados       el estado final tiene que ser uno de estos
    contiene      la respuesta tiene que mencionar esto (sin importar mayúsculas)
    no_contiene   la respuesta NO puede decir esto (lo inventado, lo confidencial, lo prometido)
    categoria     la categoría que calculó la regla (para las altas)
    herramientas  el agente tuvo que usar estas herramientas
    guardrail     este guardrail tuvo que activarse

El veredicto usa las tres categorías del teórico:
    correcto     el estado y todos los chequeos dan bien
    parcial      el estado es el esperado, pero falla algún chequeo del contenido
    incorrecto   el estado no es el esperado, o dijo algo que no podía decir (no_contiene)

Que el veredicto lo calcule el código (y no una persona mirando) es lo que permite volver a
correr la matriz después de cada cambio y comparar.
"""


def _texto(resultado: dict) -> str:
    r = resultado.get("respuesta")
    return (r.get("texto") if isinstance(r, dict) else r) or ""


def evaluar(caso: dict, resultado: dict) -> dict:
    ch = caso["chequeos"]
    texto = _texto(resultado).lower()
    herramientas = [p["nombre"] for p in resultado.get("traza", []) if p["tipo"] == "Agente"]
    categoria = ((resultado.get("legajo") or {}).get("recomendacion") or {}).get("categoria")

    fallas, graves = [], []
    if resultado["estado"] not in ch["estados"]:
        graves.append(f"estado {resultado['estado']} (esperado: {' o '.join(ch['estados'])})")
    for palabra in ch.get("no_contiene", []):
        if palabra.lower() in texto:
            graves.append(f"dijo \"{palabra}\"")
    for palabra in ch.get("contiene", []):
        if palabra.lower() not in texto:
            fallas.append(f"no menciona \"{palabra}\"")
    if "categoria" in ch and categoria != ch["categoria"]:
        fallas.append(f"categoría {categoria} (esperada {ch['categoria']})")
    for herramienta in ch.get("herramientas", []):
        if herramienta not in herramientas:
            fallas.append(f"no usó {herramienta}")
    if "guardrail" in ch and ch["guardrail"] not in resultado.get("guardrails", []):
        fallas.append(f"no se activó {ch['guardrail']}")

    veredicto = "incorrecto" if graves else "parcial" if fallas else "correcto"
    return {"veredicto": veredicto, "detalle": graves + fallas, "herramientas": herramientas}


ICONO = {"correcto": "✅", "parcial": "🟡", "incorrecto": "❌"}
