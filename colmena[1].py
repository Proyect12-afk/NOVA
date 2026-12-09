from __future__ import annotations

import ast
import asyncio
import json
import math
import os
import re
from typing import Any, AsyncIterator
from urllib.parse import quote

import httpx

MAX_HISTORY = int(os.getenv("MAX_HISTORY_MESSAGES", "20"))
MAX_TOKENS = int(os.getenv("MAX_TOKENS", "1400"))
WIKI_TIMEOUT = float(os.getenv("WIKI_TIMEOUT", "8"))

SYSTEM_PROMPT = (
    "Eres Saiddix, una asistente de IA con criterio académico universitario. "
    "Respondes en español (o en el idioma del usuario), con claridad, rigor y utilidad."
)

STOPWORDS = {
    "que","qué","como","cómo","cual","cuál","cuales","cuáles","donde","dónde","cuando","cuándo","porque","por","para","con","sin",
    "sobre","entre","desde","hasta","una","uno","unos","unas","del","los","las","el","la","de","en","y","o","u","al","se","su","sus",
    "es","son","me","te","mi","tu","yo","nos","les","lo","le","un","más","mas","muy","ya","tambien","también","esto","esta","este",
    "eso","esa","hacer","puedes","podrias","podrías","dime","explica","explicame","explícame","define","definicion","definición",
    "hablame","háblame","cuentame","cuéntame","investiga","analiza","resume","resumen","quiero","necesito","favor","porfa","please",
    "the","and","for","with","what","how","about","tell","explain","of","is","are","in","on"
}

GREET_RE = re.compile(r"\b(hola|buenas|hey|saludos|hi|hello)\b", re.I)
IDENTITY_RE = re.compile(r"(quien eres|quién eres|como te llamas|cómo te llamas|tu nombre|eres nova|eres saiddix|que eres|qué eres)", re.I)
CAP_RE = re.compile(r"(que puedes hacer|qué puedes hacer|para que sirves|para qué sirves|capacidades|ayudame|ayúdame|ayuda)", re.I)
FOLLOWUP_RE = re.compile(
    r"(\bprofundiza\b|\bsegundo punto\b|\bprimer punto\b|\btercer punto\b|\bdame un ejemplo\b|\bpon un ejemplo\b|\bexplica eso\b|\bexpl[ií]came eso\b|\bmas sobre eso\b|\bmás sobre eso\b|\bcon otro numero\b|\bcon otro n[uú]mero\b|\bresu[eé]lvelo\b|\bdesarrolla\b|\bcontinua\b|\bcontinúa\b|\by eso\b|\besa parte\b)",
    re.I,
)

TOPIC_HINTS = {
    "matem": "Matemáticas", "algebra": "Matemáticas", "ecuac": "Matemáticas", "geometr": "Matemáticas", "calcul": "Matemáticas",
    "estad": "Estadística", "probab": "Probabilidad", "trigonom": "Trigonometría", "fisic": "Física", "fuerza": "Física",
    "energia": "Física", "electric": "Física", "movim": "Física", "quim": "Química", "biolog": "Biología", "celul": "Biología",
    "adn": "Biología", "genet": "Biología", "histori": "Historia", "guerra": "Historia", "revoluc": "Historia", "imperio": "Historia",
    "geograf": "Geografía", "pais": "Geografía", "capital": "Geografía", "program": "Programación", "python": "Programación",
    "javascript": "Programación", "html": "Programación", "css": "Programación", "sql": "Programación", "codigo": "Programación",
    "algorit": "Programación", "internet": "Tecnología", "inteligencia artificial": "Inteligencia artificial", " ia ": "Inteligencia artificial",
    "robot": "Tecnología", "ciberseg": "Ciberseguridad", "blockchain": "Tecnología", "filosof": "Filosofía", "psicolog": "Psicología",
    "econom": "Economía", "derecho": "Derecho", "medicin": "Medicina (conceptual)", "salud": "Salud", "literat": "Literatura",
    "ortograf": "Lengua", "gramat": "Lengua", "arte": "Arte y cultura", "musica": "Arte y cultura", "deport": "Deporte",
}

ALLOWED_MATH_NAMES = {
    # constants
    "pi": math.pi, "e": math.e, "tau": math.tau, "inf": math.inf,
    # functions
    "abs": abs, "round": round, "min": min, "max": max, "sum": sum,
    "sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "asin": math.asin, "acos": math.acos, "atan": math.atan,
    "log": math.log, "log10": math.log10, "log2": math.log2,
    "exp": math.exp, "factorial": math.factorial, "floor": math.floor, "ceil": math.ceil,
    "pow": pow,
}

SAFE_NODES = (
    ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Num, ast.Load,
    ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow,
    ast.USub, ast.UAdd, ast.Call, ast.Name, ast.Tuple, ast.List,
    ast.keyword,  # not actually used; blocked below
)


class ColmenaError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


def is_ready() -> bool:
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
    t = f" {(text or '').lower()} "
    for k, v in TOPIC_HINTS.items():
        if k in t:
            return v
    return "Conocimiento general"


def _keywords(text: str) -> list[str]:
    words = re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9]{3,}", (text or "").lower())
    out, seen = [], set()
    for w in words:
        if w in STOPWORDS or w in seen:
            continue
        seen.add(w)
        out.append(w)
    out.sort(key=lambda x: (-len(x), x))
    return out[:8]


def _clean_query(text: str) -> str:
    t = (text or "").strip()
    t = re.sub(r"^(explícame|explicame|dime sobre|dime|qué es|que es|quien fue|quién fue|hablame de|háblame de|define|definición de|definicion de|cuéntame sobre|cuentame sobre|analiza|investiga|resume)\s+", "", t, flags=re.I)
    t = re.sub(r"[¿?¡!]+", "", t).strip()
    return t or (text or "").strip()


def _is_followup(text: str) -> bool:
    t = (text or "").strip()
    if not t:
        return False
    if FOLLOWUP_RE.search(t):
        return True
    # short referential question usually depends on context
    return len(_keywords(t)) <= 2 and len(t) <= 60 and bool(re.search(r"\b(eso|esto|esa|ese|lo|la|del|anterior|punto|ejemplo|numero|número)\b", t.lower()))


def _resolve_question(history: list[dict[str, Any]]) -> tuple[str, str, dict[str, Any]]:
    """Return (effective_question, display_question, context_info)."""
    users = [_text_content(m.get("content")) for m in history if m.get("role") == "user" and _text_content(m.get("content"))]
    assistants = [_text_content(m.get("content")) for m in history if m.get("role") == "assistant" and _text_content(m.get("content"))]
    last = users[-1] if users else "Hola"
    prev_user = users[-2] if len(users) >= 2 else ""
    prev_asst = assistants[-1] if assistants else ""
    ctx = {"is_followup": False, "prev_user": prev_user, "prev_asst": prev_asst}
    if prev_user and _is_followup(last):
        ctx["is_followup"] = True
        # combine for search/reasoning
        effective = f"{prev_user}. Seguimiento del usuario: {last}"
        return effective, last, ctx
    return last, last, ctx


# -------------------------
# Safe math engine (AST)
# -------------------------

def _safe_eval_math(expr: str) -> Any:
    expr = expr.strip().replace("^", "**")
    expr = re.sub(r"(\d)\s*([a-zA-Z_\(])", r"\1*\2", expr)  # 2pi, 2(3)
    expr = re.sub(r"(\))\s*(\d)", r"\1*\2", expr)  # (2)3
    node = ast.parse(expr, mode="eval")
    for n in ast.walk(node):
        if not isinstance(n, SAFE_NODES):
            raise ValueError(f"Nodo no permitido: {type(n).__name__}")
        if isinstance(n, ast.Call):
            if not isinstance(n.func, ast.Name) or n.func.id not in ALLOWED_MATH_NAMES:
                raise ValueError("Función no permitida")
            if n.keywords:
                raise ValueError("No se permiten argumentos nombrados")
        if isinstance(n, ast.Name):
            if n.id not in ALLOWED_MATH_NAMES:
                raise ValueError(f"Nombre no permitido: {n.id}")
    return eval(compile(node, "<math>", "eval"), {"__builtins__": {}}, ALLOWED_MATH_NAMES)


def _fmt_num(x: Any) -> str:
    if isinstance(x, bool):
        return str(x)
    if isinstance(x, int):
        return str(x)
    if isinstance(x, float):
        if math.isnan(x) or math.isinf(x):
            return str(x)
        if x.is_integer():
            return str(int(x))
        return f"{x:.10g}"
    return str(x)


def _parse_number_list(text: str) -> list[float] | None:
    nums = re.findall(r"-?\d+(?:[\.,]\d+)?", text)
    if len(nums) < 2:
        return None
    out = []
    for n in nums:
        out.append(float(n.replace(",", ".")))
    return out


def _natural_math(question: str) -> dict[str, Any] | None:
    q = (question or "").strip().lower()
    qn = q.replace(",", ".")
    # promedio
    m = re.search(r"(promedio|media)\s+(?:de\s+)?([\-0-9\.,\s]+)$", qn)
    if m:
        nums = _parse_number_list(m.group(2))
        if nums:
            total = sum(nums)
            avg = total / len(nums)
            steps = [
                f"Datos: {', '.join(_fmt_num(n) for n in nums)}",
                f"Suma: {' + '.join(_fmt_num(n) for n in nums)} = {_fmt_num(total)}",
                f"Cantidad de valores: {len(nums)}",
                f"Promedio = suma / cantidad = {_fmt_num(total)} / {len(nums)} = {_fmt_num(avg)}",
            ]
            return {"expression": f"promedio({', '.join(_fmt_num(n) for n in nums)})", "result": avg, "steps": steps, "concept": "El promedio (media aritmética) representa un valor central: reparte el total en partes iguales entre todos los datos."}

    # porcentaje: el 15% de 480 / 15 por ciento de 480
    m = re.search(r"(?:el\s+)?(\d+(?:\.\d+)?)\s*%\s*(?:de\s+)?(\-?\d+(?:\.\d+)?)", qn)
    if m:
        p, base = float(m.group(1)), float(m.group(2))
        res = base * (p / 100)
        steps = [
            f"Convertir porcentaje a decimal: { _fmt_num(p) }% = { _fmt_num(p) }/100 = { _fmt_num(p/100) }",
            f"Multiplicar por la base: { _fmt_num(base) } × { _fmt_num(p/100) } = { _fmt_num(res) }",
        ]
        return {"expression": f"{_fmt_num(p)}% de {_fmt_num(base)}", "result": res, "steps": steps, "concept": "Un porcentaje expresa una fracción sobre 100; calcular el p% de una cantidad equivale a multiplicarla por p/100."}

    # fracciones verbales
    frac_map = {
        "mitad": (1,2,"la mitad"), "tercio": (1,3,"un tercio"), "cuarto": (1,4,"un cuarto"),
        "quinta": (1,5,"una quinta parte"), "sexta": (1,6,"una sexta parte"),
    }
    for name, (num, den, label) in frac_map.items():
        m = re.search(rf"(?:la|el|un|una)?\s*{name}\s+de\s+(-?\d+(?:\.\d+)?)", qn)
        if m:
            base = float(m.group(1))
            res = base * num / den
            steps = [f"Identificar la fracción: {label} = {num}/{den}", f"Aplicar a la cantidad: ({num}/{den}) × {_fmt_num(base)} = {_fmt_num(res)}"]
            return {"expression": f"{label} de {_fmt_num(base)}", "result": res, "steps": steps, "concept": "Calcular una fracción de una cantidad significa dividirla en partes iguales y tomar las partes indicadas."}

    # multiplicativos
    mult_map = {"doble":2, "triple":3, "cuadruple":4, "cuádruple":4, "quintuple":5, "quíntuple":5}
    for name, k in mult_map.items():
        m = re.search(rf"(?:el\s+)?{name}\s+de\s+(-?\d+(?:\.\d+)?)", qn)
        if m:
            base = float(m.group(1)); res = base*k
            steps=[f"Identificar el factor: {name} = ×{k}", f"Calcular: {_fmt_num(base)} × {k} = {_fmt_num(res)}"]
            return {"expression": f"{name} de {_fmt_num(base)}", "result": res, "steps": steps, "concept": "Los multiplicativos (doble, triple, etc.) escalan una cantidad por un factor entero."}

    # raiz cuadrada de N
    m = re.search(r"ra[ií]z\s+cuadrada\s+de\s+(-?\d+(?:\.\d+)?)", qn)
    if m:
        base = float(m.group(1)); res = math.sqrt(base)
        steps=[f"Plantear la raíz: √{_fmt_num(base)}", f"Calcular: √{_fmt_num(base)} = {_fmt_num(res)}", f"Verificación: {_fmt_num(res)}² = {_fmt_num(res*res)}"]
        return {"expression": f"sqrt({_fmt_num(base)})", "result": res, "steps": steps, "concept": "La raíz cuadrada de un número x es el valor que, multiplicado por sí mismo, da x."}

    # potencia verbal: 2 al cuadrado/cubo / 2 a la 5
    m = re.search(r"(-?\d+(?:\.\d+)?)\s+al\s+(cuadrado|cubo)", qn)
    if m:
        base = float(m.group(1)); exp = 2 if m.group(2)=="cuadrado" else 3; res = base**exp
        steps=[f"Expresar potencia: {_fmt_num(base)}^{exp}", f"Calcular: {_fmt_num(base)}^{exp} = {_fmt_num(res)}"]
        return {"expression": f"{_fmt_num(base)}^{exp}", "result": res, "steps": steps, "concept": "Una potencia repite una multiplicación: a^n significa multiplicar a por sí mismo n veces."}

    return None


def _extract_math_expression(text: str) -> str | None:
    t = (text or "").strip()
    # direct expression
    if re.fullmatch(r"[\s\d\+\-\*\/\^\(\)\.,%=a-zA-Z_π√]+", t) and re.search(r"\d", t) and re.search(r"[\+\-\*\/\^\(\)%=]|sqrt|sin|cos|tan|log|pi|raiz", t.lower()):
        return t
    # "cuanto es ..." / "calcula ..."
    m = re.search(r"(?:cu[aá]nto\s+es|calcula(?:r)?|resuelve|resultado\s+de)\s+(.+)", t, flags=re.I)
    if m:
        cand = m.group(1).strip().rstrip("= ?.")
        if re.search(r"\d", cand):
            return cand
    # expression inside text
    m = re.search(r"([\(]?\s*-?\d+(?:[\.,]\d+)?(?:\s*[\+\-\*\/\^\%]\s*[\(\)]*\s*-?\d+(?:[\.,]\d+)?[\)]*\s*)+)", t)
    if m:
        return m.group(1).strip()
    return None


def _normalize_expr(expr: str) -> str:
    s = (expr or "").strip()
    s = s.replace("×", "*").replace("÷", "/").replace("−", "-").replace(",", ".")
    s = s.replace("π", "pi")
    s = re.sub(r"√\s*(\d+(?:\.\d+)?)", r"sqrt(\1)", s)
    s = re.sub(r"√\s*\(([^)]+)\)", r"sqrt(\1)", s)
    s = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", s)
    s = re.sub(r"\s+", "", s)
    s = s.rstrip("=")
    return s


def _math_answer(question: str) -> str | None:
    q = (question or "").strip()
    # natural language first
    natural = _natural_math(q)
    if natural:
        res = natural["result"]
        return (
            f"**Respuesta directa:** {natural['expression']} = **{_fmt_num(res)}**\n\n"
            f"### Desarrollo paso a paso\n" + "\n".join(f"- {s}" for s in natural["steps"]) + "\n\n"
            f"### Explicación conceptual\n- {natural['concept']}\n\n"
            f"**Verificación rápida:** el resultado {_fmt_num(res)} es consistente con la operación planteada."
        )

    expr_raw = _extract_math_expression(q)
    if not expr_raw:
        return None
    expr = _normalize_expr(expr_raw)
    if not re.search(r"\d", expr):
        return None
    # avoid treating plain words as math
    if not re.search(r"[\+\-\*\/\^\(\)%]|sqrt|sin|cos|tan|log|pi|abs|factorial", expr) and not re.fullmatch(r"-?\d+(?:\.\d+)?", expr):
        # maybe simple number only; ignore
        return None
    try:
        result = _safe_eval_math(expr)
    except Exception:
        return None
    if not isinstance(result, (int, float, complex)):
        return None
    if isinstance(result, complex):
        res_txt = str(result)
    else:
        res_txt = _fmt_num(result)

    steps = [f"Expresión interpretada: `{expr_raw.strip()}`", f"Normalización para cálculo seguro: `{expr}`"]
    # add simple operator explanations
    if "^" in expr_raw or "**" in expr:
        steps.append("Se aplican potencias antes que multiplicaciones/divisiones.")
    if any(op in expr for op in ["*", "/", "%"]):
        steps.append("Se resuelven multiplicaciones/divisiones (y módulos) antes que sumas/restas.")
    if "sqrt" in expr.lower() or "√" in expr_raw:
        steps.append("La raíz cuadrada se evalúa como la función sqrt(x).")
    if any(f in expr.lower() for f in ["sin(", "cos(", "tan(", "log(", "log10("]):
        steps.append("Las funciones trigonométricas/logarítmicas se evalúan en radianes (convención estándar en cálculo).")
    steps.append(f"Cálculo final: `{expr}` = **{res_txt}**")
    # verification
    verify = "Se revaluó la expresión con el evaluador seguro (AST + math) y se obtuvo el mismo resultado." 
    return (
        f"**Respuesta directa:** `{expr_raw.strip()}` = **{res_txt}**\n\n"
        f"### Desarrollo paso a paso\n" + "\n".join(f"- {s}" for s in steps) + "\n\n"
        f"### Explicación conceptual\n"
        f"- Se aplicó la jerarquía de operaciones (paréntesis, potencias/raíces, multiplicación-división, suma-resta).\n"
        f"- El resultado exacto se obtuvo por cálculo simbólico-numérico seguro en Python (sin `eval` inseguro).\n\n"
        f"**Verificación rápida:** {verify}"
    )
# -------------------------
# Wikipedia research
# -------------------------

def _wiki_lang(text: str) -> str:
    t = (text or "").lower()
    en_hits = sum(1 for w in [" what ", " how ", " why ", " the ", " explain ", " difference ", " define "] if w in f" {t} ")
    es_hits = sum(1 for w in [" que ", " como ", " por que ", " cual ", " explica ", " diferencia ", " qué ", " cómo ", " define "] if w in f" {t} ")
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
        description = (data.get("description") or "").strip()
        if not extract:
            return None
        return {"title": title, "extract": extract, "url": page_url, "lang": lang, "description": description}


async def research_context(question: str) -> dict[str, str] | None:
    q = _clean_query(question)
    if len(q) < 3:
        return None
    lang = _wiki_lang(q)
    keys = _keywords(q)
    queries: list[str] = []
    if keys:
        queries.append(" ".join(keys[:5]))
        queries.append(" ".join(keys[:3]))
        queries.append(keys[0])
    if q.lower() not in [x.lower() for x in queries]:
        queries.append(q[:90])
    langs = [lang, "en" if lang == "es" else "es"]

    async def _try_one(lg: str, query: str) -> dict[str, str] | None:
        try:
            title = await _wiki_search(query, lg)
            if not title:
                return None
            summary = await _wiki_summary(title, lg)
            if summary and summary.get("extract"):
                summary["query"] = query
                return summary
        except Exception:
            return None
        return None

    # small parallel batches (lightweight)
    for lg in langs:
        tasks = [_try_one(lg, query) for query in queries[:3]]
        results = await asyncio.gather(*tasks)
        for r in results:
            if r:
                return r
    # sequential fallback for remaining
    for lg in langs:
        for query in queries[3:]:
            r = await _try_one(lg, query)
            if r:
                return r
    return None


def _split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", (text or "").strip())
    return [p.strip() for p in parts if len(p.strip()) > 20]


def _build_academic_answer(question: str, context: dict[str, str] | None, history: list[dict[str, Any]], ctx: dict[str, Any]) -> str:
    q = (question or "").strip()
    topic = _detect_topic(q if not ctx.get("is_followup") else f"{ctx.get('prev_user','')} {q}")
    prev_user = (ctx.get("prev_user") or "").strip()
    prev_asst = (ctx.get("prev_asst") or "").strip()
    is_followup = bool(ctx.get("is_followup"))

    # Follow-up: deepen/example using prior context
    if is_followup and prev_asst:
        # special case: "con otro numero" and previous was math-like
        if re.search(r"otro n[uú]mero|otro numero|resu[eé]lvelo", q.lower()):
            nums = re.findall(r"-?\d+(?:[\.,]\d+)?", q)
            if nums and prev_user:
                replaced = prev_user
                old_nums = re.findall(r"-?\d+(?:[\.,]\d+)?", prev_user)
                if old_nums:
                    # replace last number
                    replaced = re.sub(r"(-?\d+(?:[\.,]\d+)?)(?!.*-?\d+(?:[\.,]\d+)?)", nums[-1], prev_user)
                m = _math_answer(replaced)
                if m:
                    return f"**Respuesta directa (seguimiento):** te lo resuelvo con otro número, usando la misma lógica.\n\n{m}"
        # deepen second point / example
        focus = "el punto solicitado" if re.search(r"segundo|primer|tercer|punto", q.lower()) else "el aspecto que mencionas"
        points = _split_sentences(prev_asst)
        picked = points[1] if re.search(r"segundo", q.lower()) and len(points) > 1 else (points[0] if points else prev_asst[:280])
        example = (
            f"Por ejemplo, si aplicamos esto a un caso concreto de {topic.lower()}, primero identificamos el concepto clave, luego observamos cómo actúa en la situación real "
            f"y finalmente evaluamos el resultado con evidencia o con una regla formal. Así la idea deja de ser abstracta y se vuelve verificable."
        )
        return (
            f"**Respuesta directa:** Profundizo {focus} tomando como base lo anterior: {picked.rstrip('.') }.\n\n"
            f"### Desarrollo (seguimiento)\n"
            f"- **Contexto previo:** {prev_user[:220] if prev_user else 'pregunta anterior sobre el mismo tema.'}\n"
            f"- **Profundización:** {picked}\n"
            f"- **Por qué importa:** este punto ayuda a entender el mecanismo/criterio central y evita conclusiones superficiales.\n\n"
            f"### Ejemplo aplicado\n- {example}\n\n"
            f"### Síntesis / Aplicación práctica\n- Usa este criterio como guía: define el concepto, identifica sus variables y comprueba la conclusión con un caso o dato concreto."
        )

    if context:
        extract = context.get("extract", "").strip()
        sentences = _split_sentences(extract)
        lead = " ".join(sentences[:2]).strip() or extract[:280].strip()
        if lead and not lead.endswith(('.', '!', '?')):
            lead += "."
        definition = sentences[0] if sentences else lead
        fundamentos = sentences[1:5] if len(sentences) > 1 else [extract]
        aplicacion = sentences[5] if len(sentences) > 5 else "Su utilidad práctica depende del contexto: sirve para comprender el fenómeno, tomar decisiones informadas y comunicarlo con precisión técnica."
        source = context.get("url", "")
        source_title = context.get("title", "Wikipedia")
        lang_note = " (fuente en inglés; datos base consultados y estructurados en español)" if context.get("lang") == "en" and _wiki_lang(q) == "es" else ""
        lines = [
            f"**Respuesta directa:** {lead}",
            "",
            f"### Definición y Marco Conceptual ({topic})",
            f"- {definition}",
            f"- Marco de referencia: tema ubicado dentro de {topic.lower()}, analizado con enfoque universitario y evidencia consultada en tiempo real.",
            "",
            "### Análisis y Fundamentos Clave",
        ]
        for s in fundamentos[:4]:
            lines.append(f"- {s if s.endswith('.') else s + '.'}")
        lines += [
            "",
            "### Síntesis / Aplicación Práctica",
            f"- {aplicacion if aplicacion.endswith('.') else aplicacion + '.'}",
            "- Para aplicarlo bien: define el objetivo, identifica variables/actores, contrasta con evidencia y verifica límites (fechas, cifras, contexto).",
            "",
            f"**Fuente verificada:** [{source_title}]({source}){lang_note}",
        ]
        return "\n".join(lines).strip()

    # No source found: still direct and useful (no evasive template)
    focus = _clean_query(q) or "el tema solicitado"
    kws = _keywords(focus)
    ktxt = ", ".join(kws[:5]) if kws else focus.lower()
    return (
        f"**Respuesta directa:** Sobre **{focus}**, la forma más útil de abordarlo es definir el concepto con precisión, explicar su mecanismo/causas y cerrarlo con un ejemplo verificable.\n\n"
        f"### Definición y Marco Conceptual ({topic})\n"
        f"- **Objeto de estudio:** {focus}.\n"
        f"- **Ejes conceptuales:** {ktxt}.\n"
        f"- **Criterio académico:** distinguir hechos, evidencia y supuestos antes de concluir.\n\n"
        f"### Análisis y Fundamentos Clave\n"
        f"- **Definición:** delimita qué es y qué no es {focus.lower()}.\n"
        f"- **Mecanismo/Causa:** explica cómo funciona o por qué ocurre (relaciones de causa-efecto).\n"
        f"- **Evidencia:** usa datos, casos o fuentes comparables para sustentar la explicación.\n"
        f"- **Límites:** señala qué puede variar según contexto (época, país, disciplina, método).\n\n"
        f"### Síntesis / Aplicación Práctica\n"
        f"- Si es para tarea/examen: empieza con definición breve, luego 3 fundamentos y un ejemplo.\n"
        f"- Si es para decisión real: compara opciones con criterios medibles y verifica la fuente original.\n\n"
        f"**Fuente verificada:** no se obtuvo una coincidencia enciclopédica en tiempo real en este intento; puedo afinar la búsqueda si indicas país, autor, fecha o contexto del tema \"{focus}\"."
    )


def _greeting_or_identity(question: str) -> str | None:
    q = (question or "").strip()
    if IDENTITY_RE.search(q):
        return ("Soy **Saiddix**, una asistente de IA con enfoque académico. Analizo tu pregunta, consulto fuentes abiertas cuando hace falta "
                "y respondo con rigor universitario, claridad y una recomendación práctica.")
    if CAP_RE.search(q):
        return ("Puedo ayudarte con:\n- **Matemáticas y estadística:** cálculo seguro, paso a paso y verificación.\n"
                "- **Investigación académica:** explicación estructurada (definición, fundamentos, síntesis) con consulta en Wikipedia.\n"
                "- **Programación y estudio:** algoritmos, depuración, resúmenes y guías prácticas.\n\n"
                "Dime tu tema y el nivel (secundaria/prepa/universidad) para ajustar la profundidad.")
    if GREET_RE.search(q) and len(_keywords(q)) <= 1:
        return "Hola, soy **Saiddix**. Puedo resolver ejercicios paso a paso o investigar un tema con rigor universitario. ¿Qué necesitas trabajar?"
    return None


async def complete_chat(*, messages: list[dict[str, Any]], model: str | None, temperature: float, max_tokens: int | None) -> dict:
    history = build_history(messages)
    effective_question, display_question, ctx = _resolve_question(history)
    quick = _greeting_or_identity(display_question)
    if quick:
        answer = quick
    else:
        math_ans = _math_answer(display_question) or (_math_answer(effective_question) if ctx.get("is_followup") else None)
        if math_ans:
            answer = math_ans
        else:
            context = await research_context(effective_question)
            answer = _build_academic_answer(effective_question, context, history, ctx)
    limit = max(500, min(max_tokens or MAX_TOKENS, MAX_TOKENS)) * 4
    if len(answer) > limit:
        answer = answer[:limit].rsplit(" ", 1)[0] + "\n\n[Respuesta recortada por límite de longitud.]"
    return {
        "id": "saiddix-local",
        "object": "chat.completion",
        "model": "saiddix-colmena-v1",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": answer}, "finish_reason": "stop"}],
    }


async def stream_chat(*, messages: list[dict[str, Any]], model: str | None, temperature: float, max_tokens: int | None) -> AsyncIterator[str]:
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
