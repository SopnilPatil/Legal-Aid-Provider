"""Download one English PDF for each Act in India's official Central Acts collection.

Source: https://indiacode.gov.in/ (public DSpace REST API)
Run:    python download_official_central_acts.py

Downloads are sequential and resumable. The script writes an incremental manifest,
keeps the source title/record/bitstream URLs, validates PDF signatures and checksums,
and records records for which the official collection has no English PDF.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT.parent
DESTINATION = DATA_DIR / "official_central_acts_pdfs"
MANIFEST_PATH = DESTINATION / "download_manifest.json"
BASE = "https://indiacode.gov.in/server/api"
COLLECTION_ID = "69a0c1fb-7b22-4481-b16a-1dc59b5d02e6"
PAGE_SIZE = 100
REQUEST_DELAY_SECONDS = 0.15
USER_AGENT = "LegalAidProvider-CentralActsDownloader/1.0 (sequential public record download)"
EXISTING_FILENAMES_BY_ITEM: dict[str, str] = {}


def request_bytes(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json, application/pdf, */*"})
    with urllib.request.urlopen(req, timeout=90) as response:
        return response.read()


def get_json(url: str) -> dict:
    return json.loads(request_bytes(url).decode("utf-8-sig"))


def api_url(path: str, **params: object) -> str:
    return f"{BASE}/{path}?{urllib.parse.urlencode(params)}"


def embedded_items(payload: dict) -> tuple[list[dict], dict]:
    search_result = payload.get("_embedded", {}).get("searchResult", {})
    return search_result.get("_embedded", {}).get("objects", []), search_result.get("page", {})


def list_central_acts() -> list[dict]:
    acts: list[dict] = []
    page = 0
    total_pages = 1
    while page < total_pages:
        url = api_url(
            "discover/search/objects",
            dsoType="ITEM",
            scope=COLLECTION_ID,
            page=page,
            size=PAGE_SIZE,
            sort="dc.date.issued,DESC",
        )
        payload = get_json(url)
        objects, page_info = embedded_items(payload)
        if not page_info and not objects:
            raise RuntimeError(f"India Code returned no collection results at page {page}.")
        total_pages = int(page_info.get("totalPages", page + 1))
        for result in objects:
            item = result.get("_embedded", {}).get("indexableObject")
            if item:
                acts.append(item)
        page += 1
        print(f"Catalogue page {page}/{total_pages}: {len(acts)} Acts", flush=True)
        time.sleep(REQUEST_DELAY_SECONDS)

    # The source is the Central Acts collection. Verify the public metadata too,
    # so a changed collection definition cannot silently add State Acts.
    central = []
    for item in acts:
        metadata = item.get("metadata", {})
        state_names = {v.get("value", "").strip().casefold() for v in metadata.get("dc.identifier.state_name", [])}
        collections = {v.get("value", "").strip().casefold() for v in metadata.get("dc.identifier.collection", [])}
        if state_names and "central" not in state_names:
            continue
        if collections and "act" not in collections:
            continue
        central.append(item)
    return central


def metadata_values(metadata: dict, key: str) -> list[dict]:
    return metadata.get(key, []) or []


def choose_english_pdf(item: dict) -> dict | None:
    item_id = item["uuid"]
    bundles_data = get_json(f"{BASE}/core/items/{item_id}/bundles")
    bundles = bundles_data.get("_embedded", {}).get("bundles", [])
    original = next((bundle for bundle in bundles if bundle.get("name", "").upper() == "ORIGINAL"), None)
    if not original:
        return None

    bitstreams_url = original.get("_links", {}).get("bitstreams", {}).get("href")
    if not bitstreams_url:
        return None
    bitstreams_data = get_json(bitstreams_url)
    bitstreams = bitstreams_data.get("_embedded", {}).get("bitstreams", [])
    pdfs = [stream for stream in bitstreams if stream.get("name", "").lower().endswith(".pdf")]
    if not pdfs:
        return None

    def is_english(stream: dict) -> bool:
        values = metadata_values(stream.get("metadata", {}), "dc.title")
        return any(str(value.get("language", "")).casefold() == "english" for value in values)

    # India Code commonly supplies English and Hindi PDFs in the ORIGINAL bundle.
    # Prefer the English file; if language is not tagged, use the Act's primary PDF.
    return next((stream for stream in pdfs if is_english(stream)), pdfs[0])


def safe_filename(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "_", value.strip())
    value = re.sub(r"_+", "_", value).strip("._-")
    return (value[:150] or "central_act") + ".pdf"


def save_manifest(manifest: dict) -> None:
    temporary = MANIFEST_PATH.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(MANIFEST_PATH)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def console_safe(value: object) -> str:
    """Keep progress output printable in Windows consoles using legacy code pages."""
    encoding = getattr(sys.stdout, "encoding", None) or "ascii"
    return str(value).encode(encoding, errors="backslashreplace").decode(encoding, errors="replace")


def download_one(item: dict) -> dict:
    title = item.get("name", "Untitled Act")
    item_id = item["uuid"]
    item_url = f"{BASE}/core/items/{item_id}"
    try:
        bitstream = choose_english_pdf(item)
        if not bitstream:
            return {"title": title, "item_uuid": item_id, "item_url": item_url, "status": "missing_english_pdf"}

        bitstream_id = bitstream.get("uuid") or bitstream.get("id")
        content_url = bitstream.get("_links", {}).get("content", {}).get("href")
        if not bitstream_id or not content_url:
            return {"title": title, "item_uuid": item_id, "item_url": item_url, "status": "missing_content_link"}

        named_file = bitstream.get("name") or f"{item_id}.pdf"
        prefix = safe_filename(Path(named_file).stem)
        filename = EXISTING_FILENAMES_BY_ITEM.get(item_id) or f"{prefix[:-4]}_{item_id[:8]}.pdf"
        destination = DESTINATION / filename
        expected_md5 = bitstream.get("checkSum", {}).get("value")
        existing_pdf = False
        existing_mismatch = False
        if destination.exists() and destination.stat().st_size > 5:
            with destination.open("rb") as existing_file:
                existing_pdf = existing_file.read(5) == b"%PDF-"
        if existing_pdf:
            actual_md5 = hashlib.md5(destination.read_bytes()).hexdigest()
            checksum_ok = bool(expected_md5) and actual_md5.casefold() == expected_md5.casefold()
            if checksum_ok or not expected_md5:
                return {
                    "title": title,
                    "item_uuid": item_id,
                    "bitstream_uuid": bitstream_id,
                    "filename": filename,
                    "item_url": item_url,
                    "content_url": content_url,
                    "status": "already_downloaded" if checksum_ok else "already_downloaded_unverified_checksum",
                    "expected_md5": expected_md5,
                    "actual_md5": actual_md5,
                    "md5_match": checksum_ok,
                    "bytes": destination.stat().st_size,
                    "sha256": sha256_file(destination),
                }
            existing_mismatch = True

        data = request_bytes(content_url)
        if not data.startswith(b"%PDF-"):
            return {
                "title": title,
                "item_uuid": item_id,
                "bitstream_uuid": bitstream_id,
                "item_url": item_url,
                "content_url": content_url,
                "status": "invalid_pdf_response",
                "response_bytes": len(data),
            }
        actual_md5 = hashlib.md5(data).hexdigest()
        checksum_ok = not expected_md5 or actual_md5.casefold() == expected_md5.casefold()
        if not checksum_ok:
            return {
                "title": title,
                "item_uuid": item_id,
                "bitstream_uuid": bitstream_id,
                "filename": filename,
                "item_url": item_url,
                "content_url": content_url,
                "status": "downloaded_md5_mismatch",
                "md5_match": False,
                "bytes": len(data),
                "expected_md5": expected_md5,
                "actual_md5": actual_md5,
            }
        if not expected_md5:
            return {
                "title": title,
                "item_uuid": item_id,
                "bitstream_uuid": bitstream_id,
                "filename": filename,
                "item_url": item_url,
                "content_url": content_url,
                "status": "downloaded_unverified_checksum",
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }
        temporary = destination.with_suffix(".pdf.part")
        temporary.write_bytes(data)
        temporary.replace(destination)
        return {
            "title": title,
            "item_uuid": item_id,
            "bitstream_uuid": bitstream_id,
            "filename": filename,
            "item_url": item_url,
            "content_url": content_url,
            "status": "refreshed_checksum_match" if existing_mismatch else "downloaded",
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "md5": actual_md5,
            "expected_md5": expected_md5,
            "md5_match": checksum_ok,
            "replaced_existing_checksum_mismatch": existing_mismatch,
        }
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError) as error:
        return {"title": title, "item_uuid": item_id, "item_url": item_url, "status": "error", "error": str(error)}


def main() -> int:
    DESTINATION.mkdir(parents=True, exist_ok=True)
    if MANIFEST_PATH.is_file():
        try:
            old_manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
            EXISTING_FILENAMES_BY_ITEM.update({
                result["item_uuid"]: result["filename"]
                for result in old_manifest.get("results", [])
                if result.get("item_uuid") and result.get("filename")
            })
        except (OSError, json.JSONDecodeError):
            print("Existing manifest could not be read; downloaded files will use source filenames.", file=sys.stderr)
    started = datetime.now(timezone.utc).isoformat()
    print("Reading the official India Code Central Acts catalogue…", flush=True)
    acts = list_central_acts()
    if not acts:
        raise RuntimeError("The Central Acts catalogue returned zero Act records.")

    manifest = {
        "source": "India Code — Government of India",
        "catalogue_url": f"https://indiacode.gov.in/collections/{COLLECTION_ID}",
        "api_source": BASE,
        "selection": "One English-language PDF from each Central Act's ORIGINAL bundle (English preferred; first PDF used when language metadata is absent).",
        "started_at": started,
        "catalogue_count": len(acts),
        "completed_count": 0,
        "results": [],
    }
    save_manifest(manifest)
    for index, act in enumerate(acts, start=1):
        result = download_one(act)
        manifest["results"].append(result)
        manifest["completed_count"] = index
        manifest["updated_at"] = datetime.now(timezone.utc).isoformat()
        save_manifest(manifest)
        print(f"[{index}/{len(acts)}] {result['status']}: {console_safe(result['title'])}", flush=True)
        time.sleep(REQUEST_DELAY_SECONDS)

    totals: dict[str, int] = {}
    for result in manifest["results"]:
        totals[result["status"]] = totals.get(result["status"], 0) + 1
    manifest["status_counts"] = totals
    manifest["finished_at"] = datetime.now(timezone.utc).isoformat()
    save_manifest(manifest)
    print(f"Finished. Catalogue={len(acts)}; status counts={totals}", flush=True)
    print(f"PDF folder: {DESTINATION}", flush=True)
    print(f"Manifest:   {MANIFEST_PATH}", flush=True)
    failed_statuses = {
        "error", "invalid_pdf_response", "downloaded_md5_mismatch",
        "already_downloaded_md5_mismatch", "downloaded_unverified_checksum",
        "already_downloaded_unverified_checksum",
    }
    failures = sum(count for status, count in totals.items() if status in failed_statuses)
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("Interrupted. The manifest was saved after each Act; rerun to resume.", file=sys.stderr)
        raise SystemExit(130)
