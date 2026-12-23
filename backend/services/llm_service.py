import os
import json
from pathlib import Path
from dotenv import load_dotenv
import httpx
from fastapi import HTTPException
from typing import AsyncGenerator

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(dotenv_path=BASE_DIR / ".env")

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434/api/chat")
MODEL_NAME = os.getenv("OLLAMA_MODEL", "llama3.2")
OLLAMA_THINK = os.getenv("OLLAMA_THINK", "false").strip().lower() == "true"
# -1 lets Ollama choose how many model layers fit on the available GPU.
OLLAMA_NUM_GPU = int(os.getenv("OLLAMA_NUM_GPU", "-1"))
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama").strip().lower()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-1.5-flash").strip()

OLLAMA_GENERATION_OPTIONS = {
    "temperature": 0.1,
    "top_p": 0.9,
    "top_k": 40,
    "seed": 42,
    "num_gpu": OLLAMA_NUM_GPU,
    "num_predict": 768,   # Bound generation length for fast responses
    "num_ctx": 4096,      # Context window sized for legal prompts
}


async def _generate_with_gemini(messages: list, system: str) -> str:
    if not GEMINI_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="Gemini is selected, but GEMINI_API_KEY is not configured in backend/.env.",
        )

    contents = [
        {
            "role": "model" if message["role"] == "assistant" else "user",
            "parts": [{"text": message["content"]}],
        }
        for message in messages
    ]
    payload = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": contents,
        "generationConfig": {
            "temperature": 0.1,
            "topP": 0.95,
            "seed": 42,
            "maxOutputTokens": 1024,
        },
    }

    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent",
            headers={
                "x-goog-api-key": GEMINI_API_KEY,
                "Content-Type": "application/json",
            },
            json=payload,
        )
        response.raise_for_status()

    data = response.json()
    candidates = data.get("candidates", [])
    if not candidates:
        raise RuntimeError("Gemini returned no response candidates.")
    parts = candidates[0].get("content", {}).get("parts", [])
    text = "".join(part.get("text", "") for part in parts if isinstance(part, dict))
    if not text.strip():
        raise RuntimeError("Gemini returned no text response.")
    return text


async def _generate_stream_with_gemini(messages: list, system: str) -> AsyncGenerator[str, None]:
    if not GEMINI_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="Gemini is selected, but GEMINI_API_KEY is not configured in backend/.env.",
        )

    contents = [
        {
            "role": "model" if message["role"] == "assistant" else "user",
            "parts": [{"text": message["content"]}],
        }
        for message in messages
    ]
    payload = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": contents,
        "generationConfig": {
            "temperature": 0.1,
            "topP": 0.95,
            "seed": 42,
            "maxOutputTokens": 1024,
        },
    }

    async with httpx.AsyncClient(timeout=60.0) as client:
        async with client.stream(
            "POST",
            f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:streamGenerateContent?alt=sse",
            headers={
                "x-goog-api-key": GEMINI_API_KEY,
                "Content-Type": "application/json",
            },
            json=payload,
        ) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line or not line.startswith("data: "):
                    continue
                data_str = line[6:].strip()
                if not data_str or data_str == "[DONE]":
                    continue
                try:
                    chunk = json.loads(data_str)
                    candidates = chunk.get("candidates", [])
                    if candidates:
                        parts = candidates[0].get("content", {}).get("parts", [])
                        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
                        if text:
                            yield text
                except Exception:
                    continue


async def generate_response(messages: list, system: str) -> str:
    """Generate a complete non-streaming response."""
    if LLM_PROVIDER == "gemini":
        return await _generate_with_gemini(messages, system)
    if LLM_PROVIDER != "ollama":
        raise HTTPException(
            status_code=500,
            detail="LLM_PROVIDER must be set to 'gemini' or 'ollama'.",
        )

    ollama_messages = [{"role": "system", "content": system}]
    ollama_messages.extend(messages)

    payload = {
        "model": MODEL_NAME,
        "messages": ollama_messages,
        "stream": False,
        "think": OLLAMA_THINK,
        "options": OLLAMA_GENERATION_OPTIONS,
    }

    async with httpx.AsyncClient(timeout=90.0) as client:
        response = await client.post(OLLAMA_URL, json=payload)
        response.raise_for_status()
        data = response.json()
        return data["message"]["content"]


async def generate_response_stream(messages: list, system: str) -> AsyncGenerator[str, None]:
    """Stream token chunks as they are generated to eliminate perceived latency."""
    if LLM_PROVIDER == "gemini":
        async for chunk in _generate_stream_with_gemini(messages, system):
            yield chunk
        return

    if LLM_PROVIDER != "ollama":
        raise HTTPException(
            status_code=500,
            detail="LLM_PROVIDER must be set to 'gemini' or 'ollama'.",
        )

    ollama_messages = [{"role": "system", "content": system}]
    ollama_messages.extend(messages)

    payload = {
        "model": MODEL_NAME,
        "messages": ollama_messages,
        "stream": True,
        "think": OLLAMA_THINK,
        "options": OLLAMA_GENERATION_OPTIONS,
    }

    async with httpx.AsyncClient(timeout=90.0) as client:
        async with client.stream("POST", OLLAMA_URL, json=payload) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line:
                    continue
                try:
                    data = json.loads(line)
                    chunk = data.get("message", {}).get("content", "")
                    if chunk:
                        yield chunk
                except Exception:
                    continue
