import os

# Prevent Hugging Face from making network calls with exponential retry timeouts
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

# Embedding model
MODEL_NAME = "all-MiniLM-L6-v2"

_model = None

def _get_model():
    """Load embeddings using local cached files only, preventing network hang."""
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer
        try:
            _model = SentenceTransformer(MODEL_NAME, local_files_only=True)
        except Exception:
            _model = SentenceTransformer(MODEL_NAME)
    return _model


def preload_embedding_model():
    """Warm up the embedding model at server startup."""
    return _get_model()


def generate_embedding(text: str):
    """
    Convert text into a vector embedding.
    """

    embedding = _get_model().encode(
        text,
        convert_to_numpy=True,
        normalize_embeddings=True
    )

    return embedding


def generate_embeddings(texts: list[str]):
    """
    Convert multiple texts into vector embeddings.
    """

    embeddings = _get_model().encode(
        texts,
        convert_to_numpy=True,
        normalize_embeddings=True,
        show_progress_bar=True
    )

    return embeddings
