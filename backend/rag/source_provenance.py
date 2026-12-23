"""Attach locally recorded official-source links and checksum status to PDF chunks."""

import json
from pathlib import Path
from urllib.parse import urlparse


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "Data"
PDF_COLLECTIONS = (
    "official_central_acts_pdfs",
    "official_rules_pdfs",
    "official_regulations_pdfs",
)


def _official_url(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    parsed = urlparse(value)
    if parsed.scheme != "https" or parsed.hostname not in {"indiacode.gov.in", "www.indiacode.gov.in"}:
        return None
    return value


def _manifest_rank(row: dict, manifest: dict) -> tuple[int, int, int, int]:
    return (
        int(bool(row.get("content_url"))),
        int(bool(row.get("expected_md5"))),
        int(bool(row.get("sha256"))),
        int(manifest.get("completed_count", 0) == manifest.get("catalogue_count", -1)),
    )


def load_source_provenance(data_dir: Path = DATA_DIR) -> dict[str, dict]:
    """Load manifest mappings keyed by Data-relative PDF path; no network or writes."""
    provenance_by_path: dict[str, dict] = {}
    rank_by_path: dict[str, tuple[int, int, int, int]] = {}

    for collection in PDF_COLLECTIONS:
        folder = data_dir / collection
        if not folder.is_dir():
            continue
        for manifest_path in sorted(folder.glob("*download*manifest*.json")):
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            rows = manifest.get("results", [])
            if not isinstance(rows, list):
                continue
            timestamp = manifest.get("finished_at") or manifest.get("updated_at") or manifest.get("started_at")

            for row in rows:
                if not isinstance(row, dict):
                    continue
                row_rank = _manifest_rank(row, manifest)
                expected_md5 = row.get("expected_md5")
                actual_md5 = row.get("actual_md5")
                if row.get("md5_match") is True:
                    integrity = "checksum_matches_catalogue"
                elif row.get("md5_match") is False or "md5_mismatch" in str(row.get("status", "")):
                    integrity = "checksum_mismatch"
                else:
                    integrity = "not_verified"

                entry = {
                    "source_url": _official_url(row.get("content_url") or row.get("item_url")),
                    "source_record_url": _official_url(row.get("item_url")),
                    "source_catalogue_url": _official_url(manifest.get("catalogue_url")),
                    "source_manifest_timestamp": timestamp,
                    "source_integrity_status": integrity,
                    "source_integrity_detail": (
                        "Local PDF checksum differs from the India Code catalogue record."
                        if integrity == "checksum_mismatch"
                        else "Local PDF has not been verified against a catalogue checksum."
                        if integrity == "not_verified"
                        else "Local PDF checksum matches the catalogue record."
                    ),
                    "source_checksum_algorithm": "MD5" if expected_md5 else None,
                    "source_checksum_expected": expected_md5,
                    "source_checksum_actual": actual_md5,
                    "source_capture_sha256": row.get("sha256"),
                    "source_item_id": row.get("item_uuid"),
                }
                entry = {key: value for key, value in entry.items() if value is not None}

                filenames = [row.get("filename"), row.get("source_filename")]
                for filename in filenames:
                    if not isinstance(filename, str) or not filename:
                        continue
                    key = f"{collection}/{filename}".casefold()
                    if key not in rank_by_path or row_rank > rank_by_path[key]:
                        rank_by_path[key] = row_rank
                        provenance_by_path[key] = entry

    return provenance_by_path


def enrich_pdf_metadata(metadata: dict, provenance: dict[str, dict]) -> dict:
    """Add manifest provenance to one PDF chunk metadata dictionary in place."""
    if not isinstance(metadata, dict):
        return metadata
    relative_path = metadata.get("source_path")
    if not isinstance(relative_path, str) or not relative_path:
        return metadata
    key = relative_path.replace("\\", "/").casefold()
    entry = provenance.get(key)
    if entry is None:
        metadata.setdefault("source_integrity_status", "provenance_missing")
        metadata.setdefault(
            "source_integrity_detail",
            "No matching download-manifest record was found for this local PDF.",
        )
        return metadata
    metadata.update(entry)
    return metadata
