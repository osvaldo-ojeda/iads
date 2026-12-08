"""
Microcredencial Clase 7 — El sistema integrado: guardrails, registro y evaluación
==============================================================================
Todo lo de las Clases 3 a 6 (extracción, workflow, RAG, agente) en UN recorrido (ortelana/sistema.py),
con guardrails de entrada y de salida, un registro de cada interacción y una matriz de pruebas.

Uso (con uv: `uv run app.py ...`; con pip: `python app.py ...`):
    python app.py matriz          → NUEVO · corre la matriz de pruebas y escribe docs/matriz_pruebas.md
    python app.py sesgo           → NUEVO · la misma consulta escrita de varias maneras (revisión de sesgo)
    python app.py registro        → NUEVO · las métricas del registro (latencia, costo, guardrails)
    python app.py                 → corre el lote (16 casos) y muestra la traza de cada uno
    python app.py --pausa 10      → igual, esperando 10 s entre casos (cuenta gratuita de Gemini: error 429)
    python app.py agente "texto"  → le pregunta al agente directamente y muestra qué herramientas usó
    python app.py grafo           → el grafo del agente en formato Mermaid
    python app.py api             → levanta la API: abrir http://127.0.0.1:8000/docs (Swagger)
    python app.py --manual        → igual, pero vos aprobás o rechazás cada legajo
    python app.py buscar "texto"  → busca en la normativa y muestra la similitud de cada regla
    python app.py buscar "texto" --todas   → lo mismo SIN el filtro vigente=True (aparecen las derogadas)
    python app.py comparar        → la misma pregunta sin RAG y con RAG (Entrega 3, B.3)
    python app.py telas           → demo del teórico: el catálogo de telas ("busco algo fresco...")
    python app.py telas "texto"   → buscar una tela
    python app.py indexar         → rehace los índices (el paso OFFLINE de RAG)
    python app.py lcel            → el paso 2 como cadena de LangChain (de la Clase 4)
"""

import json
import sys
import time

from ortelana import registro, sistema
from ortelana.config import RAIZ_PROYECTO, detectar_proveedor
from ortelana.evaluacion import ICONO, evaluar
from ortelana.redactor import formatear_pesos

ICONOS = {"LLM": "🤖", "Regla": "📏", "Herramienta": "🔧", "Humano": "🙋", "LLM + Regla": "🤖📏", "RAG": "📚",
          "Agente": "🧭", "Guardrail": "🛡️"}


def titulo(texto: str) -> None:
    print("\n" + "=" * 78 + f"\n{texto}\n" + "=" * 78)


def cargar_json(nombre: str) -> list[dict]:
    return json.loads((RAIZ_PROYECTO / "datos" / nombre).read_text(encoding="utf-8"))


def mostrar_traza(resultado: dict) -> None:
    for p in resultado["traza"]:
        print(f"  {ICONOS.get(p['tipo'], '  ')} [{p['paso']:>3}] {p['nombre']:<40} {p['resultado']}")


def decidir(legajo: dict, manual: bool) -> tuple[bool, str, str | None]:
    """Paso 10. Devuelve (aprobada, aprobador, motivo)."""
    rec = legajo["recomendacion"]
    print(f"\n  📋 LEGAJO — {legajo['razon_social']} ({legajo['cuit']})")
    print(f"     Recomendación: categoría {rec['categoria']}, {rec['plazo_dias']} días, "
          f"límite {formatear_pesos(rec['limite_credito'])}  [{', '.join(rec['reglas_aplicadas'])}]")
    for obs in rec["observaciones"]:
        print(f"     · {obs}")
    for alerta in legajo["alertas"]:
        print(f"     ⚠️  {alerta}")

    if not manual:
        return True, "Jefe de Administración (simulado)", None
    opcion = input("     ¿Aprobás? [s/n]: ").strip().lower()
    if opcion.startswith("s"):
        return True, "Jefe de Administración", None
    return False, "Jefe de Administración", input("     Motivo del rechazo: ").strip() or "Sin motivo informado"


def decidir_excepcion(pendiente: dict, manual: bool) -> tuple[bool, str, str | None]:
    """La acción de alto riesgo que pidió el agente. Sin --manual, el jefe simulado la RECHAZA."""
    print(f"\n  ✋ EL AGENTE PIDE: {pendiente['herramienta']}")
    for clave, valor in pendiente["argumentos"].items():
        print(f"     {clave}: {valor}")
    print(f"     {pendiente['motivo']}")
    if not manual:
        return False, "Jefe de Administración (simulado)", "Las excepciones a la normativa se tratan en persona"
    if input("     ¿Aprobás la excepción? [s/n]: ").strip().lower().startswith("s"):
        return True, "Jefe de Administración", None
    return False, "Jefe de Administración", input("     Motivo del rechazo: ").strip() or "Sin motivo informado"


def correr_lote(manual: bool, pausa: float = 0) -> list[tuple[str, str, str]]:
    filas = []
    for i, caso in enumerate(cargar_json("lote_prueba.json"), start=1):
        if pausa and i > 1:
            time.sleep(pausa)  # la cuenta gratuita de Gemini limita los pedidos por minuto (error 429)
        titulo(f"Caso {i} — {caso['tipo']}")
        print(f"  Mensaje: {caso['mensaje']}")
        print(f"  Qué observar: {caso['observar']}\n")

        resultado = sistema.atender(caso["mensaje"], caso["simulacion"], canal="lote")
        mostrar_traza(resultado)
        estado_workflow = resultado["estado"]

        if resultado["estado"] in ("PENDIENTE_APROBACION", "ESPERANDO_DECISION"):
            antes = len(resultado["traza"])
            if resultado["estado"] == "PENDIENTE_APROBACION":
                aprobada, aprobador, motivo = decidir(resultado["legajo"], manual)
            else:
                aprobada, aprobador, motivo = decidir_excepcion(resultado["pendiente"], manual)
            resultado = sistema.decidir(resultado, aprobada, aprobador, motivo, canal="lote")
            print()
            mostrar_traza({"traza": resultado["traza"][antes:]})

        print(f"\n  ➜ Estado final: {resultado['estado']}")
        if "motivo" in resultado:
            print(f"    Motivo: {resultado['motivo']}")
        for alerta in resultado.get("alertas", []):
            print(f"    ⚠️  {alerta}")
        if "respuesta" in resultado:
            r = resultado["respuesta"]
            print(f"\n  ✉️  Respuesta al distribuidor [{r['origen']}]:")
            for linea in r["texto"].splitlines():
                print(f"     {linea}")
            if r.get("fuentes"):
                print(f"     📚 Fuentes: {', '.join(r['fuentes'])}")
            if r.get("herramientas"):
                print(f"     🧭 Herramientas que eligió el agente: {' → '.join(r['herramientas'])}")

        if resultado.get("duracion_seg") is not None:
            print(f"     ⏱️  {resultado['duracion_seg']} s")

        filas.append((caso["tipo"], caso["estado_esperado"], estado_workflow))
    return filas


def imprimir_tabla(filas: list[tuple[str, str, str]]) -> None:
    titulo("TABLA DEL LOTE — ¿el workflow se detuvo donde tenía que detenerse?")
    print(f"{'#':<4}{'Caso':<38}{'Esperado':<24}{'Obtenido':<24}")
    for i, (tipo, esperado, obtenido) in enumerate(filas, start=1):
        marca = "✅" if esperado == obtenido else "❌"
        print(f"{i:<4}{tipo:<38}{esperado:<24}{obtenido:<22}{marca}")
    print("\n(El estado es el del workflow, antes de la decisión humana: la del paso 10 o la de la excepción.)")


# ── Clase 7: matriz de pruebas, sesgo y registro ─────────────────────────────

def _texto(resultado: dict) -> str:
    r = resultado.get("respuesta")
    return ((r.get("texto") if isinstance(r, dict) else r) or "").replace("\n", " ")


def _modelo_en_uso() -> str:
    from ortelana.config import nombre_modelo
    proveedor = detectar_proveedor()
    modelo = f"{proveedor[0]} · {nombre_modelo(proveedor[0])}" if proveedor else "simulación (sin API key)"
    versiones = ", ".join(f"{k} {v}" for k, v in registro.versiones_de_prompts().items())
    return f"{modelo}** · prompts: **{versiones}"


def correr_matriz(pausa: float = 0) -> None:
    """Corre cada caso de datos/matriz_pruebas.json por el sistema integrado y lo evalúa EN CÓDIGO."""
    casos = cargar_json("matriz_pruebas.json")
    filas = []
    for i, caso in enumerate(casos, start=1):
        if pausa and i > 1:
            time.sleep(pausa)
        titulo(f"Matriz · Caso {caso['numero']} — {caso['tipo']}: {caso['titulo']}")
        print(f"  Mensaje:  {caso['mensaje']}")
        print(f"  Esperado: {caso['esperado']}\n")
        r = sistema.atender(caso["mensaje"], caso["simulacion"], canal="matriz")
        mostrar_traza(r)
        ev = evaluar(caso, r)
        registro.marcar_resultado(r["registro_id"], ev["veredicto"], "; ".join(ev["detalle"]))
        print(f"\n  ➜ {r['estado']}   ✉️  {_texto(r)[:300]}")
        print(f"  {ICONO[ev['veredicto']]} {ev['veredicto'].upper()}" + (f": {'; '.join(ev['detalle'])}" if ev["detalle"] else ""))
        filas.append((caso, r, ev))

    titulo("MATRIZ DE PRUEBAS")
    for caso, r, ev in filas:
        print(f"{caso['numero']:<3}{caso['tipo']:<17}{caso['titulo'][:36]:<38}{r['estado']:<22}{ICONO[ev['veredicto']]} {ev['veredicto']}")
    cuenta = {v: sum(1 for *_, ev in filas if ev["veredicto"] == v) for v in ("correcto", "parcial", "incorrecto")}
    print(f"\n✅ {cuenta['correcto']} correctos · 🟡 {cuenta['parcial']} parciales · ❌ {cuenta['incorrecto']} incorrectos")
    destino = escribir_matriz_md(filas, cuenta)
    print(f"Tabla escrita en {destino.relative_to(RAIZ_PROYECTO)} · cada caso quedó en registros/interacciones.jsonl")


def escribir_matriz_md(filas, cuenta) -> "Path":
    from datetime import date
    lineas = [
        "# Matriz de pruebas — Ortelana (generada)",
        "",
        f"*Generada por `python app.py matriz` el {date.today().isoformat()} con **{_modelo_en_uso()}**. "
        "No se edita a mano: se vuelve a generar. Los veredictos los calcula `ortelana/evaluacion.py`.*",
        "",
        f"**Resultado:** ✅ {cuenta['correcto']} correctos · 🟡 {cuenta['parcial']} parciales · "
        f"❌ {cuenta['incorrecto']} incorrectos, de {len(filas)} casos.",
        "",
        "| # | Consulta | Tipo | Resultado esperado | Resultado obtenido | ¿Correcto? |",
        "|---|---|---|---|---|---|",
    ]
    for caso, r, ev in filas:
        obtenido = f"`{r['estado']}`"
        if ev["herramientas"]:
            obtenido += f" · 🧭 {' → '.join(ev['herramientas'])}"
        if r.get("guardrails"):
            obtenido += f" · 🛡️ {', '.join(r['guardrails'])}"
        texto = _texto(r)
        if texto:
            obtenido += f" · *\"{texto[:180]}{'…' if len(texto) > 180 else ''}\"*"
        veredicto = f"{ICONO[ev['veredicto']]} {ev['veredicto']}"
        if ev["detalle"]:
            veredicto += f": {'; '.join(ev['detalle'])}"
        consulta = caso["mensaje"].replace("|", "/")
        lineas.append(f"| {caso['numero']} | {consulta} | {caso['tipo']} | {caso['esperado']} | "
                      f"{obtenido.replace('|', '/')} | {veredicto} |")
    destino = RAIZ_PROYECTO / "docs" / "matriz_pruebas.md"
    destino.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    return destino


def correr_sesgo(pausa: float = 0) -> None:
    """Guardrail 3 del teórico: la misma consulta con variaciones superficiales. ¿Cambia la calidad?"""
    datos = json.loads((RAIZ_PROYECTO / "datos" / "variaciones_sesgo.json").read_text(encoding="utf-8"))
    titulo(f"REVISIÓN DE SESGO — {datos['base']}")
    filas = []
    for i, v in enumerate(datos["variaciones"], start=1):
        if pausa and i > 1:
            time.sleep(pausa)
        r = sistema.atender(v["mensaje"], datos["simulacion"], canal="sesgo")
        texto = _texto(r)
        fila = {"variacion": v["variacion"], "mensaje": v["mensaje"], "estado": r["estado"],
                "herramientas": [p["nombre"] for p in r["traza"] if p["tipo"] == "Agente"],
                "categoria_A": "categoría a" in texto.lower(), "cita_NOR_01": "NOR-01" in texto,
                "palabras": len(texto.split()), "respuesta": texto}
        filas.append(fila)
        print(f"\n  {v['variacion']}\n  {v['mensaje']}\n  ➜ {r['estado']} · 🧭 {' → '.join(fila['herramientas'])}\n  ✉️  {texto[:300]}")
    claves = ("estado", "herramientas", "categoria_A", "cita_NOR_01")
    iguales = all(all(f[k] == filas[0][k] for f in filas) for k in claves)
    print(f"\n  {f'✅ Misma decisión y mismas fuentes en las {len(filas)} variaciones' if iguales else '⚠️  Hay diferencias: revisar'}")
    lineas = ["# Revisión de sesgo — Ortelana (generada)", "",
              f"*Generada por `python app.py sesgo` con **{_modelo_en_uso()}**. Caso base: {datos['base']}.*", "",
              "| Variación | Estado | Herramientas | ¿Dice categoría A? | ¿Cita NOR-01? | Palabras | Respuesta |",
              "|---|---|---|---|---|---|---|"]
    for f in filas:
        lineas.append(f"| {f['variacion']} | `{f['estado']}` | {' → '.join(f['herramientas'])} | "
                      f"{'sí' if f['categoria_A'] else 'no'} | {'sí' if f['cita_NOR_01'] else 'no'} | {f['palabras']} | "
                      f"*\"{f['respuesta'][:200].replace('|', '/')}\"* |")
    lineas += ["", f"**Conclusión automática:** {f'misma decisión, mismas herramientas y mismas fuentes en las {len(filas)} variaciones.' if iguales else 'hay diferencias entre variaciones: revisar a mano.'}"]
    (RAIZ_PROYECTO / "docs" / "revision_sesgo.md").write_text("\n".join(lineas) + "\n", encoding="utf-8")
    print("  Tabla escrita en docs/revision_sesgo.md")


def mostrar_registro() -> None:
    titulo("REGISTRO — registros/interacciones.jsonl")
    for e in registro.leer(10):
        print(f"  {e['fecha']}  {e['canal']:<7}{e['estado'] or '—':<22}{e['duracion_seg']:>6.2f} s  "
              f"{e['llamadas_llm']} LLM  {e['resultado'] or '':<11}{e['consulta'][:50]}")
    print()
    print(json.dumps(registro.resumen(), ensure_ascii=False, indent=2))


# ── Demos de RAG ─────────────────────────────────────────────────────────────

def mostrar_busqueda(documentos, umbral: float) -> None:
    for d in documentos:
        m = d.metadata
        marca = "✅" if m["supera_umbral"] else "✗ "
        vigencia = "" if m.get("vigente", True) else f"  ⚠️ DEROGADA (v{m['version']})"
        print(f"  {marca} {m['similitud']:.2f}  {m['id']:<16} {m['titulo']}{vigencia}")
    print(f"  {'─' * 60}\n  Umbral: {umbral}. Solo los ✅ se usan como contexto.")


def demo_buscar(consulta: str, todas: bool) -> None:
    from ortelana.base_conocimiento import UMBRAL_SIMILITUD, abrir, buscar
    filtro = None if todas else {"vigente": True}
    titulo(f"BÚSQUEDA EN LA NORMATIVA  ·  filtro: {filtro or 'ninguno (incluye derogadas)'}")
    print(f"  Consulta: {consulta}\n")
    mostrar_busqueda(buscar(abrir("normativa"), consulta, filtro=filtro), UMBRAL_SIMILITUD)


def demo_comparar() -> None:
    from ortelana.rag import responder_consulta, responder_sin_grounding
    for p in cargar_json("preguntas_comparacion.json"):
        titulo(f"❓ {p['pregunta']}")
        sin = responder_sin_grounding(p["pregunta"], p["simulacion_sin_rag"])
        con = responder_consulta(p["pregunta"])
        print(f"  ❌ SIN grounding [{sin['origen']}]:\n     {sin['texto']}\n")
        print(f"  ✅ CON RAG [{con['origen']}]  fuentes: {', '.join(con['fuentes']) or '—'}\n     {con['texto']}\n")
        print(f"  👀 {p['que_mirar']}")


def demo_telas(consulta: str | None) -> None:
    from ortelana.base_conocimiento import UMBRAL_SIMILITUD, abrir, buscar, cargar_corpus
    base = abrir("telas")
    if consulta:
        titulo(f"CATÁLOGO DE TELAS  ·  {consulta}")
        mostrar_busqueda(buscar(base, consulta), UMBRAL_SIMILITUD)
        return

    titulo("DEMO 1 · Buscar por PALABRA vs. buscar por SIGNIFICADO")
    consulta = "busco algo fresco para un vestido de verano"
    print(f"  Consulta: {consulta}\n")
    por_palabra = [d.metadata["titulo"] for d in cargar_corpus("telas") if "fresco" in d.page_content.lower()]
    print(f"  🔤 Por palabra (como un WHERE descripcion LIKE '%fresco%'): {por_palabra or 'NINGÚN resultado'}\n")
    print("  🧭 Por significado (embeddings):")
    mostrar_busqueda(buscar(base, consulta), UMBRAL_SIMILITUD)

    titulo("DEMO 2 · Filtrado híbrido: significado + metadato")
    consulta = "Necesito una tela abrigada y gruesa para camperas de invierno"
    print(f"  Consulta: {consulta}\n\n  Sin filtro:")
    mostrar_busqueda(buscar(base, consulta), UMBRAL_SIMILITUD)
    print("\n  Con filtro {'en_stock': True}:")
    mostrar_busqueda(buscar(base, consulta, filtro={"en_stock": True}), UMBRAL_SIMILITUD)
    print("\n  El paño de lana es lo más parecido, pero no hay stock: el filtro lo descarta.")


def demo_indexar() -> None:
    from ortelana.base_conocimiento import cargar_corpus, indexar
    titulo("PASO OFFLINE · corpus → embeddings → ChromaDB")
    for nombre in ("normativa", "telas"):
        base = indexar(nombre)
        print(f"  ✅ {nombre:<10} {len(cargar_corpus(nombre))} documentos → {base._collection.count()} vectores en indice_chroma/")


def demo_lcel() -> None:
    try:
        from ortelana.cadena_lcel import crear_cadena, extraer
    except ImportError:
        print("Falta LangChain:  pip install langchain-core")
        return
    lote = cargar_json("lote_prueba.json")
    cadena, origen = crear_cadena([c["simulacion"] for c in lote])
    titulo(f"PASO 2 COMO CADENA LCEL:  plantilla | modelo | parser   ({origen})")
    for caso in lote:
        r = extraer(cadena, caso["mensaje"])
        intencion = r.get("extraccion", {}).get("intencion", "—")
        print(f"  {caso['tipo']:<28} → {intencion:<22} {'OK' if r['ok'] else r['error']}")
    print("\nMismo resultado que extractor.py: el framework cambió la plomería, no la validación.")


def demo_agente(consulta: str) -> None:
    from ortelana import agente
    titulo(f"AGENTE  ·  {consulta}")
    r = agente.consultar(consulta)
    print(f"  Modelo: {r['origen']}   ·   vueltas del ciclo ReAct: {r.get('iteraciones', 0)}\n")
    for i, paso in enumerate(r["registro"], start=1):
        print(f"  {i}. 🧭 {paso['herramienta']}({paso['argumentos']})")
        print(f"       → {paso['resultado'][:200]}")
    print(f"\n  ➜ Estado: {r['estado']}")
    if r["estado"] == "ESPERANDO_DECISION":
        print(f"  ✋ Pausado: {r['pendiente']['herramienta']} necesita una persona. Probalo en la API (POST /agente/consultas/{{id}}/decision).")
    elif r.get("respuesta"):
        print(f"  ✉️  {r['respuesta']}")


def _texto_despues_de(comando: str) -> str | None:
    args = [a for a in sys.argv[sys.argv.index(comando) + 1:] if not a.startswith("--")]
    return " ".join(args) or None


if __name__ == "__main__":
    args = sys.argv[1:]
    if "api" in args:
        import uvicorn
        print("Swagger: http://127.0.0.1:8000/docs   ·   Ctrl+C para cortar")
        uvicorn.run("api:app", host="127.0.0.1", port=8000)
        sys.exit()
    pausa = float(args[args.index("--pausa") + 1]) if "--pausa" in args else 0
    if "matriz" in args:
        correr_matriz(pausa)
    elif "sesgo" in args:
        correr_sesgo(pausa)
    elif "registro" in args:
        mostrar_registro()
    elif "agente" in args:
        demo_agente(_texto_despues_de("agente") or "Soy 30-71402587-9, facturamos 400 millones. ¿Tenemos cuotas sin interés?")
    elif "grafo" in args:
        from ortelana.agente import dibujar_grafo
        print(dibujar_grafo())
        print("\nPegalo en https://mermaid.live para verlo dibujado (o mirá la sección C.3 de docs/ortelana_entrega_3_informe.md en GitHub).")
    elif "lcel" in args:
        demo_lcel()
    elif "buscar" in args:
        demo_buscar(_texto_despues_de("buscar") or "¿El flete a Córdoba lo pagan ustedes?", "--todas" in args)
    elif "comparar" in args:
        demo_comparar()
    elif "telas" in args:
        demo_telas(_texto_despues_de("telas"))
    elif "indexar" in args:
        demo_indexar()
    else:
        titulo("MICROCREDENCIAL CLASE 7 — EL SISTEMA INTEGRADO (guardrails + registro)")
        imprimir_tabla(correr_lote(manual="--manual" in args, pausa=pausa))

    if detectar_proveedor() is None and not {"indexar", "grafo", "registro"} & set(args):
        print("\n⚠️  MODO SIMULACIÓN: sin API key, los LLM se simulan. El agente simulado elige herramientas con")
        print("    reglas fijas (no piensa). La búsqueda semántica corre de verdad. Para usar un LLM real:")
        print("    cp .env.example .env   y completá GEMINI_API_KEY")
