# Legal Aid Provider

Local Indian legal information portal with a source-grounded dispute chatbot.

## Project layout

- `backend/`: FastAPI service, authentication, chat, and RAG code. Local settings and credentials stay in `backend/.env`; dependency pins are in `backend/requirements.txt`.
- `Frontend/`: browser pages and chat interface. Retrieved legal sources are shown with each grounded answer.
- `Data/acts_Preprepared/`: structured Act files grouped by law.
- `Data/legal_data_pipeline/`: source registry, ingestion scripts, manifests, and the earlier 43,423-record structured Acts corpus.
- `Data/official_central_acts_pdfs/`, `Data/official_rules_pdfs/`, `Data/official_regulations_pdfs/`: original official PDFs.
- `Data/source_archives/`: ZIP copies of the downloaded PDF collections.
- `Data/official_pdf_legal_chunks.jsonl`: extracted chunks from PDFs that yielded text.
- `Data/legal_rag_corpus.jsonl`: combined structured and PDF-derived retrieval corpus, created by the index builder.
- `backend/rag/index/`: FAISS semantic index, metadata, and SQLite FTS5 lexical index.

## Prepare or refresh the legal RAG data

Run these commands from `backend/` using its virtual environment, in order:

```powershell
.\venv\Scripts\python.exe .\rag\prepare_official_pdf_corpus.py
.\venv\Scripts\python.exe .\rag\build_official_pdf_index.py
.\venv\Scripts\python.exe .\rag\build_lexical_index.py
```

PDF extraction can resume from `Data/official_pdf_ingestion_manifest.json`. Embedding checkpoints are stored under `backend/rag/index/official_pdf_index_progress/` while indexing runs. The two failed PDFs, and any PDFs with no extractable text, are recorded in the ingestion manifest. This extractor does not OCR image-only pages.

To audit the PDF files against their extraction and download manifests without modifying them, run from `backend/`:

```powershell
.\venv\Scripts\python.exe .\rag\audit_pdf_sources.py
```

The JSON report is written to `backend/rag/evaluations/results/pdf_source_audit.json`. A captured local file hash does not independently authenticate the publisher's copy.

The chatbot combines FAISS semantic search with SQLite FTS5 keyword search using reciprocal-rank fusion. It returns only retrieved provisions as legal sources; retrieved text is visible in the chat source cards. Users can permanently delete their account and its conversations/case records from the active database after confirming their current password. This does not erase administrator backup copies.

## Run locally

For a one-command run, first ensure local MySQL is running, then open PowerShell at the project root and execute `.\run_local.ps1`. It checks that the configured database is on this PC and reachable, checks the configured Ollama model, starts Ollama if needed, and runs the backend in that terminal, bound to `127.0.0.1`. Keep the terminal open while using the chatbot; press Ctrl+C to stop the backend. Open `http://127.0.0.1:8000/site/chat.html` for questions. The frontend sends requests to the backend's same-origin `/api` routes. If using the separate local frontend server on port 3002, its API calls route to the local backend on port 8000. To check GPU placement after a question, run `ollama ps` and inspect `PROCESSOR`.

If MySQL is not running and you want a local demo database, run `.\run_local.ps1 -UseLocalSqlite`. It stores new demo accounts and chats in `backend/legalaid_local.db`; the database starts empty and is separate from the configured MySQL database.

Before first startup, copy `backend/.env.example` to `backend/.env` and set `DATABASE_URL`, `SECRET_KEY` (at least 32 random bytes; generate with `python -c "import secrets; print(secrets.token_hex(32))"`), and any email settings you plan to use. Keep `.env` private. Passwords for new accounts and resets must be at least 12 characters and no more than 72 UTF-8 bytes.

1. The default provider is local Ollama (`LLM_PROVIDER=ollama`) with `OLLAMA_MODEL=llama3.2`. `OLLAMA_THINK=false` keeps models that support reasoning controls on their direct-answer mode. The app requests automatic GPU layer offload (`OLLAMA_NUM_GPU=-1`); Ollama chooses how many layers fit on the available GPU. Gemini remains optional: set `LLM_PROVIDER=gemini`, configure `GEMINI_API_KEY`, and review the [Gemini API terms](https://ai.google.dev/gemini-api/terms) before sending sensitive dispute details.
2. The one-command launcher above starts Ollama if needed and runs the API. For manual startup instead, open PowerShell in `backend/` and run `.\venv\Scripts\python.exe main.py`.
3. Open `http://127.0.0.1:8000/site/chat.html` to ask questions; FastAPI serves the frontend and API on the same origin.
4. Check RAG readiness at `http://127.0.0.1:8000/api/rag/status`.

The server defaults to `APP_HOST=127.0.0.1` and `APP_PORT=8000`. To use another port with the launcher, run `.\run_local.ps1 -Port 8001`.

If Windows also blocks port 8000, choose another available local port (for example 8001) in the same PowerShell window:

```powershell
$env:APP_PORT = '8001'
$env:FRONTEND_URL = 'http://127.0.0.1:8001/site'
.\venv\Scripts\python.exe .\main.py
```

Then open `http://127.0.0.1:8001/site/index.html`. Browser API requests use the current page's origin, and password-reset links follow `APP_PORT`.

The optional local cross-encoder reranker is disabled unless `RAG_RERANKER_MODEL` is set in `backend/.env`. Only already-downloaded local model files are loaded; the app never downloads reranker weights while serving requests. See [RAG_RESEARCH_AND_MODEL_SELECTION.md](RAG_RESEARCH_AND_MODEL_SELECTION.md) for the model comparison and evaluation plan.

## Data and legal-information limits

The PDFs were collected from the official source catalogue, but the current audit finds unresolved checksum mismatches or unverified checksums across the collections. Do not describe the local copies as byte-verified until those discrepancies are resolved. Extraction and indexing also do not independently verify commencement, amendments, repeal status, State applicability, or legal interpretation. Scanned pages need OCR before the chatbot can search their contents. Answers are legal information, not representation or a substitute for advice from a qualified advocate.
