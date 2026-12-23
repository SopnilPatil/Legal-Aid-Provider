import json
import os
import re
import sqlite3
from collections import Counter
from pathlib import Path

os.environ.setdefault('HF_HUB_OFFLINE', '1')
os.environ.setdefault('TRANSFORMERS_OFFLINE', '1')
import numpy as np
from rag.source_provenance import enrich_pdf_metadata, load_source_provenance

# Try importing faiss
try:
    import faiss
    FAISS_AVAILABLE = True
except ImportError:
    FAISS_AVAILABLE = False

try:
    from rag.embedding_service import generate_embedding
    EMBEDDING_AVAILABLE = True
except Exception:
    EMBEDDING_AVAILABLE = False


# ==========================================
# PROJECT PATHS
# ==========================================

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent
DATA_DIR = PROJECT_ROOT / "Data"
RULES_PDF_DIR = DATA_DIR / "official_rules_pdfs"
REGULATIONS_PDF_DIR = DATA_DIR / "official_regulations_pdfs"
CONSTITUTION_SOURCE_RECORD_PATH = (
    DATA_DIR / "official_constitution_pdfs" / "source_record.json"
)
_CONSTITUTION_SOURCE_RECORD = None


def _enrich_constitution_metadata(record: dict) -> None:
    """Attach current Constitution source details without rebuilding the indexes."""
    global _CONSTITUTION_SOURCE_RECORD
    row = record.get("metadata") or {}
    if row.get("law_code") != "CONSTITUTION" or not CONSTITUTION_SOURCE_RECORD_PATH.exists():
        return
    if _CONSTITUTION_SOURCE_RECORD is None:
        try:
            _CONSTITUTION_SOURCE_RECORD = json.loads(
                CONSTITUTION_SOURCE_RECORD_PATH.read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError):
            _CONSTITUTION_SOURCE_RECORD = {}
    source = _CONSTITUTION_SOURCE_RECORD
    row["source_url"] = source.get("official_source_url")
    row["reference_edition"] = source.get("edition")
    row["source_as_of"] = source.get("as_of_date")
    row["source_integrity_status"] = source.get("integrity_status", "not_verified")
    row["source_integrity_detail"] = source.get("integrity_detail")
    record["metadata"] = row


def find_dataset_path():
    """Find the prepared legal corpus without depending on its parent folder name."""
    for filename in ("unified_legal_dataset.jsonl", "All_Acts_dataset.jsonl"):
        matches = sorted(DATA_DIR.rglob(filename))
        if matches:
            return matches[0]
    return None


BASE_DATASET_PATH = find_dataset_path()
COMBINED_DATASET_PATH = DATA_DIR / "legal_rag_corpus.jsonl"
INDEX_DIR = BACKEND_DIR / "rag" / "index"
COMBINED_INDEX_PATH = INDEX_DIR / "legal_rag_faiss.index"
COMBINED_METADATA_PATH = INDEX_DIR / "legal_rag_metadata.json"
LEXICAL_INDEX_PATH = INDEX_DIR / "legal_rag_lexical.sqlite"

if all(path.exists() for path in (COMBINED_DATASET_PATH, COMBINED_INDEX_PATH, COMBINED_METADATA_PATH)):
    DATASET_PATH = COMBINED_DATASET_PATH
    INDEX_PATH = COMBINED_INDEX_PATH
    METADATA_PATH = COMBINED_METADATA_PATH
else:
    DATASET_PATH = BASE_DATASET_PATH
    INDEX_PATH = INDEX_DIR / "legal_faiss.index"
    METADATA_PATH = INDEX_DIR / "legal_metadata.json"


# ==========================================
# LOAD DATASET FOR FAISS LOOKUPS
# ==========================================

legal_records = {}

print("=" * 60)
print(f"LOADING LEGAL DATASET: {DATASET_PATH.name if DATASET_PATH else 'not found'}")
print("=" * 60)

if DATASET_PATH is not None and DATASET_PATH.exists():
    with DATASET_PATH.open("r", encoding="utf-8") as file:
        for line in file:
            line = line.strip()
            if not line:
                continue

            record = json.loads(line)
            rec_id = record["id"]
            _enrich_constitution_metadata(record)
            legal_records[rec_id] = record
    print(f"Dataset loaded: {len(legal_records)} records available to FAISS.")
else:
    print(f"WARNING: No unified_legal_dataset.jsonl or All_Acts_dataset.jsonl found under {DATA_DIR}")

STRUCTURED_ACT_CODES = set()
for _record in legal_records.values():
    _metadata = _record.get("metadata") or {}
    _law_code = _metadata.get("law_code") if isinstance(_metadata, dict) else None
    if _law_code and str(_metadata.get("provision_type") or "").casefold() != "pdf_chunk":
        STRUCTURED_ACT_CODES.add(str(_law_code).strip())


def _count_pdf_documents(folder: Path) -> int:
    """Count local source PDFs without reading their contents."""
    return sum(1 for path in folder.rglob("*.pdf") if path.is_file()) if folder.is_dir() else 0


SOURCE_PROVENANCE = load_source_provenance(DATA_DIR)
PDF_SOURCE_INTEGRITY_COUNTS = Counter()
for _record in legal_records.values():
    _metadata_row = _record.get("metadata") or {}
    if str(_metadata_row.get("provision_type") or "").casefold() == "pdf_chunk":
        enrich_pdf_metadata(_metadata_row, SOURCE_PROVENANCE)
        PDF_SOURCE_INTEGRITY_COUNTS[str(_metadata_row.get("source_integrity_status") or "provenance_missing")] += 1


def _normalize_law_name(value: str) -> str:
    value = re.sub(r"\b(?:18|19|20)\d{2}\b", "", (value or "").casefold())
    return " ".join(re.findall(r"[a-z0-9]+", value))


BASE_LAW_ALIASES = {
    "bns": "the bharatiya nyaya sanhita",
    "bnss": "the bharatiya nagarik suraksha sanhita",
    "bsa": "the bharatiya sakshya adhiniyam",
    "ipc": "the bharatiya nyaya sanhita",
    "indian penal code": "the bharatiya nyaya sanhita",
    "penal code": "the bharatiya nyaya sanhita",
    "crpc": "the bharatiya nagarik suraksha sanhita",
    "code of criminal procedure": "the bharatiya nagarik suraksha sanhita",
    "cpc": "the code of civil procedure",
    "civil procedure code": "the code of civil procedure",
    "ni act": "the negotiable instruments act",
    "negotiable instruments": "the negotiable instruments act",
    "evidence act": "the bharatiya sakshya adhiniyam",
    "indian evidence act": "the bharatiya sakshya adhiniyam",
    "constitution": "constitution of india",
}
KNOWN_LAWS = {
    _normalize_law_name(str((record.get("metadata") or {}).get("law_name") or ""))
    for record in legal_records.values()
    if (record.get("metadata") or {}).get("law_name")
}
KNOWN_LAWS.discard("")
def _canonical_law_key(value: str) -> str | None:
    canonical = _normalize_law_name(value)
    for known in KNOWN_LAWS:
        without_article = known.removeprefix("the ")
        if canonical == without_article or without_article.endswith(" " + canonical):
            return known
    return None

LAW_ALIASES = {}
for alias, target in BASE_LAW_ALIASES.items():
    resolved = _canonical_law_key(target)
    LAW_ALIASES[alias] = resolved if resolved else target
EXPLICIT_SECTION_PATTERN = re.compile(
    r"\b(?:sections?|secs?\.?)\s*(?:no\.?\s*)?(\d+[A-Za-z]?)\b",
    flags=re.IGNORECASE,
)
EXPLICIT_LAW_NAME_PATTERN = re.compile(
    r"\b(?:of|under)\s+(?:the\s+)?(.{1,120}?\b(?:act|code|sanhita|adhiniyam)\b)",
    flags=re.IGNORECASE,
)
SECTION_RECORDS: dict[tuple[str, str], list[str]] = {}
for record_id, record in legal_records.items():
    metadata_row = record.get("metadata") or {}
    if str(metadata_row.get("provision_type") or "").casefold() != "section":
        continue
    law_key = _normalize_law_name(str(metadata_row.get("law_name") or ""))
    section_match = re.search(r"\d+[A-Za-z]?", str(metadata_row.get("provision_number") or ""))
    if law_key and section_match:
        SECTION_RECORDS.setdefault((law_key, section_match.group(0).casefold()), []).append(record_id)


def _law_names_in_query(query: str) -> list[str]:
    normalized_query = _normalize_law_name(query)
    matches = {
        law for law in KNOWN_LAWS
        if law and (
            f" {law} " in f" {normalized_query} "
            or law in normalized_query
            or law.removeprefix("the ") in normalized_query
        )
    }
    for alias, canonical in LAW_ALIASES.items():
        if f" {_normalize_law_name(alias)} " in f" {normalized_query} ":
            matches.add(canonical)
    return sorted(matches, key=len, reverse=True)


def has_unavailable_explicit_section_reference(query: str) -> bool:
    """Detect an explicit citation to a non-existent section in a known Act or completely unknown Act."""
    section_numbers = [value.casefold() for value in EXPLICIT_SECTION_PATTERN.findall(query or "")]
    if not section_numbers:
        return False
    match = EXPLICIT_LAW_NAME_PATTERN.search(query or "")
    alias_present = any(
        f" {_normalize_law_name(alias)} " in f" {_normalize_law_name(query or '')} "
        for alias in LAW_ALIASES
    )
    if not match and not alias_present:
        return False
    law_names = _law_names_in_query(query or "")
    if not law_names:
        # User explicitly cited an unknown Act ("of/under the <Unknown> Act")
        return bool(match)
    # Historical codes like IPC/CrPC map to BNS/BNSS which have different section numbers;
    # allow search to retrieve their modern equivalents instead of blocking.
    query_lower = (query or "").lower()
    if any(alias in query_lower for alias in ("ipc", "crpc", "penal code", "criminal procedure", "evidence act")):
        return False
    return any(
        not any(SECTION_RECORDS.get((law_name, section_number)) for law_name in law_names)
        for section_number in section_numbers
    )


# ==========================================
# IPC/CrPC/Evidence Act -> BNS/BNSS/BSA SECTION CONCORDANCE
# ==========================================
# When users cite old section numbers (e.g. "Section 420 IPC"), the corpus
# uses the new BNS/BNSS/BSA numbering.  This table maps the most commonly
# referenced old sections to their modern equivalents so the exact-section
# lookup returns the correct provision.

# IPC -> BNS
_IPC_BNS = {
    "302": ["101"],        # Murder
    "304": ["105"],        # Culpable homicide not amounting to murder
    "304a": ["106"],       # Death by negligence
    "306": ["108"],        # Abetment of suicide
    "307": ["109"],        # Attempt to murder
    "323": ["115"],        # Voluntarily causing hurt
    "324": ["118"],        # Voluntarily causing hurt by dangerous weapons
    "326": ["118"],        # Voluntarily causing grievous hurt by dangerous weapons
    "354": ["74"],         # Assault or criminal force to woman with intent to outrage modesty
    "363": ["137"],        # Kidnapping
    "376": ["63"],         # Rape
    "379": ["303"],        # Theft
    "380": ["305"],        # Theft in dwelling house
    "384": ["308"],        # Extortion
    "392": ["309"],        # Robbery
    "395": ["310"],        # Dacoity
    "406": ["316"],        # Criminal breach of trust
    "415": ["318"],        # Cheating
    "420": ["318"],        # Cheating and dishonestly inducing delivery of property
    "498a": ["85"],        # Cruelty by husband or relatives of husband
    "499": ["356"],        # Defamation
    "500": ["356"],        # Punishment for defamation
    "506": ["351"],        # Criminal intimidation
    "34": ["3"],           # Acts done by several persons in furtherance of common intention
    "120b": ["61"],        # Criminal conspiracy
    "107": ["45"],         # Abetment of a thing
    "147": ["189"],        # Rioting
    "148": ["190"],        # Rioting armed with deadly weapon
    "153a": ["196"],       # Promoting enmity between groups
    "279": ["281"],        # Rash driving
    "294": ["296"],        # Obscene acts and songs
    "295a": ["299"],       # Deliberate and malicious acts to outrage religious feelings
    "375": ["63"],         # Definition of rape
    "377": ["69"],         # Unnatural offences
    "504": ["352"],        # Intentional insult with intent to provoke breach of peace
    "509": ["79"],         # Word, gesture or act intended to insult modesty of woman
}
# CrPC -> BNSS
_CRPC_BNSS = {
    "125": ["144"],        # Maintenance of wives, children and parents
    "144": ["163"],        # Power to issue order in urgent cases
    "154": ["173"],        # FIR - Information in cognizable cases
    "155": ["174"],        # Information as to non-cognizable cases
    "156": ["175"],        # Police officer power to investigate cognizable case
    "161": ["180"],        # Examination of witnesses by police
    "164": ["183"],        # Recording of confessions and statements
    "167": ["187"],        # Procedure when investigation cannot be completed in 24 hours
    "173": ["193"],        # Chargesheet - Report of police officer
    "190": ["210"],        # Cognizance of offences by Magistrate
    "197": ["218"],        # Prosecution of judges and public servants
    "200": ["223"],        # Examination of complainant
    "227": ["250"],        # Discharge
    "228": ["251"],        # Framing of charge
    "235": ["258"],        # Judgment of acquittal or conviction
    "300": ["337"],        # Person once convicted not to be tried again
    "357": ["396"],        # Order to pay compensation
    "378": ["419"],        # Appeal in case of acquittal
    "436": ["480"],        # Bail - in what cases bail to be taken
    "437": ["481"],        # When bail may be taken in non-bailable offence
    "438": ["482"],        # Anticipatory bail
    "439": ["483"],        # Special powers regarding bail
    "41": ["35"],          # Arrest without warrant
    "46": ["38"],          # How arrest is made
    "57": ["49"],          # Person arrested not detained more than 24 hours
}
# Evidence Act -> BSA
_EA_BSA = {
    "3": ["2"],            # Definitions
    "24": ["22"],          # Confession caused by inducement
    "25": ["23"],          # Confession to police officer not to be proved
    "26": ["24"],          # Confession by accused while in custody
    "27": ["25"],          # How much info from accused may be proved
    "32": ["26"],          # Dying declaration
    "45": ["39"],          # Opinion of experts
    "65b": ["63"],         # Admissibility of electronic records
    "113a": ["118"],       # Presumption as to abetment of suicide by married woman
    "113b": ["119"],       # Presumption as to dowry death
    "114": ["120"],        # Court may presume existence of certain facts
}


def _build_concordance():
    """Build (canonical_law_name, old_section) -> [(canonical_law_name, new_section)] mapping."""
    concordance = {}
    bns_canonical = LAW_ALIASES.get("ipc") or LAW_ALIASES.get("bns") or "the bharatiya nyaya sanhita"
    bnss_canonical = LAW_ALIASES.get("crpc") or LAW_ALIASES.get("bnss") or "the bharatiya nagarik suraksha sanhita"
    bsa_canonical = LAW_ALIASES.get("evidence act") or LAW_ALIASES.get("bsa") or "the bharatiya sakshya adhiniyam"
    for old_sec, new_secs in _IPC_BNS.items():
        concordance[(bns_canonical, old_sec.casefold())] = [(bns_canonical, s.casefold()) for s in new_secs]
    for old_sec, new_secs in _CRPC_BNSS.items():
        concordance[(bnss_canonical, old_sec.casefold())] = [(bnss_canonical, s.casefold()) for s in new_secs]
    for old_sec, new_secs in _EA_BSA.items():
        concordance[(bsa_canonical, old_sec.casefold())] = [(bsa_canonical, s.casefold()) for s in new_secs]
    return concordance


SECTION_CONCORDANCE = _build_concordance()


# Aliases / pattern that signals the user is citing OLD law numbering (IPC/CrPC/Evidence Act)
_OLD_LAW_PATTERN = re.compile(
    r"\b(?:ipc|indian\s+penal\s+code|penal\s+code|crpc|code\s+of\s+criminal\s+procedure|criminal\s+procedure\s+code|indian\s+evidence\s+act|evidence\s+act)\b",
    re.IGNORECASE,
)


def _query_uses_old_law(query: str) -> bool:
    """Return True when the query explicitly references a pre-2023 law alias."""
    return bool(_OLD_LAW_PATTERN.search(query or ""))


def _explicit_section_record_ids(query: str) -> list[str]:
    section_numbers = [value.casefold() for value in EXPLICIT_SECTION_PATTERN.findall(query or "")]
    law_names = _law_names_in_query(query or "")
    uses_old_law = _query_uses_old_law(query)
    record_ids = []
    for law_name in law_names:
        for section_number in section_numbers:
            if uses_old_law:
                # When user cites old law (IPC/CrPC/Evidence Act), prefer concordance mapping
                mapped_entries = SECTION_CONCORDANCE.get((law_name, section_number), [])
                if mapped_entries:
                    for mapped_law, mapped_section in mapped_entries:
                        record_ids.extend(SECTION_RECORDS.get((mapped_law, mapped_section), []))
                else:
                    # No concordance entry: fall back to direct lookup
                    record_ids.extend(SECTION_RECORDS.get((law_name, section_number), []))
            else:
                # User cites new law (BNS/BNSS/BSA) directly: use direct lookup first
                direct = SECTION_RECORDS.get((law_name, section_number), [])
                record_ids.extend(direct)
                if not direct:
                    mapped_entries = SECTION_CONCORDANCE.get((law_name, section_number), [])
                    for mapped_law, mapped_section in mapped_entries:
                        record_ids.extend(SECTION_RECORDS.get((mapped_law, mapped_section), []))
    return list(dict.fromkeys(record_ids))


# ==========================================
# LOAD FAISS INDEX & METADATA (OPTIONAL)
# ==========================================

index = None
metadata = []

if FAISS_AVAILABLE and os.path.exists(INDEX_PATH) and os.path.exists(METADATA_PATH):
    try:
        index = faiss.read_index(str(INDEX_PATH))
        with open(METADATA_PATH, "r", encoding="utf-8") as file:
            metadata = json.load(file)
        corpus_ids = list(legal_records)
        index_ids = [item.get("id") for item in metadata]
        if index.ntotal != len(metadata) or index_ids != corpus_ids:
            print(
                "Notice: FAISS index metadata does not match the selected dataset; "
                "semantic retrieval is disabled until the index is rebuilt."
            )
            index = None
            metadata = []
        else:
            print(f"FAISS index loaded: {index.ntotal} vectors.")
    except Exception as e:
        print(f"Notice: FAISS index load skipped ({e}). Semantic retrieval is unavailable until the index is repaired.")
else:
    print("Notice: FAISS index not present. Semantic retrieval is unavailable until the index is built.")

# ==========================================
# LOAD TRI-STREAM PARTITION INDEXES (ACTS, RULES, REGULATIONS)
# ==========================================

acts_index = None
acts_metadata = []
rules_index = None
rules_metadata = []
regulations_index = None
regulations_metadata = []

if FAISS_AVAILABLE:
    for _cat in ("acts", "rules", "regulations"):
        _p_idx_path = INDEX_DIR / f"{_cat}_faiss.index"
        _p_meta_path = INDEX_DIR / f"{_cat}_metadata.json"
        if _p_idx_path.exists() and _p_meta_path.exists():
            try:
                _loaded_idx = faiss.read_index(str(_p_idx_path))
                with open(_p_meta_path, "r", encoding="utf-8") as _mf:
                    _loaded_meta = json.load(_mf)
                if _cat == "acts":
                    acts_index, acts_metadata = _loaded_idx, _loaded_meta
                elif _cat == "rules":
                    rules_index, rules_metadata = _loaded_idx, _loaded_meta
                elif _cat == "regulations":
                    regulations_index, regulations_metadata = _loaded_idx, _loaded_meta
            except Exception as _e:
                print(f"Notice: Could not load {_cat} index ({_e})")
    print(f"Tri-stream indexes loaded: Acts ({acts_index.ntotal if acts_index else 0}), Rules ({rules_index.ntotal if rules_index else 0}), Regulations ({regulations_index.ntotal if regulations_index else 0})")


def get_retrieval_status() -> dict:
    """Return non-sensitive diagnostics for the prepared legal corpus and indexes."""
    index_vectors = int(index.ntotal) if index is not None else 0
    semantic_ready = bool(
        DATASET_PATH is not None
        and legal_records
        and index is not None
        and metadata
        and EMBEDDING_AVAILABLE
    )
    lexical_records = 0
    lexical_schema_valid = False
    if LEXICAL_INDEX_PATH.is_file():
        connection = None
        try:
            # Read only: a missing or damaged index must not be silently created
            # by a health check.
            index_uri = f"{LEXICAL_INDEX_PATH.resolve().as_uri()}?mode=ro"
            connection = sqlite3.connect(index_uri, uri=True, timeout=1.0)
            columns = {
                row[1]
                for row in connection.execute("PRAGMA table_info(legal_chunks)")
            }
            lexical_schema_valid = {"id", "search_text"}.issubset(columns)
            if lexical_schema_valid:
                lexical_records = int(
                    connection.execute("SELECT COUNT(*) FROM legal_chunks").fetchone()[0]
                )
        except sqlite3.Error:
            lexical_schema_valid = False
            lexical_records = 0
        finally:
            if connection is not None:
                connection.close()

    lexical_ready = bool(
        lexical_schema_valid
        and lexical_records == len(legal_records)
        and lexical_records > 0
    )
    pdf_source_records = sum(PDF_SOURCE_INTEGRITY_COUNTS.values())
    source_checksums_verified = bool(pdf_source_records) and (
        PDF_SOURCE_INTEGRITY_COUNTS.get("checksum_matches_catalogue", 0) == pdf_source_records
    )
    return {
        "ready": semantic_ready and lexical_ready,
        "semantic_ready": semantic_ready,
        "lexical_ready": lexical_ready,
        "dataset_available": DATASET_PATH is not None and DATASET_PATH.exists(),
        "dataset_records": len(legal_records),
        "corpus_counts": {
            "acts": len(STRUCTURED_ACT_CODES),
            "data_chunks": len(legal_records),
            "rules": _count_pdf_documents(RULES_PDF_DIR),
            "regulations": _count_pdf_documents(REGULATIONS_PDF_DIR),
        },
        "dataset_file": str(DATASET_PATH.relative_to(PROJECT_ROOT)) if DATASET_PATH else None,
        "faiss_available": FAISS_AVAILABLE,
        "index_loaded": index is not None,
        "index_vectors": index_vectors,
        "embedding_package_available": EMBEDDING_AVAILABLE,
        "lexical_index_available": LEXICAL_INDEX_PATH.is_file(),
        "lexical_schema_valid": lexical_schema_valid,
        "lexical_records": lexical_records,
        "official_pdf_chunks_included": DATASET_PATH == COMBINED_DATASET_PATH,
        "pdf_source_integrity": {
            "all_local_copies_match_catalogue_checksum": source_checksums_verified,
            "pdf_chunk_records_by_integrity_status": dict(PDF_SOURCE_INTEGRITY_COUNTS),
        },
        "hybrid_retrieval": semantic_ready and lexical_ready,
    }


# ==========================================
# HYBRID SEMANTIC + LEXICAL SEARCH
# ==========================================

STOP_WORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "can", "could", "should", "would", "do", "does", "did", "what", "when",
    "where", "who", "why", "how", "i", "me", "my", "we", "you", "your",
    "they", "them", "he", "she", "it", "this", "that", "and", "or", "but",
    "if", "then", "of", "to", "in", "on", "for", "with", "at", "by",
    "from", "about", "as", "please", "help", "has", "have", "had", "not",
    "two", "three", "month", "months", "year", "years", "step", "steps",
    "take", "took", "after", "before", "issue", "problem", "facing",
    "section", "sections", "sec", "secs", "article", "articles", "act", "acts",
    "code", "codes", "law", "laws", "under", "clause", "clauses", "provisions", "provision"
}
RRF_CONSTANT = 60
RRF_SCALE = 30.5


def _query_terms(query: str) -> list[str]:
    terms = re.findall(r"[^\W_]+", (query or "").casefold(), flags=re.UNICODE)
    return list(dict.fromkeys(term for term in terms if len(term) >= 2 and term not in STOP_WORDS))


def _search_lexical(query: str, limit: int) -> list[tuple[str, float]]:
    if not LEXICAL_INDEX_PATH.exists():
        return []
    terms = _query_terms(query)
    if not terms:
        return []
    term_expressions = []
    for term in terms:
        if len(term) >= 4 and not term.isdigit():
            term_expressions.append(f'"{term}"*')
        else:
            term_expressions.append(f'"{term}"')
    match_expression = " OR ".join(term_expressions)
    connection = None
    try:
        connection = sqlite3.connect(str(LEXICAL_INDEX_PATH), timeout=10.0)
        rows = connection.execute(
            "SELECT id, bm25(legal_chunks) AS lexical_rank "
            "FROM legal_chunks WHERE legal_chunks MATCH ? "
            "ORDER BY lexical_rank ASC LIMIT ?",
            (match_expression, max(1, limit)),
        ).fetchall()
        return [(record_id, max(0.0, -float(rank))) for record_id, rank in rows]
    except sqlite3.Error as exc:
        print(f"Lexical legal search failed: {exc}")
        return []
    finally:
        if connection is not None:
            connection.close()


def search_legal_provisions(
    query: str,
    top_k: int = 5,
    coverage_query: str | None = None,
    exact_reference_query: str | None = None,
) -> list[dict]:
    """Retrieve legal chunks using reciprocal-rank fusion over FAISS and FTS5."""
    if not query or not query.strip():
        return []

    exact_record_ids = _explicit_section_record_ids(
        exact_reference_query if exact_reference_query is not None else query
    )
    if exact_record_ids:
        exact_results = []
        for record_id in exact_record_ids[:max(1, top_k)]:
            record = legal_records[record_id]
            exact_results.append({
                "score": 1.0,
                "semantic_score": 0.0,
                "lexical_score": 0.0,
                "lexical_coverage": 0.0,
                "exact_provision_match": True,
                "id": record_id,
                "text": record.get("text", ""),
                "metadata": record.get("metadata", {}),
            })
        return exact_results

    limit = min(max(1, top_k * 3), 50)
    semantic_results = []
    if index is not None and metadata and EMBEDDING_AVAILABLE:
        try:
            query_embedding = np.asarray([generate_embedding(query.strip())], dtype="float32")
            scores, indices = index.search(query_embedding, min(limit, index.ntotal))
            for score, idx in zip(scores[0], indices[0]):
                if idx < 0 or idx >= len(metadata):
                    continue
                record_id = metadata[idx].get("id")
                if record_id in legal_records:
                    semantic_results.append((record_id, float(score)))
        except Exception as exc:
            print(f"FAISS search failed: {exc}")

    lexical_results = _search_lexical(query, limit)
    semantic_rank = {record_id: rank for rank, (record_id, _) in enumerate(semantic_results, 1)}
    semantic_score = {record_id: score for record_id, score in semantic_results}
    lexical_rank = {record_id: rank for rank, (record_id, _) in enumerate(lexical_results, 1)}
    lexical_raw = {record_id: score for record_id, score in lexical_results}
    max_lexical = max(lexical_raw.values(), default=0.0)
    # Score overlap against the user's wording, not optional query expansions.
    terms = _query_terms(coverage_query if coverage_query is not None else query)
    candidates = set(semantic_rank) | set(lexical_rank)
    results = []

    for record_id in candidates:
        record = legal_records.get(record_id)
        if not record:
            continue
        meta = record.get("metadata", {})
        document_text = (record.get("search_text") or record.get("text", "")).casefold()
        document_terms = set(re.findall(r"[^\W_]+", document_text, flags=re.UNICODE))
        lexical_coverage = (
            sum(term in document_terms for term in terms) / len(terms)
            if terms else 0.0
        )
        fused_score = 0.0
        if record_id in semantic_rank:
            fused_score += 1.0 / (RRF_CONSTANT + semantic_rank[record_id])
        if record_id in lexical_rank:
            fused_score += 1.0 / (RRF_CONSTANT + lexical_rank[record_id])
        results.append({
            "score": fused_score * RRF_SCALE,
            "semantic_score": semantic_score.get(record_id, 0.0),
            "lexical_score": lexical_raw.get(record_id, 0.0) / max_lexical if max_lexical else 0.0,
            "lexical_coverage": lexical_coverage,
            "id": record_id,
            "text": record.get("text", ""),
            "metadata": meta,
        })

    results.sort(key=lambda result: result["score"], reverse=True)
    deduped = []
    seen_provisions = set()
    for res in results:
        meta = res.get("metadata", {})
        law = str(meta.get("law_name") or "").casefold()
        prov_num = str(meta.get("provision_number") or "").casefold()
        prov_type = str(meta.get("provision_type") or "").casefold()
        prov_key = (law, prov_num) if (law and prov_num) else (res["id"],)
        # Avoid duplicate fragmented pdf chunks of the same provision
        if prov_key in seen_provisions and prov_type == "pdf_chunk":
            continue
        seen_provisions.add(prov_key)
        deduped.append(res)
        if len(deduped) >= max(1, top_k):
            break
    return deduped if deduped else results[:max(1, top_k)]


# ==========================================
# TEST SEARCH
# ==========================================

if __name__ == "__main__":
    print("=" * 60)
    print("LEGAL AID PROVIDER - FAISS SEARCH TEST")
    print("=" * 60)

    test_queries = [
        "What agreements are contracts under Section 10 Indian Contract Act?",
        "What is the punishment for theft under BNS Section 303?",
        "Protection of life and personal liberty Article 21",
        "Dishonour of cheque for insufficiency of funds Section 138"
    ]

    for q in test_queries:
        print(f"\nQUERY: {q}")
        res = search_legal_provisions(q, top_k=2)
        print(f"Results found: {len(res)}")
        for idx, r in enumerate(res, 1):
            m = r["metadata"]
            print(f" [{idx}] {m.get('law_name')} | {m.get('provision_type')} {m.get('provision_number')}: {m.get('provision_title')} (Score: {r['score']})")


import concurrent.futures

GENERIC_LEGAL_TERMS = {
    "rule", "rules", "regulation", "regulations", "circular", "circulars",
    "notification", "notifications", "guideline", "guidelines", "order", "orders",
    "procedure", "procedures", "process", "application", "file", "filing",
    "format", "form", "forms", "fee", "fees", "penalty", "punishment",
    "offence", "offences", "right", "rights", "duty", "duties", "power", "powers",
    "authority", "authorities", "government", "central", "state", "india", "indian",
    "amendment", "general", "special", "provision", "provisions", "section", "article",
    "list", "lists", "detail", "details", "case", "cases", "matter", "matters",
}

SUBORDINATE_ALIASES = {
    "rera": ("real estate", "regulation and development"),
    "gst": ("gst", "cgst", "igst", "goods and services tax"),
    "dpdp": ("digital personal data protection", "dpdp"),
    "it": ("information technology",),
    "rti": ("right to information",),
    "posh": ("sexual harassment",),
    "pwdva": ("domestic violence",),
    "dir": ("domestic violence",),
    "mv": ("motor vehicles",),
    "cmvr": ("central motor vehicles",),
    "cpa": ("consumer protection",),
    "bns": ("bharatiya nyaya",),
    "bnss": ("bharatiya nagarik suraksha",),
    "bsa": ("bharatiya sakshya",),
    "crpc": ("criminal procedure", "bharatiya nagarik suraksha"),
    "ipc": ("penal code", "bharatiya nyaya"),
    "rc": ("motor vehicles", "registration"),
    "licence": ("motor vehicles", "driving"),
    "license": ("motor vehicles", "driving"),
}

# Acronyms / words that should only match distinct subject matter (not "consumers" in electricity)
DOMAIN_EXCLUSION_RULES = (
    # If query isn't about electricity/power, never return Electricity Rules for "consumer"
    (("electricity", "power", "discom", "meter", "tariff", "energy"), ("electricity", "energy conservation")),
    # If query isn't about customs/excise/gst/import/export, don't leak tax circulars
    (("customs", "excise", "gst", "cgst", "igst", "import", "imported", "export", "tariff", "duty", "cbic", "cenvat", "clearance", "container", "port", "shipping", "cargo"), ("customs", "-cx", "excise", "gst", "cgst", "igst", "cbec", "cbic")),
)


def _is_excluded_subordinate(query_lower: str, law_name_lower: str) -> bool:
    for query_triggers, doc_markers in DOMAIN_EXCLUSION_RULES:
        if any(marker in law_name_lower for marker in doc_markers):
            if not any(re.search(rf"(?<![a-z0-9]){re.escape(tr)}(?![a-z0-9])", query_lower) for tr in query_triggers):
                return True
    return False


def _subject_terms_for_query(query: str) -> list[str]:
    """Extract subject-specific terms (excluding generic words like 'rules', 'procedure')."""
    base = [t for t in _query_terms(query) if t not in GENERIC_LEGAL_TERMS and len(t) >= 2]
    return list(dict.fromkeys(base))


def _title_match_score(query: str, law_name: str, subject_terms: list[str]) -> tuple[int, float]:
    """Count meaningful subject-term/alias hits inside the document's law_name."""
    q_lower = (query or "").casefold()
    title_lower = (law_name or "").casefold()
    title_tokens = set(re.findall(r"[^\W_]+", title_lower, flags=re.UNICODE))

    matched = 0
    for term in subject_terms:
        if term in title_tokens:
            matched += 1
        elif len(term) >= 4 and any(tok.startswith(term) or term.startswith(tok) for tok in title_tokens if len(tok) >= 4):
            matched += 1
        elif term in SUBORDINATE_ALIASES:
            if any(phrase in title_lower for phrase in SUBORDINATE_ALIASES[term]):
                matched += 1

    # Bonus if any alias phrase triggered by the query appears in the title
    alias_bonus = 0
    for trigger, phrases in SUBORDINATE_ALIASES.items():
        if re.search(rf"(?<![a-z0-9]){re.escape(trigger)}(?![a-z0-9])", q_lower):
            if any(phrase in title_lower for phrase in phrases):
                alias_bonus = max(alias_bonus, 1)

    total_hits = matched + alias_bonus
    ratio = matched / len(subject_terms) if subject_terms else 0.0
    return total_hits, ratio


def search_tri_stream_provisions(
    query: str,
    top_k_acts: int = 3,
    top_k_rules: int = 2,
    top_k_regulations: int = 2,
    coverage_query: str | None = None,
    min_semantic_score: float = 0.52,
    min_lexical_coverage: float = 0.45,
    require_title_match_for_subordinate: bool = True,
) -> dict[str, list[dict]]:
    """Search Acts, Rules, and Regulations with semantic + lexical + title-relevance gating."""
    if not query or not query.strip():
        return {"acts": [], "rules": [], "regulations": []}

    effective_cov_query = coverage_query if coverage_query is not None else query
    query_lower = effective_cov_query.casefold()
    subject_terms = _subject_terms_for_query(effective_cov_query)
    cov_terms = _query_terms(effective_cov_query)

    # 1. Exact provision checks for acts
    exact_record_ids = _explicit_section_record_ids(effective_cov_query)
    exact_act_results = []
    if exact_record_ids:
        for record_id in exact_record_ids[:max(1, top_k_acts)]:
            record = legal_records.get(record_id)
            if record:
                exact_act_results.append({
                    "score": 1.0,
                    "semantic_score": 0.0,
                    "lexical_score": 0.0,
                    "lexical_coverage": 0.0,
                    "exact_provision_match": True,
                    "id": record_id,
                    "text": record.get("text", ""),
                    "metadata": record.get("metadata", {}),
                    "category": "acts",
                })

    # 2. Compute query embedding ONCE
    query_embedding = None
    if EMBEDDING_AVAILABLE:
        try:
            query_embedding = np.asarray([generate_embedding(query.strip())], dtype="float32")
        except Exception as exc:
            print(f"Embedding generation failed: {exc}")

    # Build expanded FTS5 query hints for subordinate rules/regulations
    def _lexical_candidates_for_collection(collection_name: str, max_hits: int = 30) -> list[tuple[str, float]]:
        if not LEXICAL_INDEX_PATH.exists():
            return []
        fts_terms = list(subject_terms)
        for trigger, phrases in SUBORDINATE_ALIASES.items():
            if re.search(rf"(?<![a-z0-9]){re.escape(trigger)}(?![a-z0-9])", query_lower):
                for phrase in phrases:
                    fts_terms.extend(phrase.split())
        fts_terms = list(dict.fromkeys(t for t in fts_terms if len(t) >= 2))
        if not fts_terms:
            return []
        exprs = [f'"{t}"*' if (len(t) >= 4 and not t.isdigit()) else f'"{t}"' for t in fts_terms[:10]]
        match_expr = " OR ".join(exprs)
        conn = None
        try:
            conn = sqlite3.connect(str(LEXICAL_INDEX_PATH), timeout=10.0)
            rows = conn.execute(
                "SELECT id, bm25(legal_chunks) AS lexical_rank "
                "FROM legal_chunks WHERE legal_chunks MATCH ? "
                "ORDER BY lexical_rank ASC LIMIT ?",
                (match_expr, max_hits * 6),
            ).fetchall()
            out = []
            for rec_id, rank in rows:
                rec = legal_records.get(rec_id)
                if not rec:
                    continue
                col = str((rec.get("metadata") or {}).get("source_collection") or "")
                if col == collection_name:
                    out.append((rec_id, max(0.0, -float(rank))))
                    if len(out) >= max_hits:
                        break
            return out
        except sqlite3.Error:
            return []
        finally:
            if conn is not None:
                conn.close()

    def _search_partition(p_index, p_metadata, limit: int, category: str) -> list[dict]:
        if p_index is None or not p_metadata:
            return []
        is_subordinate = category in ("rules", "regulations")
        col_filter = "rule" if category == "rules" else ("regulation" if category == "regulations" else None)
        try:
            semantic_map: dict[str, float] = {}
            semantic_rank: dict[str, int] = {}
            if query_embedding is not None:
                fetch_n = min(max(limit * 20, 60), p_index.ntotal)
                scores, indices = p_index.search(query_embedding, fetch_n)
                rank_num = 1
                for score, idx in zip(scores[0], indices[0]):
                    if idx < 0 or idx >= len(p_metadata):
                        continue
                    rec_id = p_metadata[idx].get("id")
                    if rec_id and rec_id in legal_records:
                        semantic_map[rec_id] = float(score)
                        semantic_rank[rec_id] = rank_num
                        rank_num += 1

            lexical_rank: dict[str, int] = {}
            lexical_raw: dict[str, float] = {}
            if is_subordinate and col_filter:
                lex_rows = _lexical_candidates_for_collection(col_filter, max_hits=max(limit * 10, 25))
                for r_i, (rec_id, raw_s) in enumerate(lex_rows, 1):
                    lexical_rank[rec_id] = r_i
                    lexical_raw[rec_id] = raw_s

            max_lex = max(lexical_raw.values(), default=0.0)
            candidate_ids = set(semantic_map) | set(lexical_rank)

            scored = []
            for rec_id in candidate_ids:
                record = legal_records.get(rec_id)
                if not record:
                    continue
                meta = record.get("metadata", {})
                law_name = str(meta.get("law_name") or "")
                law_lower = law_name.casefold()

                if is_subordinate and _is_excluded_subordinate(query_lower, law_lower):
                    continue

                document_text = (record.get("search_text") or record.get("text", "")).casefold()
                document_tokens = set(re.findall(r"[^\W_]+", document_text, flags=re.UNICODE))
                lexical_coverage = (
                    sum(term in document_tokens for term in cov_terms) / len(cov_terms)
                    if cov_terms else 0.0
                )
                subject_coverage = (
                    sum(term in document_tokens for term in subject_terms) / len(subject_terms)
                    if subject_terms else lexical_coverage
                )
                sem_score = semantic_map.get(rec_id, 0.0)
                lex_norm = lexical_raw.get(rec_id, 0.0) / max_lex if max_lex else 0.0
                title_hits, title_ratio = _title_match_score(effective_cov_query, law_name, subject_terms)

                if is_subordinate:
                    # Require meaningful subject relevance AND avoid unrelated boilerplate PDFs.
                    if require_title_match_for_subordinate and subject_terms:
                        if title_hits == 0:
                            continue
                    strong_sem = sem_score >= min_semantic_score
                    strong_lex = (subject_coverage >= min_lexical_coverage) or (lex_norm >= 0.70 and title_hits >= 1)
                    if not (strong_sem and (strong_lex or title_hits >= 2)):
                        # Allow an exact title-matching rule/regulation found via lexical FTS5
                        # even if the embedding was slightly below threshold.
                        if not (title_hits >= 2 and subject_coverage >= 0.50):
                            continue
                    # Combined ranking: reward title match, hybrid RRF, and dense similarity
                    rrf = (
                        (1.0 / (RRF_CONSTANT + semantic_rank[rec_id]) if rec_id in semantic_rank else 0.0)
                        + (1.0 / (RRF_CONSTANT + lexical_rank[rec_id]) if rec_id in lexical_rank else 0.0)
                    ) * RRF_SCALE
                    combined = rrf + (title_hits * 0.35) + (title_ratio * 0.25) + (sem_score * 0.40) + (subject_coverage * 0.20)
                else:
                    if sem_score < min_semantic_score and subject_coverage < min_lexical_coverage:
                        continue
                    combined = sem_score + (title_hits * 0.15)

                scored.append({
                    "score": float(combined),
                    "semantic_score": sem_score,
                    "lexical_score": lex_norm,
                    "lexical_coverage": lexical_coverage,
                    "subject_coverage": subject_coverage,
                    "title_hits": title_hits,
                    "id": rec_id,
                    "text": record.get("text", ""),
                    "metadata": meta,
                    "category": category,
                })

            scored.sort(key=lambda item: item["score"], reverse=True)
            results = []
            seen = set()
            for item in scored:
                meta = item["metadata"]
                law_key = str(meta.get("law_name") or "").casefold()
                prov_key = (law_key, str(meta.get("provision_number") or "").casefold())
                if prov_key in seen:
                    continue
                seen.add(prov_key)
                results.append(item)
                if len(results) >= limit:
                    break
            return results
        except Exception as e:
            print(f"Error searching {category}: {e}")
            return []

    # 3. Run parallel searches across the 3 streams
    results = {"acts": [], "rules": [], "regulations": []}
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
        future_acts = executor.submit(_search_partition, acts_index, acts_metadata, top_k_acts, "acts")
        future_rules = executor.submit(_search_partition, rules_index, rules_metadata, top_k_rules, "rules")
        future_regs = executor.submit(_search_partition, regulations_index, regulations_metadata, top_k_regulations, "regulations")

        results["acts"] = exact_act_results if exact_act_results else future_acts.result()
        results["rules"] = future_rules.result()
        results["regulations"] = future_regs.result()

    return results
