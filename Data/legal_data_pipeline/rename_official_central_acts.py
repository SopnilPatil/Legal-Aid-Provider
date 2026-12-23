"""Rename downloaded Central Acts PDFs to readable Act-title filenames."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT.parent
PDF_DIR = DATA_DIR / "official_central_acts_pdfs"
MANIFEST_PATH = PDF_DIR / "download_manifest.json"
RENAME_LOG_PATH = PDF_DIR / "rename_manifest.json"
MAX_STEM_LENGTH = 170
INVALID_WINDOWS_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
RESERVED_WINDOWS_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def safe_stem(title: str) -> str:
    stem = INVALID_WINDOWS_CHARS.sub(" ", title)
    stem = re.sub(r"\s+", " ", stem).strip().rstrip(". ")
    stem = stem[:MAX_STEM_LENGTH].rstrip(". ") or "Central Act"
    if stem.split(".", 1)[0].upper() in RESERVED_WINDOWS_NAMES:
        stem = f"_{stem}"
    return stem


def write_json(path: Path, data: dict) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def main() -> int:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    results = manifest.get("results", [])
    if not results:
        raise RuntimeError("The download manifest has no Act records.")

    source_names = [result.get("filename") for result in results]
    if any(not name for name in source_names):
        raise RuntimeError("At least one Act record has no PDF filename.")
    source_paths = {name.casefold() for name in source_names}
    reserved_targets: set[str] = set()
    plan: list[dict] = []

    for result in results:
        old_name = result["filename"]
        item_id = result.get("item_uuid", "")
        base = safe_stem(result.get("title", "Central Act"))
        candidate = f"{base}.pdf"
        collision = candidate.casefold() in reserved_targets
        exists_outside_source_set = (
            (PDF_DIR / candidate).exists()
            and candidate.casefold() not in source_paths
        )
        if collision or exists_outside_source_set:
            suffix = item_id[:8] or uuid.uuid4().hex[:8]
            base = f"{base[:MAX_STEM_LENGTH - 11].rstrip() or 'Central Act'} [{suffix}]"
            candidate = f"{base}.pdf"
            counter = 2
            while candidate.casefold() in reserved_targets or (
                (PDF_DIR / candidate).exists() and candidate.casefold() not in source_paths
            ):
                candidate = f"{base} ({counter}).pdf"
                counter += 1

        reserved_targets.add(candidate.casefold())
        source = PDF_DIR / old_name
        target = PDF_DIR / candidate
        if not source.is_file():
            raise FileNotFoundError(f"Expected PDF is missing: {source}")
        plan.append({"item_uuid": item_id, "title": result.get("title", ""), "old": old_name, "new": candidate})

    # Stage all files to unique temporary names first so cycles and case-only
    # renames work safely on Windows.
    run_id = uuid.uuid4().hex
    staged: list[tuple[Path, Path, Path]] = []
    try:
        for entry in plan:
            source = PDF_DIR / entry["old"]
            target = PDF_DIR / entry["new"]
            if source.name == target.name:
                continue
            temporary = PDF_DIR / f".rename_{run_id}_{len(staged):04d}.pdf"
            source.rename(temporary)
            staged.append((temporary, target, source))

        for temporary, target, _source in staged:
            if target.exists():
                raise FileExistsError(f"Refusing to overwrite existing file: {target}")
            temporary.rename(target)
    except Exception:
        # Restore the original names if the rename stops partway through.
        for temporary, target, source in reversed(staged):
            current = target if target.exists() else temporary
            if current.exists() and not source.exists():
                current.rename(source)
        raise

    old_to_new = {entry["old"]: entry["new"] for entry in plan}
    for result in results:
        old_name = result["filename"]
        result["source_filename"] = old_name
        result["filename"] = old_to_new[old_name]
        result["renamed_at"] = datetime.now(timezone.utc).isoformat()
    manifest["updated_at"] = datetime.now(timezone.utc).isoformat()
    manifest["rename_rule"] = "Act title; invalid Windows filename characters replaced with spaces; title collisions receive the Act record ID."
    write_json(MANIFEST_PATH, manifest)

    rename_log = {
        "renamed_at": datetime.now(timezone.utc).isoformat(),
        "renamed_count": len(plan),
        "files": plan,
    }
    write_json(RENAME_LOG_PATH, rename_log)
    print(f"Renamed {len(plan)} Acts.")
    print(f"PDF folder: {PDF_DIR}")
    print(f"Updated manifest: {MANIFEST_PATH}")
    print(f"Rename log: {RENAME_LOG_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
