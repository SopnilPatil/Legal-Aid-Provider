## Current official PDF collection

The original 43,423-record JSONL package below was assembled from structured Act data and did not contain the later-downloaded official PDFs. The current project now stores official Acts, Rules, and Regulations PDFs in sibling `Data/official_*_pdfs/` folders. Prepare their text with `backend/rag/prepare_official_pdf_corpus.py`, then build the combined semantic and lexical indexes with the scripts documented in the project-root `README.md`.

The PDF extractor recorded 5,163 source PDFs. Text extraction failures and image-only pages are recorded in `Data/official_pdf_ingestion_manifest.json`; image-only pages require OCR.

# All Acts — Multi-Act Legal RAG Dataset

Generated from `All_Acts_dataset.jsonl`.

## Dataset summary
- Distinct Acts/law codes: 829
- Retrieval chunks: 43423
- Provision types: {"preamble": 1, "article": 584, "schedule": 162, "appendix": 24, "section": 42652}
- Invalid JSON lines: 0
- Duplicate chunk IDs: 0
- Empty text records: 0
- Chunks with source pages: 771
- Chunks without source pages: 42652

## Structure
- `acts/<LAW_CODE>/`: per-Act data files.
- `unified_legal_dataset.jsonl`: canonical unified chunk dataset.
- `act_registry.json`: master Act/law-code registry.
- `ingestion_manifest.json`: package-level statistics and limitations.

## Ingestion recommendation
Use each Act's `rag.jsonl` records (or the root unified JSONL) as the retrieval-chunk source. Do not separately embed `sections.json`, `schedules.json`, or other grouped JSON files unless you deliberately design deduplication and source-priority rules. Keep grouped files for structured lookup and display.

## Important
This package is structurally prepared from supplied JSONL records only. Original PDFs were not supplied. Legal correctness, official source matching, current status, amendments, repeals, commencement and Central/State jurisdiction have not been independently verified. Do not present this as a legally certified corpus.
