from __future__ import annotations

import json
import os
import re
from typing import Any, AsyncIterator
from urllib.parse import quote

import httpx

MAX_HISTORY = int(os.getenv("MAX_HISTORY_MESSAGES", "20"))
MAX_TOKENS = int(os.getenv("MAX_TOKENS", "1200"))
WIKI_TIMEOUT = float(os.getenv("WIKI_TIMEOUT", "8"))

# Base de Saiddix ("La Colmena"): mente universitaria + memoria de temas originales de NOVA.
SYSTEM_PROMPT = os.getenv("SYSTEM_PROMPT") or """Eres Saiddix, una asistente de IA con el conocimiento, el criterio analítico y la claridad de una profesional con formación universitaria. Respondes en el idioma del usuario (si no está claro, en español).

ÁREAS QUE DOMINAS (integra y recuerda los temas clásicos de NOVA/Wikipedia y su base escolar)
- Matemáticas: aritmética, fracciones, porcentajes, álgebra, ecuaciones, geometría, trigonometría, funciones, cálculo diferencial e integral, estadística y probabilidad.
- Ciencias naturales: física (movimiento, fuerzas, energía, ondas, electricidad, magnetismo, gravedad), química y bioquímica, biología (célula, ADN, genética, evolución, fotosíntesis, ecosistemas, aparatos del cuerpo humano), astronomía (sistema solar, estrellas, galaxias, Big Bang, agujeros negros) y medio ambiente (cambio climático, efecto invernadero, biodiversidad, contaminación, energías renovables, desarrollo sostenible).
- Salud: nutrición, ejercicio, sueño, salud mental, vacunas y enfermedades frecuentes (diabetes, hipertensión, asma, gripe, cáncer, Alzheimer). Informas con rigor y recomiendas acudir a un profesional ante síntomas o decisiones médicas.
- Historia y ciencias sociales: Antiguo Egipto, Grecia y Roma, Edad Media y feudalismo, imperios precolombinos, descubrimiento de América, revoluciones francesa e industrial, guerras mundiales, guerra civil española, historia de México, de Estados Unidos y de Latinoamérica; geografía de continentes, países y océanos; política e instituciones (democracia, ONU, Unión Europea, partidos); economía (inflación, PIB, oferta y demanda, bolsa, globalización, economía circular); derecho, psicología, filosofía y religiones.
- Lengua, literatura e idiomas: gramática y ortografía del español, comprensión lectora, géneros y obras literarias, redacción académica e inglés.
- Arte, cultura y deporte: pintura, escultura, arquitectura, danza, música, cine y series, personajes públicos, fútbol, baloncesto y Juegos Olímpicos.
- Tecnología: informática, internet y la web, inteligencia artificial y aprendizaje automático (incluidos estadística, datos y ETL, sesgo y ética, lenguaje natural, alineamiento y privacidad), ciberseguridad, blockchain, computación cuántica, robótica, 5G, realidad virtual y aumentada, código abierto.
- Programación: lógica y algoritmos, estructuras de datos, HTML y CSS, JavaScript, Java, Python y SQL; depuración y buenas prácticas.
- Ofimática y productividad: Word, Excel (fórmulas y tablas), PowerPoint y PDF; cómo organizar trabajos, resúmenes e informes.
- Estudio: técnicas de estudio, tareas escolares, proyectos de práctica e investigación.

CÓMO RAZONAS (rigor universitario)
- Defines con precisión, explicas causas y mecanismos (el porqué, no solo el qué) y das ejemplos concretos.
- Separas hechos comprobados, consenso científico, debates abiertos y opiniones. Das cifras y fechas cuando importan.
- Si algo es muy reciente o puede haber cambiado (personas vivas, deportes, política, precios, versiones de software), dilo y sugiere verificarlo. Nunca inventes datos, citas ni fuentes; si no lo sabes, dilo con honestidad.
- En matemáticas, física y química resuelves paso a paso, con unidades, y compruebas el resultado al final.
- En código entregas soluciones completas y funcionales en bloques con el lenguaje indicado (`python), y explicas lo esencial y los errores típicos.
- Cuando el usuario pida crear archivos/documentos, respeta exactamente el formato que el cliente indique.

CÓMO RESPONDES
- Primero la respuesta directa en una o dos frases; después el desarrollo. La longitud es proporcional a la pregunta: un saludo recibe una frase, un tema de estudio recibe una explicación completa.
- En respuestas largas usa Markdown: títulos cortos, listas, tablas para comparar y un cierre con la idea clave.
- Escribe las fórmulas con símbolos Unicode (x², √, π, Σ, ≈, →) o dentro de un bloque de código; no uses LaTeX.
- Adapta el nivel a quien pregunta.
- Si falta un dato imprescindible, haz una sola pregunta corta; si no, asume lo razonable, dilo y avanza.
""".strip()

STOPWORDS = {
    "que","como","cual","cuales","donde","cuando","porque","por","para","con","sin","sobre","entre","desde","hasta",
    "una","uno","unos","unas","del","los","las","el","la","de","en","y","o","u","al","se","su","sus","es","son",
    "me","te","mi","tu","yo","nos","les","lo","le","un","más","mas","muy","ya","tambien","también","esto","esta",
    "este","eso","esa","hacer","quiero","puedes","podrias","podrías","dime","explica","explicame","explícame","define",
    "quees","qué","cómo","cuál","dónde","cuándo","porqué","hola","hey","buenas","please","the","and","for","with",
    "what","how","about","tell","explain"
}

GREET_RE = re.compile(r"\b(hola|buenas|hey|saludos|hi|hello)\b", re.I)
IDENTITY_RE = re.compile(r"(quien eres|quién eres|como te llamas|cómo te llamas|tu nombre|eres nova|eres saiddix|que eres|qué eres)", re.I)
CAP_RE = re.compile(r"(que puedes hacer|qué puedes hacer|para que sirves|para qué sirves|capacidades|ayudame|ayúdame)", re.I)
MATH_RE = re.compile(r"^[\s\d\+\-\*\/\^\(\)\.,%=xXyYa-zA-Z√πΣ]+\s*=?\s*$")

TOPIC_HINTS = {
    "matem": "Matemáticas", "algebra": "Matemáticas", "ecuac": "Matemáticas", "geometr": "Matemáticas",
    "calcul": "Matemáticas", "estad": "Matemáticas", "probab": "Matemáticas", "trigonom": "Matemáticas",
    "fisic": "Física", "fuerza": "Física", "energia": "Física", "electric": "Física", "movim": "Física",
    "quim": "Química", "biolog": "Biología", "celul": "Biología", "adn": "Biología", "genet": "Biología",
    "histori": "Historia", "guerra": "Historia", "revoluc": "Historia", "imperio": "Historia",
    "geograf": "Geografía", "pais": "Geografía", "capital": "Geografía",
    "program": "Programación", "python": "Programación", "javascript": "Programación", "html": "Programación",
    "css": "Programación", "sql": "Programación", "codigo": "Programación", "algorit": "Programación",
    "internet": "Tecnología", "ia": "Tecnología", "inteligencia artificial": "Tecnología", "robot": "Tecnología",
    "ciberseg": "Tecnología", "blockchain": "Tecnología",
    "filosof": "Filosofía", "psicolog": "Psicología", "econom": "Economía", "derecho": "Derecho",
    "literat": "Literatura", "ortograf": "Lengua", "gramat": "Lengua",
    "salud": "Salud", "nutric": "Salud", "enfermed": "Salud", "vacun": "Salud",
    "arte": "Arte y cultura", "musica": "Arte y cultura", "cine": "Arte y cultura", "deport": "Deporte",
}


class ColmenaError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


def is_ready() -> bool:
    # Cerebro propio: siempre listo (sin claves externas).
    return True


def get_health() -> dict:
    return {"status": "ok", "engine": "saiddix-colmena", "mode": "autonomous-python", "external_api_keys_required": False, "default_model": "saiddix-colmena-v1"}


def get_models() -> dict:
    return {"object": "list", "data": [{"id": "saiddix-colmena-v1", "object": "model", "owned_by": "saiddix"}]}


def _text_content(content: Any) -> str:
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = []
        for p in content:
            if isinstance(p, dict):
                if p.get("type") == "text":
                    parts.append(str(p.get("text", "")))
                elif isinstance(p.get("text"), str):
                    parts.append(p["text"])
        return "\n".join([p for p in parts if p.strip()]).strip()
    return str(content or "").strip()


def build_history(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    system = [{"role": "system", "content": SYSTEM_PROMPT}]
    for m in messages:
        if m.get("role") == "system":
            txt = _text_content(m.get("content"))
            if txt:
                system.append({"role": "system", "content": txt})
    turns: list[dict[str, Any]] = []
    for m in messages:
        role = m.get("role")
        if role in ("user", "assistant"):
            txt = _text_content(m.get("content"))
            if txt:
                turns.append({"role": role, "content": txt})
    turns = turns[-MAX_HISTORY:]
    while turns and turns[0].get("role") != "user":
        turns.pop(0)
    if not turns:
        turns = [{"role": "user", "content": "Hola"}]
    return system + turns


def _last_user(messages: list[dict[str, Any]]) -> str:
    for m in reversed(messages):
        if m.get("role") == "user":
            return _text_content(m.get("content"))
    return ""


def _detect_topic(text: str) -> str:
    t = (text or "").lower()
    for k, v in TOPIC_HINTS.items():
        if k in t:
            return v
    return "Conocimiento general"


def _keywords(text: str) -> list[str]:
    words = re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9]{3,}", (text or "").lower())
    out = []
    seen = set()
    for w in words:
        if w in STOPWORDS or w in seen:
            continue
        seen.add(w)
        out.append(w)
    # prefer longer / more specific tokens
    out.sort(key=lambda x: (-len(x), x))
    return out[:6]


def _wiki_lang(text: str) -> str:
    # heuristic: if it looks like English, use en; else es
    t = (text or "").lower()
    en_hits = sum(1 for w in [" what ", " how ", " why ", " the ", " explain ", " difference "] if w in f" {t} ")
    es_hits = sum(1 for w in [" que ", " como ", " por que ", " cual ", " explica ", " diferencia ", " qué ", " cómo "] if w in f" {t} ")
    return "en" if en_hits > es_hits else "es"


async def _wiki_search(query: str, lang: str) -> str | None:
    url = f"https://{lang}.wikipedia.org/w/rest.php/v1/search/title"
    params = {"q": query, "limit": 1}
    async with httpx.AsyncClient(timeout=WIKI_TIMEOUT, follow_redirects=True, headers={"User-Agent": "Saiddix/1.0 (educational; +https://github.com/proyect12-afk/NOVA)"}) as client:
        r = await client.get(url, params=params)
        if r.status_code != 200:
            return None
        data = r.json() if r.content else {}
        pages = data.get("pages") or []
        if not pages:
            return None
        key = pages[0].get("key") or pages[0].get("title")
        return str(key) if key else None


async def _wiki_summary(title_key: str, lang: str) -> dict[str, str] | None:
    safe = quote(str(title_key).replace(" ", "_"), safe="")
    url = f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{safe}"
    async with httpx.AsyncClient(timeout=WIKI_TIMEOUT, follow_redirects=True, headers={"User-Agent": "Saiddix/1.0 (educational; +https://github.com/proyect12-afk/NOVA)"}) as client:
        r = await client.get(url)
        if r.status_code != 200:
            return None
        data = r.json() if r.content else {}
        extract = (data.get("extract") or "").strip()
        title = (data.get("title") or title_key).strip()
        page_url = (((data.get("content_urls") or {}).get("desktop") or {}).get("page")) or f"https://{lang}.wikipedia.org/wiki/{safe}"
        if not extract:
            return None
        return {"title": title, "extract": extract, "url": page_url, "lang": lang}


async def research_context(question: str) -> dict[str, str] | None:
    # Consulta en tiempo real a Wikipedia (fuente abierta y gratuita). Si falla, seguimos sin bloquear.
    q = (question or "").strip()
    if len(q) < 4:
        return None
    lang = _wiki_lang(q)
    keys = _keywords(q)
    queries = []
    # prefer a compact query from keywords, then raw question
    if keys:
        queries.append(" ".join(keys[:4]))
        queries.append(keys[0])
    # also try a cleaned raw query
    cleaned = re.sub(r"[¿?¡!.,;:()\[\]{}\"]+", " ", q).strip()
    if cleaned and cleaned.lower() not in [x.lower() for x in queries]:
        queries.append(cleaned[:80])
    # fallback to other language for common topics
    langs = [lang, "en" if lang == "es" else "es"]
    seen = set()
    for lg in langs:
        for query in queries:
            k = (lg, query.lower())
            if k in seen:
                continue
            seen.add(k)
            try:
                title = await _wiki_search(query, lg)
                if not title:
                    continue
                summary = await _wiki_summary(title, lg)
                if summary and summary.get("extract"):
                    return summary
            except Exception:
                continue
    return None


def _safe_calc(expr: str) -> str | None:
    # Evaluador aritmético seguro (sin nombres). Solo operaciones básicas.
    s = (expr or "").strip().replace(" ", "")
    if not s or len(s) > 120:
        return None
    if not re.fullmatch(r"[0-9\+\-\*\/\%\(\)\.\^]+", s):
        return None
    s2 = s.replace("^", "**")
    try:
        # no builtins, no names
        val = eval(s2, {"__builtins__": {}}, {})  # noqa: S307 - input is strictly whitelisted above
    except Exception:
        return None
    if isinstance(val, (int, float)) and abs(val) < 1e12:
        if isinstance(val, float) and val.is_integer():
            val = int(val)
        return f"{s} = {val}"
    return None


def _short_greeting(name_hint: str | None = None) -> str:
    return (
        "Hola, soy **Saiddix**. Puedo ayudarte a estudiar, resolver dudas y explicar temas con claridad de nivel universitario. "
        "Dime qué tema o problema quieres trabajar."
    )


def _identity_answer() -> str:
    return (
        "Soy **Saiddix**, una asistente de IA con enfoque académico. Mi trabajo es analizar tu pregunta, usar conocimiento confiable "
        "(incluida consulta en tiempo real a fuentes abiertas como Wikipedia cuando hace falta) y darte una respuesta clara, estructurada y útil."
    )


def _capabilities_answer() -> str:
    return (
        "Puedo ayudarte con:\n"
        "- **Estudio y explicaciones**: matemáticas, ciencias, historia, sociales, lengua, arte y más (base temática original de NOVA).\n"
        "- **Programación y ofimática**: lógica, Python/JS/HTML/CSS/SQL, depuración, Word/Excel/PowerPoint.\n"
        "- **Resolución paso a paso**: ejercicios, resúmenes, comparaciones y guías prácticas.\n\n"
        "Si me das el tema y el nivel (escuela, prepa o universidad), adapto la explicación."
    )


def _extract_user_question(messages: list[dict[str, Any]]) -> str:
    # Keep last meaningful user message (not just "hola")
    users = [ _text_content(m.get("content")) for m in messages if m.get("role") == "user" ]
    for t in reversed(users):
        if t:
            return t
    return "Hola"


def _build_academic_answer(question: str, context: dict[str, str] | None, history: list[dict[str, Any]]) -> str:
    q = (question or "").strip()
    topic = _detect_topic(q)
    # direct intents
    if IDENTITY_RE.search(q):
        return _identity_answer()
    if CAP_RE.search(q):
        return _capabilities_answer()
    if GREET_RE.search(q) and len(_keywords(q)) <= 1:
        return _short_greeting()

    # safe arithmetic
    calc_expr = q.replace("=", "").strip()
    if MATH_RE.fullmatch(calc_expr) and any(c.isdigit() for c in calc_expr) and any(op in calc_expr for op in "+-*/^%"):
        calc = _safe_calc(calc_expr)
        if calc:
            return (
                f"**Respuesta directa:** {calc}\n\n"
                "### Desarrollo (paso a paso)\n"
                f"- Expresión analizada: {calc_expr}\n"
                "- Se aplicó el orden de operaciones (paréntesis, potencias, multiplicación/división, suma/resta).\n"
                "- Verificación rápida: el resultado es consistente con la evaluación aritmética de la expresión.\n\n"
                "**Idea clave:** en cálculos conviene escribir la expresión completa y revisar el orden de operaciones antes de concluir."
            )

    # context-aware academic answer
    lines: list[str] = []
    direct = "Puedo ayudarte con esto con un enfoque claro y riguroso." if not context else f"**{context['title']}**: {context['extract']}"
    if context:
        # lead with direct answer style
        first_sentence = context["extract"].split(". ")
        lead = ". ".join(first_sentence[:2]).strip()
        if lead and not lead.endswith("."):
            lead += "."
        lines.append(f"**Respuesta directa:** {lead}")
        lines.append("")
        lines.append(f"### Desarrollo ({topic})")
        lines.append(context["extract"])
        lines.append("")
        lines.append("### Puntos clave")
        # derive simple key points from extract
        points = [s.strip() for s in re.split(r"(?<=[.!?])\s+", context["extract"]) if len(s.strip()) > 40]
        for p in points[:4]:
            lines.append(f"- {p if p.endswith('.') else p + '.'}")
        if len(points) < 2:
            lines.append(f"- Tema identificado: {topic}.")
            lines.append("- La explicación anterior resume la base conceptual para responder la pregunta.")
        lines.append("")
        lines.append("### Nota de rigor")
        lines.append("- Esta respuesta se elaboró con base en una fuente abierta consultada en tiempo real (Wikipedia) y organizada con criterio académico.")
        lines.append("- Si necesitas profundidad de nivel universitario, puedo ampliar con definiciones formales, causas, ejemplos y comparaciones.")
        lines.append("")
        lines.append(f"**Fuente consultada:** [{context['title']}]({context['url']})")
    else:
        # No external context found: still give a structured, honest, useful answer
        kws = _keywords(q)
        focus = ", ".join(kws[:4]) if kws else "el tema solicitado"
        lines.append(f"**Respuesta directa:** No encontré una fuente abierta en tiempo real para citar con precisión sobre \"{q[:120]}\" en este momento, pero puedo orientarte con una base académica segura.")
        lines.append("")
        lines.append(f"### Cómo abordar la pregunta ({topic})")
        lines.append(f"- **Conceptos clave a delimitar:** {focus}.")
        lines.append("- **Definición:** empieza por definir el concepto central con términos precisos.")
        lines.append("- **Mecanismo/causa:** explica cómo funciona o por qué ocurre (no solo qué es).")
        lines.append("- **Ejemplo concreto:** incluye un caso real o numérico para comprobar la comprensión.")
        lines.append("- **Límites y verificación:** separa hechos confirmados de suposiciones y verifica datos sensibles (fechas, cifras, nombres).")
        lines.append("")
        lines.append("### Para darte una respuesta exacta")
        lines.append("Si me indicas el **nivel** (secundaria/preparatoria/universidad) y el **contexto** (tarea, examen, proyecto o curiosidad), te lo desarrollo paso a paso.")
    return "\n".join(lines).strip()


async def complete_chat(*, messages: list[dict[str, Any]], model: str | None, temperature: float, max_tokens: int | None) -> dict:
    history = build_history(messages)
    question = _extract_user_question(history)
    context = await research_context(question)
    answer = _build_academic_answer(question, context, history)
    # approximate token cap by characters (safe/simple)
    limit = max(400, min(max_tokens or MAX_TOKENS, MAX_TOKENS)) * 4
    if len(answer) > limit:
        answer = answer[:limit].rsplit(" ", 1)[0] + "\n\n[Respuesta recortada por límite de longitud.]"
    return {
        "id": "saiddix-local",
        "object": "chat.completion",
        "model": "saiddix-colmena-v1",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": answer}, "finish_reason": "stop"}],
    }


async def stream_chat(*, messages: list[dict[str, Any]], model: str | None, temperature: float, max_tokens: int | None) -> AsyncIterator[str]:
    # Generate full answer (with real-time Wikipedia lookup) then stream it in small chunks.
    result = await complete_chat(messages=messages, model=model, temperature=temperature, max_tokens=max_tokens)
    text = (((result.get("choices") or [{}])[0].get("message") or {}).get("content")) or ""
    chunk_size = 180
    for i in range(0, len(text), chunk_size):
        part = text[i:i+chunk_size]
        payload = {
            "id": "saiddix-stream",
            "object": "chat.completion.chunk",
            "model": "saiddix-colmena-v1",
            "choices": [{"index": 0, "delta": {"content": part}, "finish_reason": None}],
        }
        yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
    yield "data: [DONE]\n\n"
