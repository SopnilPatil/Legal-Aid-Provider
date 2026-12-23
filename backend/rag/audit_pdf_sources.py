"""Audit local legal PDFs against extraction and download manifests (read-only)."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent
DATA_DIR = PROJECT_ROOT / "Data"
DEFAULT_OUTPUT = BACKEND_DIR / "rag" / "evaluations" / "results" / "pdf_source_audit.json"
COLLECTIONS = {
    "central_acts": DATA_DIR / "official_central_acts_pdfs",
    "rules": DATA_DIR / "official_rules_pdfs",
    "regulations": DATA_DIR / "official_regulations_pdfs",
}
EXTRACTION_MANIFEST = DATA_DIR / "official_pdf_ingestion_manifest.json"


def read_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as source:
        payload = json.load(source)
    if not isinstance(payload, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return payload


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def md5_file(path: Path) -> str:
    digest = hashlib.md5()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def filename_keys(entry: dict) -> set[str]:
    return {
        str(entry[key]).casefold()
        for key in ("filename", "source_filename")
        if isinstance(entry.get(key), str) and entry[key]
    }


def audit_collection(name: str, folder: Path, extracted: dict) -> dict:
    pdf_paths = sorted(folder.rglob("*.pdf")) if folder.is_dir() else []
    extraction_statuses: Counter[str] = Counter()
    missing_extraction = []
    changed_since_extraction = []

    for path in pdf_paths:
        relative = path.relative_to(DATA_DIR).as_posix()
        row = extracted.get(relative)
        if row is None:
            missing_extraction.append(relative)
            continue
        extraction_statuses[str(row.get("status", "unknown"))] += 1
        stat = path.stat()
        if row.get("size") != stat.st_size or row.get("mtime_ns") != stat.st_mtime_ns:
            changed_since_extraction.append(relative)

    download_manifests = sorted(folder.glob("*download*manifest*.json"))
    manifest_results = []
    for manifest_path in download_manifests:
        payload = read_json(manifest_path)
        rows = payload.get("results", [])
        if not isinstance(rows, list):
            continue
        matched = 0
        not_found = []
        md5_available = md5_match = md5_mismatch = 0
        sha_available = sha_match = sha_mismatch = 0
        sha_mismatch_files = []
        md5_mismatch_files = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            names = filename_keys(row)
            current = None
            for key in ("filename", "source_filename"):
                value = row.get(key)
                if not isinstance(value, str) or not value:
                    continue
                candidate = (folder / value).resolve()
                if candidate.is_relative_to(folder.resolve()) and candidate.is_file():
                    current = candidate
                    break
            if current is None:
                if row.get("status") not in {"missing_english_pdf", "missing_content_link", "invalid_pdf_response", "error"}:
                    not_found.append(sorted(names)[0] if names else row.get("title", "(unnamed result)"))
                continue
            matched += 1
            expected_md5 = row.get("expected_md5")
            if expected_md5:
                md5_available += 1
                actual_md5 = md5_file(current)
                if actual_md5.casefold() == str(expected_md5).casefold():
                    md5_match += 1
                else:
                    md5_mismatch += 1
                    md5_mismatch_files.append(current.name)
            expected_sha = row.get("sha256")
            if expected_sha:
                sha_available += 1
                if sha256_file(current).casefold() == str(expected_sha).casefold():
                    sha_match += 1
                else:
                    sha_mismatch += 1
                    sha_mismatch_files.append(current.name)

        manifest_results.append({
            "manifest": manifest_path.relative_to(PROJECT_ROOT).as_posix(),
            "catalogue_count": payload.get("catalogue_count"),
            "completed_count": payload.get("completed_count"),
            "result_count": len(rows),
            "finished_at": payload.get("finished_at"),
            "status_counts": payload.get("status_counts") or dict(Counter(
                str(row.get("status", "unknown")) for row in rows if isinstance(row, dict)
            )),
            "files_matched": matched,
            "manifest_files_not_found": sorted(not_found),
            "catalogue_md5": {
                "available": md5_available,
                "matched": md5_match,
                "mismatched": md5_mismatch,
                "mismatch_file_sample": sorted(md5_mismatch_files)[:10],
            },
            "captured_sha256": {
                "available": sha_available,
                "matched": sha_match,
                "mismatched": sha_mismatch,
                "mismatch_file_sample": sorted(sha_mismatch_files)[:10],
            },
        })

    no_text = [
        source for source, row in extracted.items()
        if source.startswith(folder.name + "/") and row.get("status") == "no_extractable_text"
    ]
    extraction_errors = [
        {"source": source, "error": row.get("error")}
        for source, row in extracted.items()
        if source.startswith(folder.name + "/") and row.get("status") == "error"
    ]
    return {
        "pdf_files_on_disk": len(pdf_paths),
        "extraction_status_counts_for_present_files": dict(extraction_statuses),
        "missing_from_extraction_manifest": sorted(missing_extraction),
        "changed_since_extraction": sorted(changed_since_extraction),
        "no_extractable_text": sorted(no_text),
        "extraction_errors": extraction_errors,
        "download_manifests": manifest_results,
        "download_manifest_present": bool(download_manifests),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    extraction_payload = read_json(EXTRACTION_MANIFEST) if EXTRACTION_MANIFEST.is_file() else {}
    extracted = extraction_payload.get("files", {})
    if not isinstance(extracted, dict):
        raise SystemExit("Extraction manifest has no valid 'files' mapping.")

    collections = {
        name: audit_collection(name, folder, extracted)
        for name, folder in COLLECTIONS.items()
    }
    output = {
        "audit_version": "pdf-source-audit-v0.1",
        "audited_at": datetime.now(timezone.utc).isoformat(),
        "read_only": True,
        "extraction_manifest": EXTRACTION_MANIFEST.relative_to(PROJECT_ROOT).as_posix(),
        "extraction_manifest_present": EXTRACTION_MANIFEST.is_file(),
        "extraction_manifest_pdf_count": extraction_payload.get("source_pdf_count"),
        "extraction_manifest_chunk_count": extraction_payload.get("chunk_count"),
        "collections": collections,
        "limitations": [
            "A matching SHA-256 only proves that a local file matches the bytes captured in its downloader manifest; it does not independently authenticate the publisher's source bytes.",
            "A matching file size and modification time only indicate that a PDF has not changed since the recorded extraction; they do not prove extraction text is complete or legally accurate.",
            "Missing download manifests prevent download-level source URL and checksum verification for that collection.",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    brief = {
        "output": str(args.output),
        "collections": {
            name: {
                "pdf_files_on_disk": row["pdf_files_on_disk"],
                "missing_from_extraction_manifest": len(row["missing_from_extraction_manifest"]),
                "changed_since_extraction": len(row["changed_since_extraction"]),
                "extraction_errors": len(row["extraction_errors"]),
                "download_manifest_present": row["download_manifest_present"],
            }
            for name, row in collections.items()
        },
    }
    print(json.dumps(brief, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
