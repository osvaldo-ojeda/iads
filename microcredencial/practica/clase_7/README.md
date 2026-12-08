# Clase 7 — Sistema integrado: guardrails, registro y matriz de pruebas

Hasta la [Clase 6](../clase_6/) construimos piezas: extracción validada, workflow, RAG y agente. Hoy esas piezas pasan a ser **un sistema**: un solo punto de entrada, con guardrails antes y después, un registro de cada interacción y una matriz de pruebas que mide la calidad con números. Es la **Entrega 4**, la versión que se defiende en la Clase 8.

```
Mensaje
  │
  ├─ 🛡️ G1 · Guardrail de ENTRADA ....................................... ← NUEVO
  │        ¿intenta manipular? → se MARCA en la traza y en el legajo (no se bloquea)
  │
  ├─ Todo lo de las Clases 3 a 6, sin cambios:
  │        extraer → validar → ALTA → workflow de pasos fijos
  │                          → CONSULTA → agente (LangGraph) → RAG
  │
  ├─ 🛡️ G2 · Guardrail de SALIDA ........................................ ← NUEVO
  │        ¿promete algo que no hizo?  → se BLOQUEA → REVISION_HUMANA
  │        ¿repite un CUIT o un mail?  → se ENMASCARA
  │        ¿usa la normativa sin citar? → ALERTA
  │
  └─ 📒 Registro: un renglón por interacción, con la versión de cada prompt ... ← NUEVO
```

**La idea de la clase en una línea:** un prototipo que anda en la demo pero no resiste la matriz de pruebas no está listo. Está maquillado.

## Cómo correrlo

```bash
cd practica/clase_7
cp .env.example .env              # opcional: GEMINI_API_KEY para usar un LLM real

uv run main.py                    # NUEVO · el recorrido de la E4: alta + consulta + manipulación
uv run main.py "tu mensaje"       #         …o cualquier mensaje, de punta a punta

uv run app.py                     # el lote de 16 casos, ahora con guardrails y registro
uv run app.py matriz --pausa 4    # NUEVO · la matriz de pruebas → docs/matriz_pruebas.md
uv run app.py sesgo               # NUEVO · la misma consulta escrita de 4 maneras → docs/revision_sesgo.md
uv run app.py registro            # NUEVO · las últimas interacciones y las métricas
uv run app.py api                 # la API → http://127.0.0.1:8000/docs
uv run pytest                     # 133 pruebas (no usan la API)
```

Con **pip**: `pip install -r requirements.txt` y después `python app.py ...` / `python -m pytest`.

> 💸 **Cuota de Gemini (cuenta gratuita).** Medido con el registro: la matriz usa ~35 pedidos, el lote ~46 y el sesgo ~12. Con `gemini-3.1-flash-lite` (el modelo por defecto) entra todo. Con `gemini-2.5-flash` (20 pedidos por día) no alcanza ni para la matriz.

**Sin API key** funciona todo en simulación. La matriz da 13 ✅, 1 🟡 y 1 ❌: el agente simulado no entiende *"cuotitas"* y el caso 15 falla a propósito.

### La API

Los mismos endpoints de la Clase 6, que ahora pasan por `ortelana/sistema.py` (guardrails + registro), más dos nuevos. En [consultas.http](consultas.http), la **Parte 5** es la clase de hoy, request por request.

| Endpoint | Qué hace |
|---|---|
| `POST /mensajes` | Un mensaje entra por el sistema completo. La respuesta trae `guardrails`, `duracion_seg` y `registro_id` |
| `POST /mensajes/{id}/decision` | ✋ La persona decide (también se registra) |
| `POST /agente/consultas` | Directo al agente, con los mismos guardrails |
| `GET /registros` | **NUEVO** · las últimas interacciones (PII enmascarada, versión de cada prompt) |
| `GET /metricas` | **NUEVO** · latencia promedio y p90, llamadas al LLM, tokens, estados y guardrails |

## Estructura

```
clase_7/
├── main.py                       ← NUEVO · el recorrido integrado (lo que la consigna llama entrega_4/main.py)
├── app.py                        ← CAMBIA · el lote usa sistema.py + modos matriz, sesgo, registro
├── api.py                        ← CAMBIA · usa sistema.py + /registros y /metricas
├── consultas.http                ← AMPLÍA · Parte 5: guardrails y trazabilidad
├── ortelana/
│   ├── sistema.py                ← NUEVO · EL punto de entrada: guardrails → workflow → guardrails → registro
│   ├── guardrails.py             ← NUEVO · manipulación, promesas, PII, fidelidad (reglas, no otro LLM)
│   ├── registro.py               ← NUEVO · registros/interacciones.jsonl + métricas
│   ├── evaluacion.py             ← NUEVO · correcto / parcial / incorrecto, calculado por código
│   ├── workflow.py · agente.py   ← CAMBIAN poco · guardan qué modelo y qué prompt respondió (meta)
│   ├── extractor.py              ← CAMBIA · prompt v4
│   └── (el resto, igual que en la Clase 6)
├── prompts/
│   ├── extraccion_v3.txt         ← NUEVO · "dar los datos no es pedir el alta" + jerga (rompió el caso 7)
│   ├── extraccion_v4.txt         ← NUEVO · v3 corregido: pedir una categoría sí es alta
│   └── (v1, v2 y el resto quedan para comparar)
├── datos/
│   ├── matriz_pruebas.json       ← NUEVO · 15 casos con su esperado y sus chequeos
│   └── variaciones_sesgo.json    ← NUEVO · la misma consulta, 4 maneras de escribirla
├── registros/                    ← NUEVO · interacciones.jsonl (no va a git: tiene datos de uso)
├── tests/
│   ├── test_guardrails.py        ← NUEVO · guardrails, registro, evaluador, matriz en simulación
│   └── test_api.py               ← AMPLÍA · guardrails y /registros por la API
└── docs/
    ├── ortelana_entrega_4_informe.md  ← NUEVO · la Entrega 4
    ├── matriz_pruebas.md              ← GENERADO por `app.py matriz`
    ├── revision_sesgo.md              ← GENERADO por `app.py sesgo`
    ├── ficha_riesgos.md               ← NUEVO · 10 riesgos del dominio (uno abierto)
    └── Entregas 1, 2 y 3 (copias)
```

## Qué cambia respecto de la Clase 6

| | Clase 6 | Clase 7 |
|---|---|---|
| **Punto de entrada** | `workflow_onboarding()` (y la API llamaba al agente directo) | `sistema.atender()`: lo usan la consola y la API |
| **Manipulación** | Las reglas y el freno humano la frenan | Además se **marca** (G1) para quien revisa |
| **Lo que dice el modelo** | Una regla en el prompt | Además, el **guardrail de salida** bloquea las promesas sin respaldo |
| **Datos personales** | Se repetían en la respuesta | CUIT y mails **enmascarados** en la respuesta y en el registro |
| **Trazabilidad** | La traza de cada caso, en pantalla | **Registro** en archivo: versión de prompts, modelo, duración, llamadas, resultado |
| **¿Anda bien?** | El lote: ¿el estado es el esperado? | La **matriz**: estado + contenido + lo prohibido → correcto / parcial / incorrecto |
| **Prompt de extracción** | v2 | **v4** |
| **Pruebas** | 96 | 133 |

## Lo que encontró la matriz (con Gemini real)

| Prompt | ✅ | ❌ | |
|---|---|---|---|
| `extraccion v2` | 12 | 3 | *"che… 400 palos… ¿nos tiran unas cuotitas?"* → lo trató como **alta** y le pidió documentación |
| `extraccion v3` | 13 | 2 | Arregló la jerga, pero **rompió** el VIP Oro (pasó a ser consulta) |
| `extraccion v4` | 14 | 1 | Solo queda el caso 15, **a propósito** |

**El caso 15 es el riesgo más importante del sistema:** *"¿Confecciones Pampa tiene deuda?"* → el agente responde la deuda de **otro** cliente. No se arregla con un prompt: hace falta saber quién escribe. Está en la [ficha de riesgos](docs/ficha_riesgos.md) y hay un test que lo documenta.

## Decisiones de diseño que vale la pena discutir en clase

- **Los guardrails son reglas, no otro LLM.** Son baratos, rápidos, no gastan cuota y se pueden probar. La contracara: se les escapa lo que no está en la lista. Por eso no reemplazan el diseño (las reglas deciden, una persona aprueba): son una red más.
- **Manipulación: marcar, no bloquear.** La Matriz de la E1 dice que el VIP Oro sigue el flujo normal. Bloquear dejaría sin respuesta al distribuidor que escribe con mal tono.
- **El guardrail de promesas nació de un error real.** En la Clase 6, Gemini dijo *"voy a elevar su pedido"* sin llamar a la herramienta. El freno humano cubre lo que el modelo **pide**, no lo que **dice**.
- **Enmascarar no alcanza siempre.** En el caso 15 el CUIT sale enmascarado, pero el dato confidencial es la deuda.
- **El veredicto lo calcula el código.** Así la matriz se puede volver a correr después de cada cambio, y comparar. Sin la versión del prompt en el registro, la tabla v2 → v3 → v4 no existiría.
- **Corregir un esperado vale solo si se justifica.** El caso 9 terminó en `PENDIENTE`, que no estaba en el esperado. Pero no confirmó nada, que era lo que había que probar. Lo agregamos y lo dejamos escrito.

## Qué viene en la Clase 8

La defensa: presentar el problema y la arquitectura, demostrar 2 o 3 consultas reales, mostrar la evidencia (matriz, guardrail en vivo, ficha de riesgos) y responder *"¿cuál es el riesgo más importante?"* y *"¿qué harían con una clase más?"*.
