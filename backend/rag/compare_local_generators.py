"""Compare already-installed local Ollama models on the same legal evidence."""

import asyncio
import argparse
import sys
import time
from pathlib import Path

import httpx

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from routes.chat import LANGUAGE_INSTRUCTIONS, LEGAL_SYSTEM_PROMPT
from rag.rag_service import retrieve_and_build_context
from rag.rag_service import build_legal_context
from services.llm_service import MODEL_NAME, OLLAMA_URL


PROMPT_QUESTION = (
    "An online seller refused to refund me for a defective pressure cooker. "
    "What can I do?"
)
DEFAULT_MODELS = [MODEL_NAME, "qwen3.5:2b"]
LANGUAGES = {
    "en": PROMPT_QUESTION,
    "ta": "ஆன்லைன் விற்பனையாளர் பழுதான பிரஷர் குக்கருக்குப் பணத்தைத் திருப்பித் தர மறுக்கிறார். நான் என்ன செய்யலாம்?",
}


async def generate(client: httpx.AsyncClient, model: str, question: str, language: str, context: str):
    system = LEGAL_SYSTEM_PROMPT.format(legal_context=context)
    system += "\n\n" + LANGUAGE_INSTRUCTIONS[language]
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": question},
        ],
        "stream": False,
        "think": False,
        "options": {"temperature": 0, "top_p": 1.0, "top_k": 1, "seed": 42},
    }
    started = time.perf_counter()
    response = await client.post(OLLAMA_URL, json=payload)
    response.raise_for_status()
    data = response.json()
    return {
        "model": model,
        "language": language,
        "elapsed_ms": round((time.perf_counter() - started) * 1000),
        "reply": data.get("message", {}).get("content", ""),
    }


async def main(models: list[str], languages: list[str]):
    retrieved = retrieve_and_build_context(PROMPT_QUESTION, top_k=5, topic="consumer")
    if not retrieved["results"]:
        raise SystemExit("No consumer-law evidence was retrieved; generator comparison stopped.")

    context = build_legal_context(retrieved["results"])
    print("EVIDENCE SOURCES:", flush=True)
    for result in retrieved["results"]:
        metadata = result.get("metadata", {})
        print(
            "- {} | {} {} | {}".format(
                metadata.get("law_name", ""),
                metadata.get("provision_type", ""),
                metadata.get("provision_number", ""),
                metadata.get("provision_title", ""),
            ),
            flush=True,
        )

    async with httpx.AsyncClient(timeout=120.0) as client:
        for language in languages:
            question = LANGUAGES[language]
            for model in dict.fromkeys(models):
                try:
                    result = await generate(client, model, question, language, context)
                except httpx.TimeoutException:
                    print(f"\n=== {model} | {language} | TIMEOUT after 120s ===", flush=True)
                    continue
                except httpx.HTTPError as exc:
                    print(f"\n=== {model} | {language} | HTTP ERROR: {type(exc).__name__} ===", flush=True)
                    continue
                print("\n=== {} | {} | {} ms ===\n{}".format(
                    result["model"], result["language"], result["elapsed_ms"], result["reply"]
                ), flush=True)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", nargs="+", default=DEFAULT_MODELS)
    parser.add_argument("--languages", nargs="+", choices=LANGUAGES.keys(), default=list(LANGUAGES))
    args = parser.parse_args()
    asyncio.run(main(args.models, args.languages))
