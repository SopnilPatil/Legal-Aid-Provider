"""Download one English PDF per record in India Code's Central Regulations collection."""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT.parent
DESTINATION = DATA_DIR / "official_regulations_pdfs"
MANIFEST_PATH = DESTINATION / "central_regulations_download_manifest.json"
BASE = "https://indiacode.gov.in/server/api"
COLLECTION_ID = "f21fcf2d-39f9-4c81-99ce-f67e1fe59276"
COLLECTION_URL = f"https://indiacode.gov.in/collections/{COLLECTION_ID}"
PAGE_SIZE = 100
MAX_WORKERS = 4
USER_AGENT = "LegalAidProvider-CentralRegulationsDownloader/1.0 (sequential per-item public record downloads)"
INVALID_FILENAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
manifest_lock = threading.Lock()


def api_url(path: str, **params: object) -> str:
    return f"{BASE}/{path}?{urllib.parse.urlencode(params)}"


def request_bytes(url: str) -> bytes:
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": USER_AGENT, "Accept": "application/json, application/pdf, */*"},
            )
            with urllib.request.urlopen(req, timeout=120) as response:
                return response.read()
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            last_error = error
            if attempt < 2:
                time.sleep(1.5 * (attempt + 1))
    assert last_error is not None
    raise last_error


def get_json(url: str) -> dict:
    return json.loads(request_bytes(url).decode("utf-8-sig"))


def write_manifest(manifest: dict) -> None:
    # OneDrive can deny atomic renames while syncing this directory. Write the
    # dedicated manifest directly so the download can continue in synced folders.
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


def safe_filename(title: str, item_id: str) -> str:
    stem = INVALID_FILENAME.sub(" ", title)
    stem = re.sub(r"\s+", " ", stem).strip().rstrip(". ") or "Central Regulation"
    stem = stem[:150].rstrip(". ") or "Central Regulation"
    return f"{stem}_{item_id[:8]}.pdf"


def list_rules() -> list[dict]:
    rules: list[dict] = []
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
        search_result = payload.get("_embedded", {}).get("searchResult", {})
        objects = search_result.get("_embedded", {}).get("objects", [])
        page_info = search_result.get("page", {})
        if not page_info and not objects:
            raise RuntimeError(f"India Code returned no Regulations results at page {page}.")
        total_pages = int(page_info.get("totalPages", page + 1))
        for result in objects:
            item = result.get("_embedded", {}).get("indexableObject")
            if item:
                rules.append(item)
        page += 1
        print(f"Catalogue page {page}/{total_pages}: {len(rules)} Regulations", flush=True)
    return rules


def choose_english_pdf(item: dict) -> dict | None:
    bundles_data = get_json(f"{BASE}/core/items/{item['uuid']}/bundles")
    bundles = bundles_data.get("_embedded", {}).get("bundles", [])
    original = next((bundle for bundle in bundles if bundle.get("name", "").upper() == "ORIGINAL"), None)
    if not original:
        return None
    bitstreams_url = original.get("_links", {}).get("bitstreams", {}).get("href")
    if not bitstreams_url:
        return None
    bitstreams_data = get_json(bitstreams_url)
    pdfs = [
        stream
        for stream in bitstreams_data.get("_embedded", {}).get("bitstreams", [])
        if stream.get("name", "").lower().endswith(".pdf")
    ]
    if not pdfs:
        return None

    def is_english(stream: dict) -> bool:
        titles = stream.get("metadata", {}).get("dc.title", []) or []
        return any(str(title.get("language", "")).casefold() == "english" for title in titles)

    return next((stream for stream in pdfs if is_english(stream)), pdfs[0])


def md5_bytes(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def download_one(item: dict) -> dict:
    title = item.get("name", "Untitled Regulation")
    item_id = item["uuid"]
    item_url = f"{BASE}/core/items/{item_id}"
    filename = safe_filename(title, item_id)
    destination = DESTINATION / filename
    try:
        bitstream = choose_english_pdf(item)
        if not bitstream:
            return {"title": title, "item_uuid": item_id, "item_url": item_url, "status": "missing_english_pdf"}
        bitstream_id = bitstream.get("uuid") or bitstream.get("id")
        content_url = bitstream.get("_links", {}).get("content", {}).get("href")
        if not bitstream_id or not content_url:
            return {"title": title, "item_uuid": item_id, "item_url": item_url, "status": "missing_content_link"}

        expected_md5 = bitstream.get("checkSum", {}).get("value")

        if destination.is_file() and destination.stat().st_size > 5:
            with destination.open("rb") as existing:
                is_pdf = existing.read(5) == b"%PDF-"
            if is_pdf:
                existing_md5 = md5_bytes(destination.read_bytes())
                if not expected_md5:
                    return {
                        "title": title, "item_uuid": item_id, "bitstream_uuid": bitstream_id,
                        "filename": filename, "item_url": item_url, "content_url": content_url,
                        "status": "already_downloaded_unverified_checksum",
                        "bytes": destination.stat().st_size, "actual_md5": existing_md5,
                    }
                if existing_md5.casefold() == expected_md5.casefold():
                    return {
                        "title": title, "item_uuid": item_id, "bitstream_uuid": bitstream_id,
                        "filename": filename, "item_url": item_url, "content_url": content_url,
                        "status": "already_downloaded", "bytes": destination.stat().st_size,
                        "expected_md5": expected_md5, "actual_md5": existing_md5, "md5_match": True,
                        "sha256": hashlib.sha256(destination.read_bytes()).hexdigest(),
                    }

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
        actual_md5 = md5_bytes(data)
        if not expected_md5:
            return {
                "title": title, "item_uuid": item_id, "bitstream_uuid": bitstream_id,
                "filename": filename, "item_url": item_url, "content_url": content_url,
                "status": "downloaded_unverified_checksum", "bytes": len(data),
                "actual_md5": actual_md5,
            }
        matches = actual_md5.casefold() == expected_md5.casefold()
        if not matches:
            return {
                "title": title, "item_uuid": item_id, "bitstream_uuid": bitstream_id,
                "filename": filename, "item_url": item_url, "content_url": content_url,
                "status": "downloaded_md5_mismatch", "bytes": len(data),
                "expected_md5": expected_md5, "actual_md5": actual_md5, "md5_match": False,
            }
        temporary = destination.with_name(f".{destination.name}.{uuid.uuid4().hex}.part")
        temporary.write_bytes(data)
        temporary.replace(destination)
        return {
            "title": title,
            "item_uuid": item_id,
            "bitstream_uuid": bitstream_id,
            "filename": filename,
            "item_url": item_url,
            "content_url": content_url,
            "status": "downloaded",
            "bytes": len(data),
            "expected_md5": expected_md5,
            "actual_md5": actual_md5,
            "md5_match": matches,
            "sha256": hashlib.sha256(data).hexdigest(),
        }
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError) as error:
        return {"title": title, "item_uuid": item_id, "item_url": item_url, "status": "error", "error": str(error)}


def console_safe(value: str) -> str:
    encoding = getattr(sys.stdout, "encoding", None) or "ascii"
    return value.encode(encoding, errors="backslashreplace").decode(encoding, errors="replace")


def main() -> int:
    DESTINATION.mkdir(parents=True, exist_ok=True)
    print("Reading the official India Code Regulations catalogue...", flush=True)
    rules = list_rules()
    if not rules:
        raise RuntimeError("The India Code Regulations collection returned no records.")

    manifest = {
        "source": "India Code — Government of India",
        "catalogue_url": COLLECTION_URL,
        "api_source": BASE,
        "selection": "One English-language PDF from each Regulation's ORIGINAL bundle (English preferred; first PDF used when language metadata is absent).",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "catalogue_count": len(rules),
        "completed_count": 0,
        "max_workers": MAX_WORKERS,
        "results": [],
    }
    with manifest_lock:
        write_manifest(manifest)

    errors = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(download_one, item): item for item in rules}
        for index, future in enumerate(concurrent.futures.as_completed(futures), start=1):
            item = futures[future]
            try:
                result = future.result()
            except Exception as error:
                result = {
                    "title": item.get("name", "Untitled Regulation"),
                    "item_uuid": item.get("uuid"),
                    "status": "error",
                    "error": str(error),
                }
            if result["status"] in {
                "error", "invalid_pdf_response", "missing_content_link", "missing_english_pdf",
                "downloaded_md5_mismatch", "already_downloaded_unverified_checksum",
                "downloaded_unverified_checksum",
            }:
                errors += 1
            with manifest_lock:
                manifest["results"].append(result)
                manifest["completed_count"] = index
                manifest["updated_at"] = datetime.now(timezone.utc).isoformat()
                write_manifest(manifest)
            if index % 25 == 0 or result["status"] in {"error", "invalid_pdf_response", "missing_content_link", "missing_english_pdf"}:
                print(f"[{index}/{len(rules)}] {result['status']}: {console_safe(result['title'])}", flush=True)

    manifest["results"].sort(key=lambda result: result.get("title", "").casefold())
    counts: dict[str, int] = {}
    for result in manifest["results"]:
        counts[result["status"]] = counts.get(result["status"], 0) + 1
    manifest["status_counts"] = counts
    manifest["finished_at"] = datetime.now(timezone.utc).isoformat()
    with manifest_lock:
        write_manifest(manifest)
    print(f"Finished. Catalogue={len(rules)}; status counts={counts}", flush=True)
    print(f"PDF folder: {DESTINATION}", flush=True)
    print(f"Manifest:   {MANIFEST_PATH}", flush=True)
    return 0 if errors == 0 else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("Interrupted. The manifest contains completed entries; rerun to resume.", file=sys.stderr)
        raise SystemExit(130)
