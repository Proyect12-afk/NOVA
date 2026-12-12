from __future__ import annotations

import ast
import asyncio
from collections import Counter, OrderedDict
import json
import math
import os
import re
import statistics
from typing import Any, AsyncIterator
from urllib.parse import quote

import httpx
import numpy as np

MAX_HISTORY = int(os.getenv("MAX_HISTORY_MESSAGES", "20"))
MAX_TOKENS = int(os.getenv("MAX_TOKENS", "1400"))
HTTP_TIMEOUT = float(os.getenv("WIKI_TIMEOUT", "6.5"))
CACHE_MAX_SIZE = int(os.getenv("CACHE_MAX_SIZE", "200"))
BRAIN_PATH = os.getenv("SAIDDIX_BRAIN_PATH", "saiddix_brain.npz")

SYSTEM_PROMPT = (
    "Eres Saiddix, una asistente de IA con red neuronal propia entrenada en español. "
    "Respondes con claridad, rigor académico y utilidad."
)

USER_AGENT = "Saiddix/3.1-AutoTrain (Render-Lightweight)"

SEED_TOPICS = [
    "Inteligencia artificial", "Programación", "Python", "Algoritmo", "Matemáticas",
    "Álgebra", "Estadística", "Física", "Química", "Biología", "ADN",
    "Historia universal", "Filosofía", "Psicología", "Economía", "Derecho",
    "Literatura", "Tecnología", "Ciberseguridad", "Internet", "Aprendizaje automático",
    "Red neuronal artificial", "Cálculo", "Geometría", "Astronomía", "Energía",
]

GREET_RE = re.compile(r"\b(hola|buenas|hey|saludos|hi|hello|buenos d[ií]as|buenas tardes|buenas noches)\b", re.I)
IDENTITY_RE = re.compile(r"(quien eres|quién eres|como te llamas|cómo te llamas|tu nombre|eres nova|eres saiddix|que eres|qué eres)", re.I)
CAP_RE = re.compile(r"(que puedes hacer|qué puedes hacer|para que sirves|para qué sirves|capacidades|ayudame|ayúdame|ayuda)", re.I)

ALLOWED_MATH_NAMES: dict[str, Any] = {
    "pi": math.pi, "e": math.e, "tau": math.tau, "inf": math.inf,
    "abs": abs, "round": round, "min": min, "max": max, "sum": sum,
    "sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "asin": math.asin, "acos": math.acos, "atan": math.atan,
    "log": math.log, "log10": math.log10, "log2": math.log2,
    "exp": math.exp, "factorial": math.factorial, "floor": math.floor, "ceil": math.ceil,
    "pow": pow,
}

SAFE_NODES = (
    ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Load,
    ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow,
    ast.USub, ast.UAdd, ast.Call, ast.Name, ast.Tuple, ast.List,
)


# ---------------------------------------------------------
# Motor Neuronal Auto-Entrenable en Render (< 60 MB RAM)
# ---------------------------------------------------------

class SaiddixNeuralBrain:
    def __init__(self, path: str = BRAIN_PATH):
        self.path = path
        self.loaded = False
        self.training = False
        self.E: np.ndarray | None = None
        self.W1: np.ndarray | None = None
        self.b1: np.ndarray | None = None
        self.W2: np.ndarray | None = None
        self.b2: np.ndarray | None = None
        self.itos: list[str] = []
        self.stoi: dict[str, int] = {}
        self.context_window = 4
        self._load(path)

    def _load(self, path: str) -> None:
        if not os.path.exists(path):
            return
        try:
            data = np.load(path, allow_pickle=True)
            self.E = data["E"].astype(np.float32)
            self.W1 = data["W1"].astype(np.float32)
            self.b1 = data["b1"].astype(np.float32)
            self.W2 = data["W2"].astype(np.float32)
            self.b2 = data["b2"].astype(np.float32)
            self.itos = [str(w) for w in data["vocab"].tolist()]
            self.stoi = {w: i for i, w in enumerate(self.itos)}
            self.context_window = int(data["context_window"][0])
            self.loaded = True
        except Exception:
            self.loaded = False

    def _tokenize(self, text: str) -> list[str]:
        return re.findall(r"[a-záéíóúüñ0-9]+|[.,;:!?¿¡()\-]", text.lower())

    async def auto_train_if_needed(self) -> None:
        """Descarga corpus ligero y entrena en segundo plano si no existe saiddix_brain.npz."""
        if self.loaded or self.training:
            return
        self.training = True
        try:
            texts: list[str] = []
            api_url = "https://es.wikipedia.org/w/api.php"
            client = _get_http_client()
            # Descarga en lotes pequeños para respetar CPU/RAM de Render Free
            for topic in SEED_TOPICS:
                try:
                    r = await client.get(
                        api_url,
                        params={
                            "action": "query",
                            "prop": "extracts",
                            "titles": topic,
                            "explaintext": 1,
                            "exchars": 3800,
                            "redirects": 1,
                            "format": "json",
                            "utf8": 1,
                        },
                    )
                    if r.status_code == 200:
                        pages = ((r.json().get("query") or {}).get("pages")) or {}
                        for page in pages.values():
                            ext = (page.get("extract") or "").strip()
                            if len(ext) > 250:
                                ext = re.sub(r"={2,}\s*([^=]+?)\s*={2,}", r"\n\1. ", ext)
                                texts.append(ext)
                except Exception:
                    pass
                await asyncio.sleep(0.05)

            corpus = "\n\n".join(texts)
            if len(corpus) < 2000:
                return

            # Ejecutar entrenamiento matricial en un hilo separado para no bloquear FastAPI
            await asyncio.to_thread(self._train_sync, corpus)
            self._load(self.path)
        finally:
            self.training = False

    def _train_sync(self, corpus: str) -> None:
        tokens = self._tokenize(corpus)
        vocab_size = 3200
        embed_dim = 40
        context_window = 4
        hidden_dim = 80
        epochs = 6
        lr = 0.045
        batch_size = 256

        counts = Counter(tokens)
        most_common = counts.most_common(vocab_size - 2)
        itos = ["<PAD>", "<UNK>"] + [w for w, _ in most_common]
        stoi = {w: i for i, w in enumerate(itos)}
        V = len(itos)

        ids = np.array([stoi.get(t, 1) for t in tokens], dtype=np.int32)
        if len(ids) <= context_window + 1:
            return

        X = np.array([ids[i : i + context_window] for i in range(len(ids) - context_window)], dtype=np.int32)
        Y = np.array([ids[i + context_window] for i in range(len(ids) - context_window)], dtype=np.int32)
        N = len(X)

        rng = np.random.default_rng(42)
        in_dim = context_window * embed_dim
        E = rng.normal(0, 0.08, size=(V, embed_dim)).astype(np.float32)
        W1 = rng.normal(0, math.sqrt(2.0 / in_dim), size=(in_dim, hidden_dim)).astype(np.float32)
        b1 = np.zeros(hidden_dim, dtype=np.float32)
        W2 = rng.normal(0, math.sqrt(2.0 / hidden_dim), size=(hidden_dim, V)).astype(np.float32)
        b2 = np.zeros(V, dtype=np.float32)

        for epoch in range(epochs):
            perm = rng.permutation(N)
            X_shuf = X[perm]
            Y_shuf = Y[perm]
            current_lr = lr * (0.92 ** epoch)

            for start in range(0, N, batch_size):
                xb = X_shuf[start : start + batch_size]
                yb = Y_shuf[start : start + batch_size]
                B = len(xb)

                emb = E[xb].reshape(B, in_dim)
                h1 = np.tanh(emb @ W1 + b1)
                logits = h1 @ W2 + b2

                logits -= np.max(logits, axis=1, keepdims=True)
                exp_l = np.exp(logits)
                probs = exp_l / np.sum(exp_l, axis=1, keepdims=True)

                dlogits = probs
                dlogits[np.arange(B), yb] -= 1.0
                dlogits /= B

                dW2 = h1.T @ dlogits
                db2 = np.sum(dlogits, axis=0)

                dh1 = dlogits @ W2.T
                dz1 = dh1 * (1.0 - h1 * h1)

                dW1 = emb.T @ dz1
                db1 = np.sum(dz1, axis=0)
                demb = (dz1 @ W1.T).reshape(B, context_window, embed_dim)

                W2 -= current_lr * dW2
                b2 -= current_lr * db2
                W1 -= current_lr * dW1
                b1 -= current_lr * db1
                np.add.at(E, xb, -current_lr * demb)

        np.savez_compressed(
            self.path,
            E=E,
            W1=W1,
            b1=b1,
            W2=W2,
            b2=b2,
            vocab=np.array(itos, dtype=object),
            context_window=np.array([context_window], dtype=np.int32),
        )

    def generate(self, prompt: str, max_new_tokens: int = 60, temperature: float = 0.72, top_k: int = 16) -> str:
        if not self.loaded or self.E is None or self.W1 is None or self.W2 is None:
            return ""

        tokens = self._tokenize(prompt)
        seed_tokens = [t for t in tokens if t in self.stoi and len(t) > 2]
        if not seed_tokens:
            seed_tokens = [t for t in tokens if t in self.stoi]
        if not seed_tokens:
            seed_tokens = ["la", "inteligencia", "artificial", "es"][: self.context_window]

        ctx_ids = [self.stoi.get(t, 1) for t in seed_tokens[-self.context_window :]]
        while len(ctx_ids) < self.context_window:
            ctx_ids.insert(0, 0)

        generated: list[str] = []
        rng = np.random.default_rng()
        temp = max(0.2, min(float(temperature or 0.72), 1.3))

        for _ in range(max_new_tokens):
            x = np.array(ctx_ids[-self.context_window :], dtype=np.int32)
            emb = self.E[x].reshape(1, -1)
            h1 = np.tanh(emb @ self.W1 + self.b1)
            logits = (h1 @ self.W2 + self.b2)[0]

            logits[0] = -1e9
            logits[1] = -1e9
            for prev_id in ctx_ids[-2:]:
                logits[prev_id] -= 1.8

            logits = logits / temp
            if 0 < top_k < len(logits):
                top_idx = np.argpartition(logits, -top_k)[-top_k:]
                top_logits = logits[top_idx]
                top_logits -= np.max(top_logits)
                probs = np.exp(top_logits)
                probs /= np.sum(probs)
                next_id = int(rng.choice(top_idx, p=probs))
            else:
                logits -= np.max(logits)
                probs = np.exp(logits)
                probs /= np.sum(probs)
                next_id = int(rng.choice(len(probs), p=probs))

            word = self.itos[next_id]
            generated.append(word)
            ctx_ids.append(next_id)

            if word in (".", "!", "?") and len(generated) >= 26:
                break

        out = ""
        for w in generated:
            if w in (".", ",", ";", ":", "!", "?", ")"):
                out += w
            elif out.endswith(("(", "¿", "¡")):
                out += w
            else:
                out += (" " + w) if out else w
        out = out.strip()
        if out:
            out = out[0].upper() + out[1:]
            if not out.endswith((".", "!", "?")):
                out += "."
        return out


_BRAIN = SaiddixNeuralBrain(BRAIN_PATH)


# ---------------------------------------------------------
# Infraestructura Render Free: Caché LRU y Pool HTTP
# ---------------------------------------------------------

class _LRUCache:
    def __init__(self, capacity: int = CACHE_MAX_SIZE):
        self.capacity = capacity
        self._data: OrderedDict[str, str] = OrderedDict()

    def get(self, key: str) -> str | None:
        if key not in self._data:
            return None
        self._data.move_to_end(key)
        return self._data[key]

    def set(self, key: str, value: str) -> None:
        if key in self._data:
            self._data.move_to_end(key)
        self._data[key] = value
        if len(self._data) > self.capacity:
            self._data.popitem(last=False)


_RESPONSE_CACHE = _LRUCache(CACHE_MAX_SIZE)
_HTTP_CLIENT: httpx.AsyncClient | None = None


def _get_http_client() -> httpx.AsyncClient:
    global _HTTP_CLIENT
    if _HTTP_CLIENT is None or _HTTP_CLIENT.is_closed:
        limits = httpx.Limits(max_keepalive_connections=5, max_connections=12)
        timeout = httpx.Timeout(HTTP_TIMEOUT, connect=3.0)
        _HTTP_CLIENT = httpx.AsyncClient(
            timeout=timeout,
            limits=limits,
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT},
        )
    return _HTTP_CLIENT


class ColmenaError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


def is_ready() -> bool:
    return True


def get_health() -> dict[str, Any]:
    return {
        "status": "ok",
        "engine": "saiddix-colmena-v3.1-autotrain",
        "mode": "neural-numpy-autonomous",
        "neural_weights_loaded": _BRAIN.loaded,
        "neural_training_in_progress": _BRAIN.training,
        "vocab_size": len(_BRAIN.itos),
        "external_api_keys_required": False,
        "default_model": "saiddix-neural-v3",
    }


def get_models() -> dict[str, Any]:
    return {
        "object": "list",
        "data": [{"id": "saiddix-neural-v3", "object": "model", "owned_by": "saiddix"}],
    }


def _text_content(content: Any) -> str:
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = [str(p.get("text", "")) for p in content if isinstance(p, dict) and p.get("text")]
        return "\n".join(p for p in parts if p.strip()).strip()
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


# ---------------------------------------------------------
# Motor Matemático AST (Precisión exacta)
# ---------------------------------------------------------

def _fmt_num(x: Any) -> str:
    if isinstance(x, (bool, int)):
        return str(x)
    if isinstance(x, float):
        if math.isnan(x) or math.isinf(x):
            return str(x)
        return str(int(x)) if x.is_integer() else f"{x:.6f}".rstrip("0").rstrip(".")
    return str(x)


def _safe_eval_math(expr: str) -> Any:
    expr = expr.strip().replace("^", "**")
    expr = re.sub(r"(\d)\s*([a-zA-Z_\(])", r"\1*\2", expr)
    expr = re.sub(r"(\))\s*(\d)", r"\1*\2", expr)
    node = ast.parse(expr, mode="eval")
    for n in ast.walk(node):
        if not isinstance(n, SAFE_NODES):
            raise ValueError("Nodo no permitido")
        if isinstance(n, ast.Call) and (not isinstance(n.func, ast.Name) or n.func.id not in ALLOWED_MATH_NAMES or n.keywords):
            raise ValueError("Función no permitida")
        if isinstance(n, ast.Name) and n.id not in ALLOWED_MATH_NAMES:
            raise ValueError("Nombre no permitido")
    return eval(compile(node, "<math>", "eval"), {"__builtins__": {}}, ALLOWED_MATH_NAMES)


def _math_answer(question: str) -> str | None:
    q = (question or "").strip()
    qn = q.lower().replace(",", ".")

    m = re.search(r"(?:el\s+)?(\d+(?:\.\d+)?)\s*%\s*(?:de\s+)?(-?\d+(?:\.\d+)?)", qn)
    if m:
        p, base = float(m.group(1)), float(m.group(2))
        res = base * (p / 100)
        return f"**Resultado:** {_fmt_num(p)}% de {_fmt_num(base)} = **{_fmt_num(res)}**"

    m = re.search(r"(?:promedio|media|mediana)\s+(?:de\s+)?([\-0-9.\s;]+)$", qn)
    if m:
        nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", m.group(1))]
        if len(nums) >= 2:
            return (
                f"**Estadística:** Media = **{_fmt_num(statistics.mean(nums))}** | "
                f"Mediana = **{_fmt_num(statistics.median(nums))}**"
            )

    m = re.search(r"(?:cu[aá]nto\s+es|calcula(?:r)?|resuelve)?\s*([\(]?\s*-?\d+(?:[.,]\d+)?(?:\s*[+\-*/^%]\s*[()]*\s*-?\d+(?:[.,]\d+)?[)]*\s*)+)", q, re.I)
    if m:
        raw = m.group(1).strip()
        expr = raw.replace("×", "*").replace("÷", "/").replace("−", "-").replace(",", ".").replace("π", "pi")
        try:
            res = _safe_eval_math(expr)
            if isinstance(res, (int, float)):
                return f"**Resultado:** `{raw}` = **{_fmt_num(res)}**"
        except Exception:
            pass
    return None


# ---------------------------------------------------------
# Respaldo Enciclopédico en Vivo (Wikipedia)
# ---------------------------------------------------------

async def _fetch_wiki_snippet(query: str) -> tuple[str, str] | None:
    q = re.sub(r"^(qu[eé] es|expl[ií]came|define|sobre|dime)\s+", "", query.strip(), flags=re.I).strip("?¿!¡ ")
    if len(q) < 3:
        return None
    client = _get_http_client()
    api_url = "https://es.wikipedia.org/w/api.php"
    try:
        r = await client.get(api_url, params={"action": "query", "list": "search", "srsearch": q, "srlimit": 1, "format": "json"})
        hits = ((r.json().get("query") or {}).get("search")) or []
        if not hits:
            return None
        title = hits[0]["title"]
        r2 = await client.get(api_url, params={"action": "query", "prop": "extracts|info", "titles": title, "exintro": 1, "explaintext": 1, "exchars": 650, "inprop": "url", "format": "json"})
        pages = ((r2.json().get("query") or {}).get("pages")) or {}
        page = next(iter(pages.values()), {})
        ext = (page.get("extract") or "").strip()
        url = page.get("fullurl") or f"https://es.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}"
        return (ext, f"[{title}]({url})") if ext else None
    except Exception:
        return None


def _greeting_or_identity(question: str) -> str | None:
    q = (question or "").strip()
    if IDENTITY_RE.search(q):
        if _BRAIN.loaded:
            status = f"con mi red neuronal propia activa ({len(_BRAIN.itos)} tokens en vocabulario)"
        elif _BRAIN.training:
            status = "auto-entrenando mi red neuronal en la nube ahora mismo (tardará ~30 segundos)"
        else:
            status = "lista para iniciar el auto-entrenamiento neuronal"
        return f"Soy **Saiddix**, una IA independiente ejecutándose {status}. Genero texto desde mi propia red neuronal y verifico datos y cálculos en tiempo real."
    if CAP_RE.search(q):
        return (
            "Puedo ayudarte con:\n"
            "- **Generación neuronal propia:** respuestas redactadas por mi modelo entrenado en NumPy.\n"
            "- **Cálculo exacto:** operaciones aritméticas, porcentajes y estadística.\n"
            "- **Verificación conceptual:** contraste rápido con fuentes abiertas."
        )
    if GREET_RE.search(q) and len(q.split()) <= 3:
        note = " (Mi red neuronal se está entrenando en segundo plano, dame ~30s para activarla al 100%)." if _BRAIN.training else ""
        return f"Hola, soy **Saiddix**. ¿Qué tema o cálculo trabajamos hoy?{note}"
    return None


async def complete_chat(
    *,
    messages: list[dict[str, Any]],
    model: str | None,
    temperature: float,
    max_tokens: int | None,
) -> dict[str, Any]:
    # Disparar auto-entrenamiento en segundo plano si aún no existe el archivo de pesos
    if not _BRAIN.loaded and not _BRAIN.training:
        asyncio.create_task(_BRAIN.auto_train_if_needed())

    history = build_history(messages)
    users = [_text_content(m.get("content")) for m in history if m.get("role") == "user"]
    question = users[-1] if users else "Hola"

    cache_key = f"{question.lower().strip()}|{round(temperature, 1)}|{_BRAIN.loaded}"
    cached = _RESPONSE_CACHE.get(cache_key)
    if cached:
        answer = cached
    else:
        quick = _greeting_or_identity(question)
        if quick:
            answer = quick
        else:
            math_ans = _math_answer(question)
            if math_ans:
                answer = math_ans
            else:
                neural_text = _BRAIN.generate(question, max_new_tokens=60, temperature=temperature)
                wiki_data = await _fetch_wiki_snippet(question)

                parts: list[str] = []
                if neural_text:
                    parts.append(f"**Generación neuronal (Saiddix):** {neural_text}")
                elif _BRAIN.training:
                    parts.append("*[Aviso: Mi red neuronal está completando su auto-entrenamiento inicial en la nube; mientras tanto te respondo con mi motor de consulta en vivo].*")

                if wiki_data:
                    ext, link = wiki_data
                    parts.append(f"### Contexto verificado\n- {ext}\n- **Referencia:** {link}")
                if not parts:
                    parts.append("No tengo suficientes referencias directas para esa consulta exacta. Prueba reformular con palabras clave más concretas.")
                answer = "\n\n".join(parts)

        _RESPONSE_CACHE.set(cache_key, answer)

    limit = max(500, min(max_tokens or MAX_TOKENS, MAX_TOKENS)) * 4
    if len(answer) > limit:
        answer = answer[:limit].rsplit(" ", 1)[0] + "\n\n[Recortado por límite.]"

    return {
        "id": "saiddix-neural",
        "object": "chat.completion",
        "model": "saiddix-neural-v3",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": answer}, "finish_reason": "stop"}],
    }


async def stream_chat(
    *,
    messages: list[dict[str, Any]],
    model: str | None,
    temperature: float,
    max_tokens: int | None,
) -> AsyncIterator[str]:
    result = await complete_chat(messages=messages, model=model, temperature=temperature, max_tokens=max_tokens)
    text = (((result.get("choices") or [{}])[0].get("message") or {}).get("content")) or ""

    tokens = re.findall(r"\S+\s*", text)
    batch: list[str] = []
    for tok in tokens:
        batch.append(tok)
        if len(batch) >= 3:
            chunk = "".join(batch)
            batch.clear()
            payload = {
                "id": "saiddix-stream",
                "object": "chat.completion.chunk",
                "model": "saiddix-neural-v3",
                "choices": [{"index": 0, "delta": {"content": chunk}, "finish_reason": None}],
            }
            yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
            await asyncio.sleep(0.015)

    if batch:
        payload = {
            "id": "saiddix-stream",
            "object": "chat.completion.chunk",
            "model": "saiddix-neural-v3",
            "choices": [{"index": 0, "delta": {"content": "".join(batch)}, "finish_reason": None}],
        }
        yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

    yield "data: [DONE]\n\n"
