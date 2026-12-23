import argparse
import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BASE_DIR.parent
DATA_DIR = PROJECT_ROOT / "Data"
INDEX_DIR = BASE_DIR / "rag" / "index"

LIVE_CORPUS_FILE = DATA_DIR / "legal_rag_corpus.jsonl"
BASE_DATASET_FILE = DATA_DIR / "legal_data_pipeline" / "unified_legal_dataset.jsonl"

LIVE_META_FILE = INDEX_DIR / "legal_rag_metadata.json"
LIVE_FAISS_FILE = INDEX_DIR / "legal_rag_faiss.index"
LIVE_SQLITE_FILE = INDEX_DIR / "legal_rag_lexical.sqlite"

BASE_META_FILE = INDEX_DIR / "legal_metadata.json"
BASE_FAISS_FILE = INDEX_DIR / "legal_faiss.index"

REQUIRED_METADATA = (
    "law_code",
    "law_name",
    "provision_type",
    "source_document",
)


def is_heavy_non_ascii(text: str, threshold: float = 0.15) -> bool:
    if len(text) < 50:
        return False
    weird = sum(
        1
        for ch in text
        if ord(ch) > 127
        and not ("\u0900" <= ch <= "\u0d7f")
        and ch not in "–—‘’“”•§₹°×÷±…·\u00a0"
    )
    return (weird / len(text)) > threshold


def check_index_alignment(corpus_ids: list[str], meta_file: Path, faiss_file: Path, sqlite_file: Path | None):
    issues = []
    if meta_file.exists():
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        meta_ids = [row.get("id") for row in meta]
        exact = meta_ids == corpus_ids
        print(f"   Metadata ({meta_file.name}): {len(meta):,} entries | exact ID order match: {exact}")
        if not exact:
            issues.append(f"Metadata mismatch in {meta_file.name}")
    else:
        print(f"   Metadata ({meta_file.name}): not found")

    if faiss_file.exists():
        try:
            import faiss

            idx = faiss.read_index(str(faiss_file))
            ok = idx.ntotal == len(corpus_ids)
            print(f"   FAISS ({faiss_file.name}): {idx.ntotal:,} vectors, dim={idx.d} | count match: {ok}")
            if not ok:
                issues.append(f"FAISS vector count mismatch in {faiss_file.name}")
        except Exception as exc:
            print(f"   FAISS ({faiss_file.name}): unable to inspect ({exc})")
    else:
        print(f"   FAISS ({faiss_file.name}): not found")

    if sqlite_file is not None:
        if sqlite_file.exists():
            conn = sqlite3.connect(str(sqlite_file))
            try:
                cnt = conn.execute("SELECT COUNT(*) FROM legal_chunks").fetchone()[0]
                ok = cnt == len(corpus_ids)
                print(f"   SQLite FTS5 ({sqlite_file.name}): {cnt:,} rows | count match: {ok}")
                if not ok:
                    issues.append(f"SQLite FTS5 row count mismatch in {sqlite_file.name}")
            finally:
                conn.close()
        else:
            print(f"   SQLite FTS5 ({sqlite_file.name}): not found")

    return issues


def validate_corpus(dataset_file: Path, check_indexes: bool = True, is_base: bool = False) -> int:
    print("=" * 64)
    print("LEGAL DATASET QUALITY & ALIGNMENT CHECK")
    print("=" * 64)
    print(f"Dataset file: {dataset_file}")

    if not dataset_file.exists():
        print(f"\n[FAIL] Dataset not found: {dataset_file}")
        return 1

    total = 0
    bad_json = 0
    invalid_objects = 0
    missing_id = 0
    missing_text = 0
    very_short_text = 0
    short_text = 0
    replacement_chars = 0
    null_bytes = 0
    cid_artifacts = 0
    garbled_non_ascii = 0

    seen_ids: set[str] = set()
    duplicate_ids: list[str] = []
    corpus_ids: list[str] = []
    text_hashes: Counter[int] = Counter()

    law_counter: Counter[str] = Counter()
    type_counter: Counter[str] = Counter()
    collection_counter: Counter[str] = Counter()
    missing_field_counter: Counter[str] = Counter()
    missing_records: list[dict] = []

    with dataset_file.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            total += 1
            try:
                record = json.loads(line)
            except json.JSONDecodeError as error:
                bad_json += 1
                if bad_json <= 10:
                    print(f"[FAIL] Invalid JSON at line {line_number}: {error}")
                continue

            if not isinstance(record, dict):
                invalid_objects += 1
                continue

            rec_id = record.get("id")
            if not rec_id or not isinstance(rec_id, str):
                missing_id += 1
                corpus_ids.append(None)
            else:
                if rec_id in seen_ids:
                    duplicate_ids.append(rec_id)
                seen_ids.add(rec_id)
                corpus_ids.append(rec_id)

            text = record.get("text", "")
            if not isinstance(text, str) or not text.strip():
                missing_text += 1
            else:
                stripped = text.strip()
                if len(stripped) < 30:
                    very_short_text += 1
                if len(stripped) < 80:
                    short_text += 1
                if "\ufffd" in stripped:
                    replacement_chars += 1
                if "\x00" in stripped:
                    null_bytes += 1
                if "(cid:" in stripped:
                    cid_artifacts += 1
                if is_heavy_non_ascii(stripped):
                    garbled_non_ascii += 1
                norm = " ".join(stripped.lower().split())
                text_hashes[hash(norm)] += 1

            metadata = record.get("metadata") if isinstance(record.get("metadata"), dict) else {}
            law_code = metadata.get("law_code") or "UNKNOWN"
            provision_type = metadata.get("provision_type") or "UNKNOWN"
            collection = metadata.get("source_collection") or ("structured" if provision_type != "pdf_chunk" else "pdf_unknown")

            law_counter[str(law_code)] += 1
            type_counter[str(provision_type)] += 1
            collection_counter[str(collection)] += 1

            missing_fields = []
            for field in REQUIRED_METADATA:
                value = metadata.get(field)
                if value is None or value == "" or value == []:
                    missing_fields.append(field)
                    missing_field_counter[field] += 1

            if provision_type in ("article", "section"):
                if not metadata.get("provision_number"):
                    missing_fields.append("provision_number")
                    missing_field_counter["provision_number"] += 1
                if not metadata.get("provision_title"):
                    missing_fields.append("provision_title")
                    missing_field_counter["provision_title"] += 1
            elif provision_type == "schedule":
                if not metadata.get("provision_number"):
                    missing_fields.append("schedule_number")
                    missing_field_counter["schedule_number"] += 1
            elif provision_type == "UNKNOWN":
                missing_fields.append("provision_type")

            if missing_fields:
                missing_records.append(
                    {
                        "id": rec_id,
                        "law_code": law_code,
                        "provision_type": provision_type,
                        "missing_fields": missing_fields,
                    }
                )

    dup_text_groups = sum(1 for count in text_hashes.values() if count > 1)
    dup_text_extra = sum(count - 1 for count in text_hashes.values() if count > 1)

    print(f"\nTotal records          : {total:,}")
    print(f"Distinct law_codes     : {len(law_counter):,}")
    print(f"Bad JSON lines         : {bad_json}")
    print(f"Invalid record objects : {invalid_objects}")
    print(f"Missing IDs            : {missing_id}")
    print(f"Duplicate IDs          : {len(duplicate_ids)}")
    print(f"Missing/empty text     : {missing_text}")
    print(f"Very short text (<30)  : {very_short_text:,}")
    print(f"Short text (<80)       : {short_text:,}")
    print(f"Exact dup text groups  : {dup_text_groups:,} (extra rows: {dup_text_extra:,})")
    print(f"Records with U+FFFD    : {replacement_chars:,}")
    print(f"Records with null byte : {null_bytes:,}")
    print(f"Records with (cid:N)   : {cid_artifacts:,}")
    print(f"Heavy non-ASCII (>15%) : {garbled_non_ascii:,}")

    print("\nCollections:")
    for col, count in collection_counter.most_common():
        print(f"   {col:<15} : {count:,}")

    print("\nProvision types:")
    for ptype, count in type_counter.most_common():
        print(f"   {ptype:<15} : {count:,}")

    print(f"\nRecords with metadata issues: {len(missing_records):,}")
    if missing_field_counter:
        for field, count in missing_field_counter.most_common():
            print(f"   {field:<20} : {count:,}")
        for item in missing_records[:5]:
            print(f"   sample: {item['id']} ({item['law_code']}, {item['provision_type']}) missing {item['missing_fields']}")

    index_issues: list[str] = []
    if check_indexes:
        print("\nIndex alignment:")
        if is_base:
            index_issues = check_index_alignment(corpus_ids, BASE_META_FILE, BASE_FAISS_FILE, None)
        else:
            index_issues = check_index_alignment(corpus_ids, LIVE_META_FILE, LIVE_FAISS_FILE, LIVE_SQLITE_FILE)

    critical_issues = (
        bad_json
        + invalid_objects
        + missing_id
        + len(duplicate_ids)
        + missing_text
        + len(index_issues)
    )
    warnings_count = (
        len(missing_records)
        + replacement_chars
        + null_bytes
        + cid_artifacts
        + garbled_non_ascii
        + dup_text_extra
    )

    print("\n" + "=" * 64)
    if critical_issues == 0 and warnings_count == 0:
        print("[PASS] Dataset validation passed with no warnings.")
    elif critical_issues == 0:
        print(f"[PASS WITH WARNINGS] Structural & index checks passed; {warnings_count:,} quality warnings.")
    else:
        print(f"[FAIL] {critical_issues} critical issue(s) found.")
        for issue in index_issues:
            print(f"   - {issue}")
    print("=" * 64)
    return 0 if critical_issues == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate Legal Aid Provider dataset and index alignment.")
    parser.add_argument("--base", action="store_true", help="Validate Data/legal_data_pipeline/unified_legal_dataset.jsonl")
    parser.add_argument("--corpus", type=Path, help="Validate a specific JSONL corpus file")
    parser.add_argument("--no-index-check", action="store_true", help="Skip FAISS/metadata/SQLite alignment checks")
    args = parser.parse_args()

    if args.corpus is not None:
        return validate_corpus(args.corpus.resolve(), check_indexes=not args.no_index_check, is_base=False)
    if args.base:
        return validate_corpus(BASE_DATASET_FILE, check_indexes=not args.no_index_check, is_base=True)
    return validate_corpus(LIVE_CORPUS_FILE, check_indexes=not args.no_index_check, is_base=False)


if __name__ == "__main__":
    sys.exit(main())
