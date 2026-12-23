"""Optional local cross-encoder reranking for the hybrid retrieval shortlist."""

import os
from pathlib import Path
from threading import Lock

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
load_dotenv(dotenv_path=BACKEND_DIR / ".env")

MODEL_NAME = os.getenv("RAG_RERANKER_MODEL", "").strip()
RERANKER_CANDIDATE_LIMIT = 30
RERANKER_BATCH_SIZE = 8
RERANKER_MAX_DOCUMENT_CHARS = 3500

_model = None
_load_attempted = False
_lock = Lock()


def _get_model():
    """Load only a model already present locally; never fetch weights at runtime."""
    global _model, _load_attempted
    if not MODEL_NAME:
        return None
    if _model is not None or _load_attempted:
        return _model

    with _lock:
        if _model is not None or _load_attempted:
            return _model
        _load_attempted = True
        try:
            from sentence_transformers.cross_encoder import CrossEncoder

            _model = CrossEncoder(
                MODEL_NAME,
                max_length=512,
                device="cpu",
                local_files_only=True,
            )
        except Exception as exc:
            # Keep the existing RRF ordering if the optional local weights or
            # runtime are unavailable. Do not expose model paths or inputs.
            print(f"Optional local reranker unavailable ({type(exc).__name__}); using RRF order.")
    return _model


def rerank_results(query: str, results: list[dict]) -> list[dict]:
    """Rerank a small RRF shortlist, or preserve RRF order when disabled."""
    if not MODEL_NAME or not results:
        return results
    model = _get_model()
    if model is None:
        return results

    pairs = [
        [query, str(result.get("text", ""))[:RERANKER_MAX_DOCUMENT_CHARS]]
        for result in results
    ]
    try:
        scores = model.predict(
            pairs,
            batch_size=RERANKER_BATCH_SIZE,
            show_progress_bar=False,
        )
        return [
            result
            for _, result in sorted(
                zip(scores, results), key=lambda pair: float(pair[0]), reverse=True
            )
        ]
    except Exception as exc:
        print(f"Optional local reranking failed ({type(exc).__name__}); using RRF order.")
        return results


def get_reranker_status() -> dict:
    """Report model readiness without exposing local paths or document text."""
    return {
        "configured": bool(MODEL_NAME),
        "loaded": _model is not None,
        "load_attempted": _load_attempted,
        "active": _model is not None,
    }
