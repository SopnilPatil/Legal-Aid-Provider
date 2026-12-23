import json
import os
import shutil
import sys
from pathlib import Path

import faiss
import numpy as np

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent
DATA_DIR = PROJECT_ROOT / "Data"
INDEX_DIR = BACKEND_DIR / "rag" / "index"
PROGRESS_DIR = INDEX_DIR / "official_pdf_index_progress"

BASE_INDEX_PATH = INDEX_DIR / "legal_faiss.index"
BASE_METADATA_PATH = INDEX_DIR / "legal_metadata.json"
PDF_CHUNKS_PATH = DATA_DIR / "official_pdf_legal_chunks.jsonl"
COMBINED_CORPUS_PATH = DATA_DIR / "legal_rag_corpus.jsonl"
COMBINED_INDEX_PATH = INDEX_DIR / "legal_rag_faiss.index"
COMBINED_METADATA_PATH = INDEX_DIR / "legal_rag_metadata.json"

BATCH_SIZE = 256
ENCODE_BATCH_SIZE = 128
PROGRESS_EVERY = 2048
CHECKPOINT_EVERY = 8192


def find_base_dataset() -> Path | None:
    for filename in ("unified_legal_dataset.jsonl", "All_Acts_dataset.jsonl"):
        matches = sorted(DATA_DIR.rglob(filename))
        if matches:
            return matches[0]
    return None


def write_batch(index, metadata, records, model):
    if not records:
        return
    texts = [record.get("search_text") or record.get("text", "") for record in records]
    vectors = np.asarray(
        model.encode(
            texts,
            batch_size=ENCODE_BATCH_SIZE,
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        ),
        dtype="float32",
    )
    if vectors.ndim != 2 or vectors.shape[0] != len(records):
        raise ValueError("The embedding model returned an invalid batch shape.")
    faiss.normalize_L2(vectors)
    if vectors.shape[1] != index.d:
        raise ValueError(
            f"Embedding dimension {vectors.shape[1]} does not match index dimension {index.d}."
        )
    index.add(vectors)
    metadata.extend(
        {"id": record["id"], "metadata": record.get("metadata", {})}
        for record in records
    )


def save_checkpoint(index, metadata, processed_pdf_chunks):
    PROGRESS_DIR.mkdir(parents=True, exist_ok=True)
    stem = f"checkpoint_{processed_pdf_chunks:09d}"
    index_path = PROGRESS_DIR / f"{stem}.index"
    metadata_path = PROGRESS_DIR / f"{stem}.json"
    index_temp = index_path.with_suffix(".index.tmp")
    metadata_temp = metadata_path.with_suffix(".json.tmp")
    faiss.write_index(index, str(index_temp))
    with metadata_temp.open("w", encoding="utf-8") as output:
        json.dump(metadata, output, ensure_ascii=False)
    os.replace(index_temp, index_path)
    os.replace(metadata_temp, metadata_path)


def load_checkpoint(base_metadata):
    candidates = []
    if PROGRESS_DIR.exists():
        for metadata_path in PROGRESS_DIR.glob("checkpoint_*.json"):
            stem = metadata_path.stem
            index_path = PROGRESS_DIR / f"{stem}.index"
            if index_path.exists():
                try:
                    processed = int(stem.removeprefix("checkpoint_"))
                    candidates.append((processed, index_path, metadata_path))
                except ValueError:
                    continue
    for processed, index_path, metadata_path in sorted(candidates, reverse=True):
        try:
            with metadata_path.open("r", encoding="utf-8") as source:
                metadata = json.load(source)
            index = faiss.read_index(str(index_path))
            if (
                len(metadata) == index.ntotal
                and len(metadata) == len(base_metadata) + processed
                and [row.get("id") for row in metadata[:len(base_metadata)]]
                == [row.get("id") for row in base_metadata]
            ):
                return index, metadata, processed
        except Exception as error:
            print(f"Skipping invalid index checkpoint {metadata_path.name}: {error}")
    return None, None, 0


def main() -> int:
    base_dataset = find_base_dataset()
    required = (base_dataset, BASE_INDEX_PATH, BASE_METADATA_PATH, PDF_CHUNKS_PATH)
    missing = [str(path) for path in required if path is None or not path.exists()]
    if missing:
        raise SystemExit("Required prepared files are missing:\n" + "\n".join(missing))
    if all(path.exists() for path in (COMBINED_CORPUS_PATH, COMBINED_INDEX_PATH, COMBINED_METADATA_PATH)):
        raise SystemExit(
            "The combined RAG corpus/index already exists. Archive it before rebuilding to avoid overwriting it."
        )

    with BASE_METADATA_PATH.open("r", encoding="utf-8") as source:
        base_metadata = json.load(source)
    base_ids = [item.get("id") for item in base_metadata]

    corpus_ids = []
    with base_dataset.open("r", encoding="utf-8") as source:
        for line_number, line in enumerate(source, start=1):
            if not line.strip():
                continue
            record = json.loads(line)
            record_id = record.get("id")
            if not record_id:
                raise ValueError(f"Base dataset record has no id at line {line_number}.")
            corpus_ids.append(record_id)
    if corpus_ids != base_ids:
        raise ValueError(
            "The existing FAISS metadata does not match the base corpus in order. "
            "Refusing to combine an incompatible index."
        )

    base_index = faiss.read_index(str(BASE_INDEX_PATH))
    if base_index.ntotal != len(base_metadata):
        raise ValueError("The existing FAISS vector count does not match its metadata.")

    combined_index, combined_metadata, resumed = load_checkpoint(base_metadata)
    if combined_index is None:
        combined_index = faiss.clone_index(base_index)
        combined_metadata = list(base_metadata)
        resumed = 0
    print(
        f"Starting PDF embedding at chunk {resumed}; base vectors {len(base_metadata)}; "
        f"embedding batch {BATCH_SIZE} / model batch {ENCODE_BATCH_SIZE}.",
        flush=True,
    )

    sys.path.insert(0, str(BACKEND_DIR))
    from rag.embedding_service import _get_model
    embedding_model = _get_model()

    corpus_temp = COMBINED_CORPUS_PATH.with_suffix(".jsonl.tmp")
    index_temp = COMBINED_INDEX_PATH.with_suffix(".index.tmp")
    metadata_temp = COMBINED_METADATA_PATH.with_suffix(".json.tmp")
    seen_ids = set(base_ids)
    batch = []
    valid_pdf_chunks = 0
    duplicates = 0
    indexed_this_run = 0

    try:
        with base_dataset.open("r", encoding="utf-8") as source, corpus_temp.open(
            "w", encoding="utf-8"
        ) as output:
            shutil.copyfileobj(source, output)

        with PDF_CHUNKS_PATH.open("r", encoding="utf-8") as source, corpus_temp.open(
            "a", encoding="utf-8"
        ) as output:
            for line_number, line in enumerate(source, start=1):
                if not line.strip():
                    continue
                record = json.loads(line)
                record_id = record.get("id")
                text = record.get("search_text") or record.get("text", "")
                if not record_id or not text.strip():
                    continue
                if record_id in seen_ids:
                    duplicates += 1
                    continue
                seen_ids.add(record_id)
                output.write(json.dumps(record, ensure_ascii=False) + "\n")
                valid_pdf_chunks += 1
                if valid_pdf_chunks <= resumed:
                    continue

                batch.append(record)
                if len(batch) >= BATCH_SIZE:
                    write_batch(combined_index, combined_metadata, batch, embedding_model)
                    indexed_this_run += len(batch)
                    batch.clear()
                if valid_pdf_chunks % PROGRESS_EVERY == 0:
                    print(
                        f"Prepared {valid_pdf_chunks} PDF chunks for indexing; "
                        f"vectors now {combined_index.ntotal}.",
                        flush=True,
                    )
                if (
                    valid_pdf_chunks > resumed
                    and valid_pdf_chunks % CHECKPOINT_EVERY == 0
                    and not batch
                ):
                    save_checkpoint(combined_index, combined_metadata, valid_pdf_chunks)
                    print(f"Saved resumable checkpoint at {valid_pdf_chunks} PDF chunks.", flush=True)

            if batch:
                write_batch(combined_index, combined_metadata, batch, embedding_model)
                indexed_this_run += len(batch)
                batch.clear()

        save_checkpoint(combined_index, combined_metadata, valid_pdf_chunks)
        faiss.write_index(combined_index, str(index_temp))
        with metadata_temp.open("w", encoding="utf-8") as output:
            json.dump(combined_metadata, output, ensure_ascii=False)
            output.write("\n")

        INDEX_DIR.mkdir(parents=True, exist_ok=True)
        os.replace(corpus_temp, COMBINED_CORPUS_PATH)
        os.replace(index_temp, COMBINED_INDEX_PATH)
        # Commit metadata last. Search switches to the combined corpus only after
        # all three output files are present.
        os.replace(metadata_temp, COMBINED_METADATA_PATH)
    except Exception:
        for temporary in (corpus_temp, index_temp, metadata_temp):
            temporary.unlink(missing_ok=True)
        raise

    if PROGRESS_DIR.exists():
        shutil.rmtree(PROGRESS_DIR)
    print(f"Base records: {len(base_ids)}")
    print(f"Official PDF chunks indexed: {valid_pdf_chunks}")
    print(f"Chunks embedded this run: {indexed_this_run}; resumed from: {resumed}")
    print(f"Duplicate IDs skipped: {duplicates}")
    print(f"Total FAISS vectors: {combined_index.ntotal}")
    print(f"Combined dataset: {COMBINED_CORPUS_PATH}")
    print(f"Combined index: {COMBINED_INDEX_PATH}")
    print(f"Combined metadata: {COMBINED_METADATA_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
