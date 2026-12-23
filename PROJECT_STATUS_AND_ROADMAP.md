# Legal Aid Provider — Build Status and Roadmap

**Project location:** `C:\Users\SOPNIL LAXUMAN\LegalAidProvider_LocalStorage\Aid_Provider 2`  
**Report date:** 6 November 2026  
**Status:** The 211,691-record combined corpus, FAISS semantic index, and SQLite FTS5 index are built. On 6 November 2026, the API was started on `127.0.0.1:8000` with the explicit local SQLite demo database; `/`, `/site/chat.html`, and `/api/rag/status` returned HTTP 200, and status reported semantic, lexical, and hybrid readiness with 211,691 dataset, vector, and FTS records. A synthetic Article 21 draft containing an unsupported quotation was withheld; a BNS Section 303 answer was checked against clause (2) in its retrieved source. Signup, login, account deletion, and rejection of a deleted account were verified through the live API with a disposable account that was removed. After a chat request, `ollama ps` reported 20% CPU / 80% GPU for `llama3.2:latest`. Keep the service bound to this PC only. The configured MySQL at `127.0.0.1:3307` was unavailable, so this running demo uses a separate SQLite database and has no MySQL account data. PDF source checksums remain unresolved, two PDFs still failed extraction, and manual answer-quality review, legal review, and production safeguards remain outstanding.

### Update — 6 November 2026

- The user moved the local API to port `8000`. Application defaults and run instructions now use `127.0.0.1:8000` (fallback `8001`) consistently, including the one-command launcher, password-reset pages, reset email links, and sample environment file. Port 8010 references in the historical verification notes below describe the earlier 3 November run.
- Fixed chat request handling so prior context stops before the latest user message, and trailing assistant messages are not passed to the generator as if they followed the current question.
- An initial in-app browser check found port 8000 unreachable. Starting the launcher with local socket access then succeeded; the API is currently running on `127.0.0.1:8000` with `-UseLocalSqlite`. Live checks returned 200 for the root and chat page and confirmed `ready=true`, with 211,691 dataset records, FAISS vectors, and FTS rows.
- Python syntax checks for the changed backend modules, the PowerShell launcher parse, and JavaScript syntax checks for the frontend scripts passed. The three new `backend/tests/test_query_context.py` regression checks passed, covering trailing assistant messages, missing user turns, and bounded history. The v0.2 retrieval evaluation completed after a cold load of the 211,691-record dataset/FAISS index and embedding model; Hit@5, Recall@5, MRR@5, and no-answer accuracy were all 1.00 across 14 synthetic queries (11 answerable, 3 unanswerable). Import plus model loading takes over two minutes on this laptop, so that evaluation is useful as a manual regression check but too slow for a quick startup health check. Its synthetic, unreviewed labels do not establish legal correctness.
- `run_local.ps1` correctly refuses its default MySQL mode because nothing is listening at `127.0.0.1:3307`. Added an explicit `-UseLocalSqlite` mode that writes to ignored `backend/legalaid_local.db` and does not migrate MySQL data. SQLite schema creation, SQLAlchemy URL parsing, and thread-safe SQLite connections were checked. The local Ollama executable and `llama3.2:latest` were available; the launcher started the API and kept the service running on port 8000.
- Live synthetic Article 21 requests returned the Constitution Article 21 chunk among five sources. A model draft included a false quotation; added `backend/rag/citation_guard.py` to reject double-quoted text absent from retrieved passages, strengthened the prompt, and corrected the localized fallback wording. After restart, the API withheld the bad draft and returned the source-consistency fallback. This blocks unsupported verbatim quotations; it does not verify every unquoted claim, so practitioner answer review remains required.
- A live synthetic BNS Section 303 punishment answer returned four sources with `BNS-SEC-303-CHUNK-001` first. Its first-conviction exception, repeat-conviction punishment, and low-value first-conviction community-service statements matched clause (2) in `BNS-SEC-303-CHUNK-004`. This is a single checked answer, not legal certification. After chat inference, `ollama ps` reported the model at 20% CPU / 80% GPU.
- The live homepage and chat page returned HTTP 200. The frontend analytics payload reported 829 structured Act codes, 211,691 searchable records, 2,987 local Rules PDFs, and 1,328 local Regulations PDFs; hybrid retrieval readiness was true.
- Live API signup/login/account deletion was verified against the separate SQLite demo DB using a disposable `.invalid` email account; the account was deleted and subsequent login was rejected. The configured MySQL database was not accessed or changed.

### Latest changes and current handoff — 3 November 2026

- **Constitution source:** the Constitution was already represented by 771 retrieval records in the base and combined corpora and in both indexes. Added the supplied 402-page diglot edition, labelled “As on 1 May 2026,” at `Data/official_constitution_pdfs/Constitution_of_India_as_on_2026-05-01.pdf`, with a source record and local SHA-256 in `Data/official_constitution_pdfs/source_record.json`. Search attaches an official Legislative Department link and a reference-edition label to those results. The existing 771 records were not rebuilt or re-embedded, and have not been reconciled to this PDF. Its hash identifies the supplied local copy; it is not a publisher checksum. Legal text review is still outstanding.
- **Multiple Acts in one chat:** query-context rules now live in `backend/rag/query_context.py` and are shared by the chat route and retrieval-evaluation runner. Explicit Article/Section/Act/Code questions search from the current question alone; recognizable follow-ups and selected case-fact replies carry recent user context. The shared-module behavior passed six focused cases and the v0.2 retrieval evaluation now includes two cross-Act switches.
- **Observed Constitution answer:** one direct call to the project chat handler for “What does Article 21 of the Constitution of India protect?” returned `CONSTITUTION-ARTICLE-21-CHUNK-001` as the top source. The generated answer also said Article 21 protects living “with dignity”; that phrase was not in the retrieved passage, so this one successful citation is not proof of claim-level grounding.
- **Runtime and port (historical, 3 November):** keep the app local to this PC at `127.0.0.1`; do not bind it to the LAN. A launch using explicit Uvicorn host/port on `127.0.0.1:8010` succeeded after the user's earlier `WinError 10013`. Current project defaults are port `8000`; use `8001` as the fallback.
- **Frontend visual pass:** replaced the previous dim gray-gold tokens with a readable ink, warm-brass, and evergreen palette in dark and light themes; rebuilt the home hero and topic cards; removed the typewriter/particle effects and emoji tiles; and aligned chat, account, navigation, and mobile page styling. The interactive behavior and local-only routes remain in place. A live browser screenshot review is still pending.
- **Corpus analytics:** `/api/rag/status` now reports distinct structured Act law codes, total combined searchable chunks, and current local Rules and Regulations PDF counts. The homepage renders these values in a refreshable table instead of hard-coding totals.
- **GPU inference:** this laptop has an NVIDIA GeForce RTX 2050 with 4 GB VRAM and driver 581.86. Ollama is configured by the app to request dynamic GPU layer offload (`OLLAMA_NUM_GPU=-1`), which allows Ollama to choose what fits; it may use both GPU and system RAM. The API is currently stopped, so actual model placement has not yet been confirmed with `ollama ps`. FAISS/FTS5 retrieval remains CPU-based; the optional cross-encoder is disabled and its installed PyTorch build is CPU-only.
- **Cleanup:** the earlier disposable API smoke run stalled. Its exact Python/Powershell processes were stopped, its temporary `.roadmap_api_smoke.db` and sidecars were removed, and the configured MySQL data was not used by that run.

### Prioritized next steps

1. **Presentation run:** the local API, chat page, RAG status, Ollama model, and one Article 21 response were verified on this PC. The processes are currently stopped at the user's request. Start them with the Section 6 commands immediately before the presentation and keep the browser on the localhost-only chat URL.
2. **Reconcile the Constitution edition:** compare indexed provisions and page references against the supplied 2026 PDF and an authoritative publication copy. Only replace/re-index Constitution content after verifying extraction and coverage; preserve current indexes until the replacement is validated.
3. **Expand legal answer evaluation:** v0.2 now checks two Act switches, but the 14-case synthetic set is development-only. Build a larger held-out, practitioner-reviewed set covering multiple acceptable sources, languages, State-specific law, abstention, claim support, and citations. Use it before selecting a reranker or changing FAISS + FTS5 + RRF.
4. **Repair source integrity and parser failures:** resolve Central Acts, Rules, and Regulations catalogue checksum gaps, and recover the two failed PDFs using a quality-checked source/parser. Re-run the read-only source audit before rebuilding any affected index.
5. **Validate product flows safely:** sign-up/login, reset, chat history, dispute create/delete, authorization, and error behavior against a disposable database. The prior disposable API smoke run stalled; fix its runner and confirm cleanup before repeating. Keep configured MySQL user data untouched.
6. **Complete legal and production review:** add State-specific sources where required; establish amendment/freshness checks and practitioner review; define retention and backup erasure; add encrypted backups, shared rate limiting, monitoring/rollback, and security review before any public deployment.
7. **Verify GPU offload at runtime:** start Ollama through `run_local.ps1`, submit one chatbot question, then run `ollama ps` in another terminal and confirm the `PROCESSOR` column reports GPU or a CPU/GPU split. The RTX 2050 has 4 GB VRAM, so full offload is not guaranteed. Keep the existing CPU retrieval path unless a separate GPU retrieval implementation is benchmarked and shown to fit this Windows setup.

## 1. What the project is building

Legal Aid Provider is a local Indian legal-information portal for people trying to resolve everyday disputes. Its chatbot retrieves relevant legal text from the project's local corpus, drafts a plain-language explanation and practical next steps, and displays the retrieved sources with the answer.

The product is designed to provide legal information, not to act as a lawyer or promise a case outcome. It should ask for important missing facts such as the State, dates, and type of dispute instead of assuming them.

## 2. Project folder arrangement

```text
Aid_Provider 2/
├── backend/
│   ├── .env                         local credentials and service configuration
│   ├── requirements.txt             Python dependencies
│   └── rag/
│       ├── index/                   existing and generated vector/lexical indexes
│       ├── query_context.py         shared multi-turn/multi-Act query policy
│       ├── prepare_official_pdf_corpus.py
│       ├── build_official_pdf_index.py
│       └── build_lexical_index.py
├── Data/
│   ├── acts_Preprepared/            per-Act structured files
│   ├── legal_data_pipeline/         prior structured corpus, registry, scripts, manifests
│   ├── official_central_acts_pdfs/  source PDFs
│   ├── official_rules_pdfs/         source PDFs
│   ├── official_regulations_pdfs/   source PDFs
│   ├── official_constitution_pdfs/  supplied 2026 Constitution edition and source record
│   ├── source_archives/             ZIP copies of the source collections
│   ├── .official_pdf_chunks/        resumable per-PDF extraction output
│   ├── official_pdf_legal_chunks.jsonl
│   └── legal_rag_corpus.jsonl       to be finalized by the combined index builder
├── Frontend/                        website and chat interface
├── README.md
└── .gitignore
```

The old folder name `data downloding  code` was renamed to `Data/legal_data_pipeline`. The three ZIP files were moved to `Data/source_archives`. An empty `official_central_acts_pdfs` folder shell at the project root was removed; the actual Acts PDFs are grouped under `Data/official_central_acts_pdfs` beside Rules and Regulations.

The dependency and environment files in `backend/` were compared with the corresponding files in `C:\Users\SOPNIL LAXUMAN\OneDrive\Desktop\Aid Provider\backend`. Their SHA-256 hashes match. The existing `.env` was already present in `Aid_Provider 2`; its secret values were not displayed or copied over. The new root `.gitignore` excludes `.env`, local database/runtime files, source PDF collections, archives, and generated large indexes/corpora.

## 3. Legal data currently available

### Structured Acts corpus

The prior prepared dataset contains **43,423 retrieval records** for **829 Acts/law codes**. Its existing FAISS index and metadata contain 43,423 matching entries. That dataset package was prepared from structured Act data before the official PDF collections were downloaded; it did not, by itself, include the new Rules and Regulations PDFs.

### Official PDF collections

| Collection | PDF files |
|---|---:|
| Central Acts | 848 |
| Central Rules | 2,987 |
| Central Regulations | 1,328 |
| **Total** | **5,163** |

### PDF text extraction

The new resumable extractor processed all **5,163 PDFs**, extracting text from **70,716 pages** and producing **168,268 searchable chunks**. It extracted text from 5,161 PDFs. Two files failed parsing and are recorded in `Data/official_pdf_ingestion_manifest.json`:

- `official_rules_pdfs/The UP Gram Nayayalaya Procedure and Practice Rules, 2009_117177ac.pdf`
- `official_regulations_pdfs/Circular No.-1014 2 2016-CX_61b1bc31.pdf`

No PDF was classified as having zero extractable text. The extractor does not perform OCR, so the absence of zero-text PDFs is not proof that every page is complete or legible. The two parser failures still need a fallback-parser or source-file recovery attempt.

The extracted corpus is at `Data/official_pdf_legal_chunks.jsonl`. The file-level progress and error report is `Data/official_pdf_ingestion_manifest.json`; the per-document resumable chunks are in `Data/.official_pdf_chunks/`.

## 4. Chatbot and RAG implementation in place

### Backend retrieval

- `backend/rag/search.py` now discovers the structured dataset without relying on the former misspelled parent-folder name.
- The existing FAISS search is combined with SQLite FTS5 keyword search using Reciprocal Rank Fusion (RRF). Semantic matching handles paraphrases; lexical matching helps with exact Act names, provision numbers, and phrases.
- Retrieval support accepts either a sufficiently strong semantic match or meaningful lexical coverage. Retrieval rank scores are not presented to the model as legal confidence.
- The combined corpus and index are selected only when their required combined files exist; until then, the old Acts index remains available as a fallback.
- `backend/rag/build_lexical_index.py` creates the SQLite FTS5 index from the combined corpus.

### Chat API and answer behavior

- The existing FastAPI chat endpoint retrieves legal text before generating an answer.
- The legal system prompt asks for plain-language law, careful application to supplied facts, practical low-risk steps, and focused follow-up questions. It tells the model not to invent laws, sections, deadlines, or procedures.
- `backend/rag/query_context.py` defines the shared multi-turn query policy used by the chat route and the retrieval-evaluation runner. It carries earlier user context for recognizable follow-ups or selected case-fact replies; explicit Article/Section/Act/Code references search from the current question alone to reduce cross-Act topic bleed.
- Chat input is limited to 40 messages and 4,000 characters per message; accepted roles are `user` and `assistant`.
- `GET /api/rag/status` reports dataset, semantic-index, and lexical-index readiness without exposing credentials.

### Chat interface

The existing `Frontend/chat.html` and `Frontend/script.js` already render answers and clickable legal-source cards. The source cards have been updated to display page numbers and official PDF filenames for PDF-derived passages. Clicking a source opens the full retrieved passage.

## 5. Completed combined index build

The combined build resumed from checkpoint **106,496 PDF chunks** and completed successfully:

- **168,268** official PDF chunks indexed; **0 duplicate IDs** skipped.
- **43,423** structured Acts records retained.
- **211,691** total unique records and FAISS vectors.
- `Data/legal_rag_corpus.jsonl`, `backend/rag/index/legal_rag_faiss.index`, and `backend/rag/index/legal_rag_metadata.json` were written.
- `backend/rag/index/legal_rag_lexical.sqlite` was built with **211,691 FTS5 records**.
- The runtime status inspection reports semantic, lexical, and hybrid readiness as `true` and confirms the dataset and FAISS vector counts match.

The first model load attempted online Hugging Face checks, which could not resolve from this environment. The cached `all-MiniLM-L6-v2` model was available; rerunning with `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1` completed the build.

The runtime check exposed a FAISS binding compatibility issue: `faiss.read_index` rejected the `Path` object. `backend/rag/search.py` now passes `str(INDEX_PATH)`, and the subsequent readiness check loaded the combined index successfully.

The build outputs are local generated files and remain excluded by `.gitignore`.

## 6. Rebuild or check readiness

To recreate the indexes from a compatible checkpoint, run from PowerShell:

```powershell
Set-Location 'C:\Users\SOPNIL LAXUMAN\LegalAidProvider_LocalStorage\Aid_Provider 2\backend'
$env:HF_HUB_OFFLINE='1'
$env:TRANSFORMERS_OFFLINE='1'
.\venv\Scripts\python.exe .\rag\build_official_pdf_index.py
.\venv\Scripts\python.exe .\rag\build_lexical_index.py
```

The offline environment variables are only needed when model downloads are unavailable but `all-MiniLM-L6-v2` is cached. To launch on this PC only, run:

```powershell
Set-Location 'C:\Users\SOPNIL LAXUMAN\LegalAidProvider_LocalStorage\Aid_Provider 2\backend'
$env:APP_HOST='127.0.0.1'
$env:APP_PORT='8000'
.\venv\Scripts\python.exe -m uvicorn main:app --host $env:APP_HOST --port $env:APP_PORT
```

For the one-command run, open PowerShell at the project root and execute `.\run_local.ps1`. It checks the configured Ollama model, starts Ollama if needed, and runs the backend in that terminal, bound to `127.0.0.1`. Use `.\run_local.ps1 -Port 8001` if port 8000 is unavailable. Open `http://127.0.0.1:8000/site/chat.html` to use the chatbot and `http://127.0.0.1:8000/api/rag/status` to check readiness. The previous explicit Uvicorn command was also verified in a live run. Press `Ctrl+C` in the terminal to stop the backend.

## 7. Remaining work and recommended roadmap

### Exercise and tune hybrid RAG

- A versioned synthetic retrieval smoke dataset and runner are now available at `backend/rag/evaluations/retrieval_smoke_v0_1.json` and `backend/rag/run_retrieval_evaluation.py`. Run output is stored at `backend/rag/evaluations/results/retrieval_smoke_v0_1.json`.
- On 3 November 2026, the 12-case development smoke set produced Hit@5 1.00, mean Recall@5 1.00, MRR@5 1.00 over 9 answerable queries, and correct abstention on 3/3 no-answer queries. Cases include exact statute references, everyday English paraphrases, Hindi/Tamil consumer queries, contract debt, a follow-up, and unsupported/state-specific scenarios. These are synthetic labels, hand-authored and not practitioner-reviewed; the score is a regression signal, not a representative quality estimate or launch gate.
- Added `backend/rag/evaluations/retrieval_smoke_v0_2.json` with two Act-switching scenarios; the runner now uses the same `backend/rag/query_context.py` policy as the chat route. The 14-case local run returned Hit@5 1.00, Recall@5 1.00 and MRR@5 1.00 for 11 answerable cases, with correct abstention on 3/3 no-answer cases. Both cross-Act cases retrieved their expected source at rank 1. The result is `backend/rag/evaluations/results/retrieval_smoke_v0_2.json`. This is a synthetic development check, not practitioner-reviewed or representative legal-quality evidence.
- The runner does retrieval only and makes no LLM or database calls. Before tuning or choosing a reranker, create a larger held-out, practitioner-reviewed set with multiple acceptable passages, answerability judgments, language and state coverage, and citation-support review. Evaluate retrieval, grounded answers, abstention, and latency separately.

### Improve coverage and source quality

- Retry the two failed PDFs with an alternate parser or re-download them from the official catalogue; update the manifest and rebuild affected chunks/index entries.
- Pipeline inspection (3 November 2026) found that the Central Acts, Rules, Regulations, and rename scripts had been relocated under `Data/legal_data_pipeline/` but still wrote to subfolders beside the scripts. The extract/build pipeline reads the sibling folders under `Data/`. Updated downloader and rename destinations to those canonical folders. Changed download-run exit status so checksum mismatches and files without verified checksums are not reported as a clean run. New Rules/Regulations downloads are now promoted from temporary files only after matching the catalogue MD5; a mismatch preserves any existing destination file. Central Acts reruns reuse the readable filename in the previous manifest to avoid duplicate files after title-based renames, re-fetch checksum-mismatched files, and replace an existing file only if the fresh bytes match the catalogue MD5. These fixes prevent a future refresh from writing into an ignored, un-ingested nested directory or replacing good files with unverified bytes. The current source files still need a rerun and audit.
- A read-only audit is now available as `backend/rag/audit_pdf_sources.py`; its report is `backend/rag/evaluations/results/pdf_source_audit.json`. Run it after any refresh and before rebuilding the index. It checks files against the extraction manifest and the available download manifests, and explicitly distinguishes captured local hashes from publisher authentication.
- Audit results (3 November 2026): all 5,163 PDFs are listed in the extraction manifest and none changed since extraction. The 848 Central Acts all have catalogue MD5 mismatches; only 4 have captured SHA-256 values, and those match the current files. The complete Rules manifest has 3,104 catalogue results: 2,987 existing files are marked checksum-unverified and 117 entries have no English PDF; a second older Rules manifest is incomplete at 72/3,104. The Regulations manifest has 1,338 catalogue results and all 1,328 local PDFs have MD5 mismatches. The audit archive repeats the Central Acts manifest and is not independent publisher verification. One parser error remains in Rules and one in Regulations. A sampled Act PDF parses and its archive copy has identical bytes, but that does not authenticate the publisher's original bytes. Resolve source-integrity gaps before describing these downloads as fully verified. Existing PDFs, archives, manifests, corpus, and indexes were not rewritten in this step.
- DSpace's Bitstream model defines its checksum as a checksum of the bitstream content for integrity checking, and its REST contract says the checksum is calculated server-side when a file is received ([Bitstream source](https://github.com/DSpace/DSpace/blob/main/dspace-api/src/main/java/org/dspace/content/Bitstream.java), [REST contract](https://github.com/DSpace/RestContract/blob/main/workspaceitem-data-upload.md)). The audit mismatches therefore remain unresolved integrity findings; the public API host was not reachable from this environment to independently re-fetch and compare a source file.
- Recovery investigation (3 November 2026): a separate PyMuPDF parser read all 14 pages of the Uttar Pradesh rules PDF, including the malformed page that pypdf cannot parse, but embedded-font mappings produced visibly corrupted Hindi text. It read all four circular pages, but that text was also corrupted. These outputs were rejected for indexing. IndiaCode has cleaner alternative copies ([UP Rules English PDF](https://upload.indiacode.nic.in/showfile?actid=AC_UP_88_480_00015_00015_1656315949742&filename=the_uttar_pradesh_gram_nyayalaya_procedure_2009_eng.pdf&type=rule), [2016 CX Circular PDF](https://upload.indiacode.nic.in/showfile?actid=AC_CEN_2_2_00036_A1944-01_1671705649438&filename=circ1014-2016cx.pdf&type=circular)), but direct downloads from its host timed out during this run. Keep the originals and manifest errors; retry from an accessible official source or an OCR workflow with page-by-page quality review.
- Add OCR for any scanned or image-only pages discovered during manual review.
- Record source URL, download date, Act/rule/regulation identifier, page range, and document version more visibly in source cards.
- PDF source cards now include a safe India Code source link when a matching download-manifest record supplies one, plus a clear label when the local file checksum mismatches or has not been verified. The API enriches source metadata from the existing manifests at startup; it does not rewrite the corpus. Per-document download dates and reliable legal-version metadata are still missing.
- The Constitution was already present as 771 structured retrieval records in the base and combined corpus, with matching FAISS/FTS5 rows. Added the project owner's supplied 402-page diglot PDF, marked “As on 1 May 2026,” under `Data/official_constitution_pdfs/`. Added a source record with its local SHA-256 fingerprint and the Legislative Department's official documents page. Runtime retrieval attaches this as a reference edition and official link, with an explicit warning that the existing chunks have not been reconciled to the supplied PDF; the frontend allows the Legislative Department domain. The existing legal text and vectors were not rewritten or re-embedded. The supplied bytes have not been compared with a publisher checksum, and the text remains unreviewed by a legal practitioner.
- `GET /api/rag/status` now reports PDF chunk counts by source-integrity status separately from whether FAISS and FTS indexes loaded. Runtime validation found 211,691 corpus/index/FTS records, but `all_local_copies_match_catalogue_checksum=false`: 50,836 PDF chunks map to checksum mismatches and 117,432 to unverified local copies. This keeps structural index readiness distinct from source-byte verification.

### Legal-content safeguards

- Define a source-update workflow that checks amendments, commencement, repeal status, and document freshness before labeling an answer current.
- Add State-specific sources where needed; the present collections are Central documents and do not establish every State-specific rule.
- Make the assistant clearly distinguish the text of law from practical suggestions, ask for missing facts, and route urgent/high-stakes matters to qualified advocates or legal aid providers.
- Have qualified Indian legal practitioners review the corpus, citations, and example dispute guidance before public use. The downloaded documents and automated extraction are not legal certification.

### Product and production readiness

- Verify sign-up/login, password reset, chat history, dispute create/delete, and error handling in the running portal.
- Local process rate limits and a factual privacy/data-handling notice are now in place. Authenticated account deletion now removes the account, conversations, and case records from the active database after password confirmation. Define retention and backup-erasure periods, add shared rate limiting and encrypted database backups, and complete security review before internet deployment.
- The UI exposes eight answer languages, but retrieval remains English-centric. Compare Qwen generation and a multilingual embedder/reranker against judged Hindi, Tamil, Telugu, Bengali, Marathi, Gujarati, and Kannada questions.
- Add monitored data refreshes and index-version rollback so a failed update cannot replace a working legal corpus.

## 8. Verification performed for this report

- Confirmed 5,163 source PDFs, 168,268 extracted PDF chunks, 70,716 text-bearing pages, and the two parser errors from the ingestion manifest.
- Streamed both source corpora and confirmed 211,691 total records, no duplicate IDs across the datasets, and no empty text records.
- Completed the combined FAISS and FTS5 builds; both contain 211,691 records/vectors.
- Confirmed the live API, mounted frontend, and RAG status endpoints respond with HTTP 200. Hybrid readiness is true and the dataset and FAISS vector counts match at 211,691.
- Connected read-only to the configured MySQL 8.0.45 database, confirmed the current `users`, `conversations`, and `disputes` schema and row counts (2, 24, and 0), and did not read user records. Restarted the API using this database; counts remained unchanged.
- Ollama is configured as the default provider. The local Ollama API reports `llama3.2:latest`; after the latest code changes, the API root and privacy page returned HTTP 200, and RAG status reported ready with 211,691 dataset records, vectors, and lexical rows.
- Manual local chat checks were performed on four earlier synthetic questions. One additional synthetic consumer-refund chat after the latest changes returned an answer and five Consumer Protection Act sources. A focused citation-guard check rejected “Section 84 makes the product seller liable” against the Section 84 product-manufacturer heading and accepted matching manufacturer attribution. These checks do not establish legal correctness beyond the cases exercised. No automated test suite was run.
- Account-deletion behavior was exercised against a disposable in-memory SQLite database: an incorrect password left the user and both related records intact; the correct password removed the user, conversation, and case; the deleted account's prior token was rejected by the history authorization check. The configured MySQL user records were not modified.
- After restarting the live API, `/site/chat.html` and `/site/privacy.html` returned HTTP 200, OpenAPI exposed `DELETE /api/auth/account`, an unauthenticated delete returned 401, and RAG readiness remained true at 211,691/211,691/211,691. No live account deletion was performed against MySQL.
- The user's initial Uvicorn launch showed Windows `WinError 10013`. `backend/main.py` reads `APP_HOST`/`APP_PORT` and defaults to `127.0.0.1:8010`; CORS follows the configured port, browser API calls use same-origin `/api`, and local password-reset links follow the chosen port. Read-only port inspection found no listener on 8000/8010/8011 and no excluded range covering those ports. A later explicit launch on `127.0.0.1:8010` succeeded; `/`, `/api/rag/status`, and `/site/chat.html` returned successfully. The API was then stopped at the user's request. A regular interactive PowerShell launch should still be followed using the exact Section 6 command.
- The live `/api/chat` request for “What does Article 21 of the Constitution of India protect?” returned an answer and `CONSTITUTION-ARTICLE-21-CHUNK-001` as its top source. The answer also said “with dignity,” which the returned passage did not state; this demonstrates that valid retrieval/citation alone does not ensure claim-level grounding. The chat request did not save history.
- Six focused query-context cases passed, and the shared-module v0.2 retrieval run passed 14 synthetic cases, including both directions of Act switching and the existing follow-up case. Overall retrieval metrics were Hit@5 1.00, Recall@5 1.00, MRR@5 1.00 on 11 answerable cases and 3/3 no-answer abstentions. These focused and synthetic checks are not a full automated suite or legal-quality benchmark.
- A disposable API integration smoke run using `.roadmap_api_smoke.db` stalled. The exact Python process and its PowerShell parent were stopped, then the temporary DB and sidecars were deleted. This run did not use configured MySQL records. Rework that flow before repeating API integration checks.

## 9. System review findings

- Topic selectors and everyday-language cues now add controlled query hints and filter candidate source Acts by dispute area; the earlier single-`law_code` citation cutoff has been removed.
- Topic mappings are heuristic and need review against a broader labelled question set; they can exclude relevant laws that are missing from the map.
- The legacy Acts corpus has source page data on only 771 of 43,423 records. PDF chunk metadata has filenames and page numbers, but neither corpus stores source URLs, download dates, or document versions on each record.
- History titles/topics now render with DOM text APIs; case fields are HTML-escaped and case deletion is scoped to the owning account.
- RAG status now checks FTS5 schema and row count against the active corpus.
- Answered legal responses are checked for explicit Act/year and section references absent from the retrieved metadata; a localized fallback is returned on a mismatch. This does not prove that each uncited factual claim is supported.
- The citation check also rejects a detected product-seller/product-manufacturer role reversal when the cited section heading identifies the other role. This narrow check does not establish semantic entailment or verify all legal claims.
- Gemini remains optional and is not the default; if deliberately selected, messages are sent to the cloud provider.
- This local prototype is not production-ready until legal source freshness and State coverage, account deletion/retention, shared rate limits, encrypted backups, security review, and practitioner review are addressed.

## 10. Retrieval research and selected architecture

The primary-source comparison and model decision are recorded in [RAG_RESEARCH_AND_MODEL_SELECTION.md](RAG_RESEARCH_AND_MODEL_SELECTION.md). The active architecture remains dense FAISS plus FTS5 with RRF; a bounded 30-passage shortlist can optionally be reranked by a local cross-encoder. `RAG_RERANKER_MODEL` is unset because model weights are not installed and Indian legal quality has not been evaluated. RRF remains the live ranking method until a judged evaluation set shows that reranking improves citation support without unacceptable CPU latency.

The 3 November 2026 smoke evaluation scored 1.00 Hit@5, Recall@5, and MRR@5 on 9 answerable synthetic queries, plus 3/3 correct no-answer abstentions. This should not be interpreted as evidence that FAISS (or any ranking method) is generally superior: the dataset is tiny, development-only, and its expected IDs have not had legal-practitioner review. No alternative vector database or ranking model was substituted. Current retrieval also uses an exact Act/section lookup for explicit citations; FAISS remains the dense semantic candidate retriever, and FTS5/RRF support lexical queries and fused ranking. Benchmark alternatives such as hybrid retrieval and cross-encoder reranking on a held-out judged corpus before changing this architecture.

This step also updated the history UI to render stored values with `textContent`, expanded citations across supported PDF source files, strengthened FTS5 readiness checks to compare schema and record count, and removed the in-memory answer cache. The latest API check reported hybrid readiness with 211,691 dataset, FAISS, and lexical records; the mounted root and privacy page both returned HTTP 200.

Synthetic local chat review observed unrelated citations and an unsupported Consumer Protection Act, 1986 reference when retrieval returned no sources. Retrieval now infers the issue area, expands the search with controlled legal concepts, filters source laws and passages against issue cues, and prioritizes matching provision headings. Legal queries with no relevant evidence return a fixed localized abstention without calling the generator. Follow-up results: consumer product issue returned the Consumer Protection Act, 2019 product-liability provisions; unpaid-salary issue returned central wage/employment provisions; a rental-deposit question and a fictional statute question abstained without citations. These are four synthetic examples, not a legal quality certification.

The local generator pilot used the same retrieved consumer-law passages for Llama 3.2 and Qwen3.5 2B. In the English sample, Llama completed in about 25–29 seconds and gave a shorter answer; Qwen took about 47 seconds and incorrectly attributed a seller-liability rule to Section 84, whose supplied heading and text concern product manufacturers. The same Qwen model did not finish the Tamil sample within 120 seconds. These are small synthetic observations, not a benchmark; keep Llama as the active model. The chat citation guard now checks this known seller/manufacturer mismatch against section headings, in addition to verifying that named sections exist among sources. The guard remains a narrow consistency filter, not claim-level legal verification.

Authentication hardening now rejects a missing/short JWT signing key, normalizes email addresses, requires 12-character account/reset passwords, rejects bcrypt inputs beyond 72 UTF-8 bytes, escapes password-reset email HTML, restricts CORS to the two local portal origins, and rate-limits local API routes in process memory. The local signing key was rotated because the configured value was below 32 bytes; current sessions must sign in again. The rate limiter is single-process and is not sufficient for a public multi-worker deployment.

## 11. Ollama provider and local runtime

`backend/services/llm_service.py` supports local Ollama and optional Gemini. Ollama is now the default in code and is selected in `backend/.env`; the configured `llama3.2:latest` model is present on the machine. Gemini can be selected by setting `LLM_PROVIDER=gemini` and configuring `GEMINI_API_KEY` locally.

The API and frontend are served together at `http://127.0.0.1:8010/site/index.html` when the backend is running; `APP_PORT` can override this address. A previous read-only inspection confirmed MySQL 8.0.45, the application tables, and row counts of 2 users, 24 conversations, and 0 disputes. The API used the configured MySQL database during a prior successful run; no user records were read or modified. `FRONTEND_URL` points to the mounted site path for password-reset links. These are historical runtime observations, not a claim that the API or MySQL service is currently running.

Ollama inference runs locally on this machine. The executable is installed and the configured local model is `llama3.2`; the latest local model listing showed `llama3.2:latest` and `qwen3.5:2b`. The Ollama process is currently stopped. `backend/services/llm_service.py` sends `num_gpu=-1`, Ollama's automatic layer-selection mode, for chat generation. The host has an RTX 2050 (4 GB VRAM) and a working NVIDIA driver, but live inference placement is not yet verified; use `ollama ps` after a chat request to see whether it loaded fully or partly on GPU. FAISS and SQLite FTS5 retrieval still run on CPU. The optional cross-encoder reranker remains disabled, and the installed PyTorch is a CPU build, so no Python reranking work is moved to the GPU.

## 12. Follow-up fix after reviewing the bribery screenshot

The screenshot showed a chatbot response without a legal-source card, followed by a generic refusal when the user asked which Acts applied. The cause was legal-intent classification: `bribe`/`bribery` were missing from `LEGAL_INTENT_TERMS`, and the singular `act` term did not match the plural `acts`. The request was therefore sent to the general-chat prompt instead of the legal retrieval prompt.

The intent list includes bribery/corruption wording, Prevention of Corruption Act references, and plural legal terms such as `acts`, `sections`, and `provisions`. The existing 43,423-record corpus contains Prevention of Corruption Act section records, including Sections 7 and 8. Routing was then changed so substantive user questions are tried against legal retrieval even when they lack formal legal keywords; short greetings and common product-help phrases still bypass retrieval. A legal-intent response with no sufficiently supported source is instructed not to cite unrelated provisions. Relevant retrieval evidence itself can now mark a plain-language query as legal and feed the source cards. Restart the backend to load these changes. The combined Acts/Rules/Regulations hybrid index is now complete; see Section 5.


## 13. Privacy, account controls, and local safeguards

Added `Frontend/privacy.html` as a factual data-handling notice and removed Google Fonts so the portal no longer requests fonts from a third party. The notice states that signed-in chats/cases are stored in the configured database, local Ollama is the default, Gemini would send messages to Google if configured, and data has no automatic expiration. Users can delete conversations, individual case records, and now their account plus related active database records after password confirmation. Administrator backups are outside the app's deletion control; retention and backup-erasure periods still need an operational policy. Added authenticated, owner-scoped dispute deletion. Rate limiting is per-process and intentionally documented as insufficient for public multi-worker hosting.
