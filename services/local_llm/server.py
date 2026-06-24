from __future__ import annotations

import os
from typing import Any, Dict, List

import requests
from fastapi import FastAPI
from pydantic import BaseModel


OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/api/chat")
MODEL_NAME = os.getenv("OLLAMA_MODEL", "qwen2.5-coder:7b")


class Message(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    messages: List[Message]


class ChatResponseChoice(BaseModel):
    content: str


class ChatResponse(BaseModel):
    choices: List[ChatResponseChoice]


app = FastAPI(title="Local LLM Server (Ollama-backed)")


@app.post("/v1/chat/completions", response_model=ChatResponse)
def chat(req: ChatRequest) -> ChatResponse:
    """Minimal OpenAI-style chat endpoint backed by a local Ollama model."""
    ollama_messages = [{"role": m.role, "content": m.content} for m in req.messages]

    resp = requests.post(
        OLLAMA_URL,
        json={"model": MODEL_NAME, "messages": ollama_messages, "stream": False},
        timeout=300,
    )
    resp.raise_for_status()
    data: Dict[str, Any] = resp.json()

    # Ollama returns: {"message": {"role": "...", "content": "..."}, ...}
    text = data.get("message", {}).get("content", "") or ""

    return ChatResponse(choices=[ChatResponseChoice(content=text)])


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8001)
