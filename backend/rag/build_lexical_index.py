import json
import os
import sqlite3
import tempfile
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent
DATA_DIR = PROJECT_ROOT / "Data"
INDEX_DIR = BACKEND_DIR / "rag" / "index"

BASE_DATASET_NAMES = ("unified_legal_dataset.jsonl", "All_Acts_dataset.jsonl")
PDF_CHUNKS_PATH = DATA_DIR / "official_pdf_legal_chunks.jsonl"
OUTPUT_PATH = INDEX_DIR / "legal_rag_lexical.sqlite"
BATCH_SIZE = 2000


def find_base_dataset() -> Path | None:
    for filename in BASE_DATASET_NAMES:
        matches = sorted(DATA_DIR.rglob(filename))
        if matches:
            return matches[0]
    return None


def main() -> int:
    base_dataset = find_base_dataset()
    for path in (base_dataset, PDF_CHUNKS_PATH):
        if path is None or not path.exists():
            raise SystemExit(f"Required prepared corpus file is missing: {path}")
    if not (DATA_DIR / "legal_rag_corpus.jsonl").exists():
        raise SystemExit("Build the combined legal_rag_corpus.jsonl before creating its lexical index.")

    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    temporary = tempfile.NamedTemporaryFile(
        prefix="legal_rag_lexical_", suffix=".sqlite.tmp", dir=INDEX_DIR, delete=False
    )
    temporary_path = Path(temporary.name)
    temporary.close()
    connection = sqlite3.connect(str(temporary_path))
    records = 0
    batch = []

    try:
        connection.execute("PRAGMA journal_mode=OFF")
        connection.execute("PRAGMA synchronous=OFF")
        connection.execute(
            "CREATE VIRTUAL TABLE legal_chunks USING fts5("
            "id UNINDEXED, search_text, tokenize='unicode61 remove_diacritics 2')"
        )

        combined_corpus = DATA_DIR / "legal_rag_corpus.jsonl"
        for source_path in (combined_corpus,):
            with source_path.open("r", encoding="utf-8") as source:
                for line_number, line in enumerate(source, start=1):
                    if not line.strip():
                        continue
                    record = json.loads(line)
                    record_id = record.get("id")
                    search_text = record.get("search_text") or record.get("text", "")
                    if not record_id or not search_text.strip():
                        continue
                    batch.append((record_id, search_text))
                    records += 1
                    if len(batch) >= BATCH_SIZE:
                        connection.executemany(
                            "INSERT INTO legal_chunks(id, search_text) VALUES (?, ?)", batch
                        )
                        connection.commit()
                        batch.clear()
                    if records % 20000 == 0:
                        print(f"Indexed {records} legal chunks for keyword search.", flush=True)
        if batch:
            connection.executemany(
                "INSERT INTO legal_chunks(id, search_text) VALUES (?, ?)", batch
            )
            connection.commit()
        connection.execute("PRAGMA optimize")
        connection.commit()
        connection.close()
        os.replace(temporary_path, OUTPUT_PATH)
    except Exception:
        connection.close()
        temporary_path.unlink(missing_ok=True)
        raise

    print(f"Lexical FTS5 records: {records}")
    print(f"Lexical index: {OUTPUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
