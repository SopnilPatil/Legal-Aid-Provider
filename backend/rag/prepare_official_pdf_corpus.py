import hashlib
from concurrent.futures import ProcessPoolExecutor
import json
import logging
import warnings
import os
import re
import tempfile
import unicodedata
from pathlib import Path

try:
    from pypdf import PdfReader
    import pypdf._cmap as _pypdf_cmap
    _pypdf_cmap.MAX_CMAP_STRING_BYTES_LIMIT = 4096
except ImportError:
    from PyPDF2 import PdfReader

# Some official PDFs use embedded CFF fonts that trigger a verbose, non-fatal
# fontTools warning for every page. Text extraction continues without it.
logging.getLogger("pypdf").setLevel(logging.ERROR)
logging.getLogger("PyPDF2").setLevel(logging.ERROR)
warnings.filterwarnings("ignore", message="fontTools is required to fully parse.*")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "Data"
SOURCE_FOLDERS = {
    "central_act": DATA_DIR / "official_central_acts_pdfs",
    "rule": DATA_DIR / "official_rules_pdfs",
    "regulation": DATA_DIR / "official_regulations_pdfs",
}
CHUNK_DIR = DATA_DIR / ".official_pdf_chunks"
MANIFEST_PATH = DATA_DIR / "official_pdf_ingestion_manifest.json"
OUTPUT_PATH = DATA_DIR / "official_pdf_legal_chunks.jsonl"

MAX_CHARS = 1600
OVERLAP_CHARS = 180
PROGRESS_EVERY = 25


def atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, delete=False
    ) as temporary:
        json.dump(payload, temporary, ensure_ascii=False, indent=2)
        temporary.write("\n")
        temporary_path = Path(temporary.name)
    os.replace(temporary_path, path)


def is_garbled_text(value: str, threshold: float = 0.30) -> bool:
    """Detect chunks with broken PDF CMap/font decoding (excessive unusual symbols)."""
    text = (value or "").strip()
    if len(text) < 40:
        return False
    weird = sum(
        1
        for ch in text
        if ord(ch) > 127
        and not ("\u0900" <= ch <= "\u0d7f")
        and ch not in "–—‘’“”•§₹°×÷±…·\u00a0"
    )
    return (weird / len(text)) > threshold


def clean_page_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", value or "")
    # Drop lone UTF-16 surrogates from broken PDF CMaps before UTF-8 encoding
    value = value.encode("utf-8", "ignore").decode("utf-8")
    # Remove replacement chars, Private Use Area glyphs, and non-printable control chars
    value = re.sub(r"[\ufffd\ue000-\uf8ff\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", value)
    value = re.sub(r"[ \t]+", " ", value)
    value = re.sub(r" *\n *", "\n", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip()


def split_text(text: str) -> list[str]:
    if len(text) <= MAX_CHARS:
        return [text] if text else []

    pieces = []
    start = 0
    while start < len(text):
        end = min(start + MAX_CHARS, len(text))
        if end < len(text):
            boundary = max(text.rfind("\n", start, end), text.rfind(" ", start, end))
            if boundary > start + MAX_CHARS // 2:
                end = boundary
        piece = text[start:end].strip()
        if piece:
            pieces.append(piece)
        if end >= len(text):
            break
        start = max(start + 1, end - OVERLAP_CHARS)
    return pieces


def relative_source(path: Path) -> str:
    return path.relative_to(DATA_DIR).as_posix()


def chunk_file_for(relative_path: str) -> Path:
    key = hashlib.sha256(relative_path.encode("utf-8")).hexdigest()
    return CHUNK_DIR / f"{key}.jsonl"


def read_manifest() -> dict:
    if not MANIFEST_PATH.exists():
        return {"version": 1, "files": {}}
    try:
        value = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        if isinstance(value.get("files"), dict):
            return value
    except (OSError, json.JSONDecodeError):
        pass
    return {"version": 1, "files": {}}


def extract_pdf(path: Path, collection: str, relative_path: str) -> dict:
    stat = path.stat()
    chunk_path = chunk_file_for(relative_path)
    try:
        reader = PdfReader(str(path), strict=False)
        page_count = len(reader.pages)
        records = []
        text_pages = 0
        title = path.stem.strip() or "Untitled legal document"
        digest = hashlib.sha256(relative_path.encode("utf-8")).hexdigest()[:16]

        for page_number, page in enumerate(reader.pages, start=1):
            try:
                raw_page_text = page.extract_text() or ""
            except Exception:
                continue
            page_text = clean_page_text(raw_page_text)
            if not page_text:
                continue
            text_pages += 1
            for chunk_number, chunk in enumerate(split_text(page_text), start=1):
                if is_garbled_text(chunk):
                    continue
                chunk_id = (
                    f"PDF-{collection.upper()}-{digest}-"
                    f"P{page_number:05d}-C{chunk_number:03d}"
                )
                provision_title = next(
                    (line.strip()[:180] for line in chunk.splitlines() if line.strip()),
                    f"Page {page_number}",
                )
                body = f"{title}\nPage {page_number}\n{chunk}"
                metadata = {
                    "law_code": f"PDF_{collection.upper()}_{digest[:8].upper()}",
                    "law_name": title,
                    "provision_type": "pdf_chunk",
                    "provision_number": str(page_number),
                    "provision_title": provision_title,
                    "source_document": path.name,
                    "source_path": relative_path,
                    "source_collection": collection,
                    "source_pages": [page_number],
                }
                records.append({
                    "id": chunk_id,
                    "text": body,
                    "search_text": f"{title}\n{collection}\n{provision_title}\n{chunk}",
                    "metadata": metadata,
                })

        if records:
            chunk_path.parent.mkdir(parents=True, exist_ok=True)
            temporary_path = chunk_path.with_suffix(".tmp")
            with temporary_path.open("w", encoding="utf-8") as output:
                for record in records:
                    output.write(json.dumps(record, ensure_ascii=False) + "\n")
            os.replace(temporary_path, chunk_path)
            status = "extracted"
        else:
            chunk_path.unlink(missing_ok=True)
            status = "no_extractable_text"

        return {
            "status": status,
            "size": stat.st_size,
            "mtime_ns": stat.st_mtime_ns,
            "pages": page_count,
            "text_pages": text_pages,
            "chunks": len(records),
            "chunk_file": chunk_path.relative_to(DATA_DIR).as_posix() if records else None,
            "error": None,
        }
    except Exception as error:
        chunk_path.unlink(missing_ok=True)
        return {
            "status": "error",
            "size": stat.st_size,
            "mtime_ns": stat.st_mtime_ns,
            "pages": 0,
            "text_pages": 0,
            "chunks": 0,
            "chunk_file": None,
            "error": f"{type(error).__name__}: {error}"[:500],
        }


def write_combined_chunks(entries: dict) -> int:
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = OUTPUT_PATH.with_suffix(".jsonl.tmp")
    total = 0
    with temporary_path.open("w", encoding="utf-8") as output:
        for relative_path in sorted(entries):
            entry = entries[relative_path]
            if entry.get("status") != "extracted" or not entry.get("chunk_file"):
                continue
            chunk_path = DATA_DIR / entry["chunk_file"]
            if not chunk_path.exists():
                continue
            with chunk_path.open("r", encoding="utf-8") as source:
                for line in source:
                    if line.strip():
                        output.write(line if line.endswith("\n") else line + "\n")
                        total += 1
    os.replace(temporary_path, OUTPUT_PATH)
    return total


def _extract_pdf_task(task: tuple[str, Path, str]) -> tuple[str, dict]:
    collection, path, relative_path = task
    return relative_path, extract_pdf(path, collection, relative_path)


def main() -> int:
    manifest = read_manifest()
    old_entries = manifest.get("files", {})
    pdfs = []
    for collection, folder in SOURCE_FOLDERS.items():
        if not folder.exists():
            print(f"Source folder missing; skipping: {folder}")
            continue
        pdfs.extend((collection, path) for path in sorted(folder.rglob("*.pdf")))

    if not pdfs:
        raise SystemExit("No source PDFs were found in the official document folders.")

    entries = {}
    pending = []
    skipped = 0
    for collection, path in pdfs:
        relative_path = relative_source(path)
        stat = path.stat()
        previous = old_entries.get(relative_path, {})
        chunk_path = chunk_file_for(relative_path)
        if (
            previous.get("size") == stat.st_size
            and previous.get("mtime_ns") == stat.st_mtime_ns
            and previous.get("status") in {"extracted", "no_extractable_text", "error"}
            and (previous.get("status") != "extracted" or chunk_path.exists())
        ):
            entries[relative_path] = previous
            skipped += 1
        else:
            pending.append((collection, path, relative_path))

    worker_count = max(1, min(8, int(os.environ.get("LEGAL_PDF_WORKERS", "4"))))
    processed = 0
    failures = sum(item.get("status") == "error" for item in entries.values())
    completed = skipped
    print(
        f"Preparing {len(pdfs)} PDFs with {worker_count} workers; "
        f"reusing {skipped} completed files.",
        flush=True,
    )
    with ProcessPoolExecutor(max_workers=worker_count) as pool:
        results = pool.map(_extract_pdf_task, pending, chunksize=1)
        for relative_path, entry in results:
            entries[relative_path] = entry
            processed += 1
            completed += 1
            if entry.get("status") == "error":
                failures += 1
            if completed % PROGRESS_EVERY == 0 or completed == len(pdfs):
                manifest = {
                    "version": 1,
                    "source_pdf_count": len(pdfs),
                    "processed_this_run": processed,
                    "reused_from_manifest": skipped,
                    "files": entries,
                }
                atomic_write_json(MANIFEST_PATH, manifest)
                chunks_so_far = sum(item.get("chunks", 0) for item in entries.values())
                print(
                    f"PDFs {completed}/{len(pdfs)}; extracted/rechecked {processed}; "
                    f"reused {skipped}; chunks {chunks_so_far}; errors {failures}",
                    flush=True,
                )

    total_chunks = write_combined_chunks(entries)
    summary = {
        "version": 1,
        "source_pdf_count": len(pdfs),
        "processed_this_run": processed,
        "reused_from_manifest": skipped,
        "chunk_count": total_chunks,
        "text_pages": sum(item.get("text_pages", 0) for item in entries.values()),
        "no_extractable_text": sum(item.get("status") == "no_extractable_text" for item in entries.values()),
        "errors": [
            {"source": source, "error": entry.get("error")}
            for source, entry in entries.items()
            if entry.get("status") == "error"
        ],
        "files": entries,
    }
    atomic_write_json(MANIFEST_PATH, summary)
    print(f"Prepared {total_chunks} chunks from {len(pdfs)} official PDFs.")
    print(f"Corpus: {OUTPUT_PATH}")
    print(f"Manifest: {MANIFEST_PATH}")
    return 0


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    raise SystemExit(main())
