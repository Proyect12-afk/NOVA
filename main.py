"""Saiddix - backend FastAPI (puerta de enlace).

La mente ("La Colmena": motor propio en Python, consulta Wikipedia en tiempo real,
razonamiento académico y streaming) vive en backend/colmena.py.
"""

import os
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator

import colmena

ALLOWED_ORIGINS = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "*").split(",") if o.strip()]

app = FastAPI(title="Saiddix Cloud Brain", version="2.0.0")
app.add_middleware(CORSMiddleware, allow_origins=ALLOWED_ORIGINS, allow_methods=["GET", "POST"], allow_headers=["*"])


class Message(BaseModel):
    role: Literal["system", "user", "assistant"]
    # Texto, o partes estilo OpenAI (texto + imagen) para compatibilidad con el frontend.
    content: str | list[dict[str, Any]] = Field(min_length=1)


class ChatRequest(BaseModel):
    messages: list[Message] = Field(min_length=1, max_length=200)
    model: str | None = None
    stream: bool = False
    temperature: float = Field(0.7, ge=0, le=2)
    max_tokens: int | None = Field(None, ge=1)

    @field_validator("messages")
    @classmethod
    def needs_user_message(cls, messages: list[Message]) -> list[Message]:
        if not any(m.role == "user" for m in messages):
            raise ValueError("el historial necesita al menos un mensaje del usuario")
        return messages


@app.get("/")
def root():
    return {"service": "Saiddix Cloud Brain", "docs": "/docs", "engine": "python-colmena-autonoma"}


@app.get("/health")
def health():
    return colmena.get_health()


@app.get("/api/models")
def models():
    return colmena.get_models()


@app.post("/api/chat")
async def chat(req: ChatRequest):
    messages = [m.model_dump() for m in req.messages]
    try:
        if not req.stream:
            return await colmena.complete_chat(
                messages=messages,
                model=req.model,
                temperature=req.temperature,
                max_tokens=req.max_tokens,
            )

        return StreamingResponse(
            colmena.stream_chat(
                messages=messages,
                model=req.model,
                temperature=req.temperature,
                max_tokens=req.max_tokens,
            ),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
        )
    except colmena.ColmenaError as e:
        raise HTTPException(e.status_code, e.detail)
