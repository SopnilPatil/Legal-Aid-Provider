import re

from rag.search import (
    _is_excluded_subordinate,
    has_unavailable_explicit_section_reference,
    search_legal_provisions,
)
from rag.reranker import rerank_results


# ============================================================
# RETRIEVAL SETTINGS
# ============================================================

MIN_SIMILARITY_SCORE = 0.50
MIN_SCORE_GAP = 0.015

TOPIC_SOURCE_TERMS = {
    "consumer": ("consumer protection", "sale of goods", "legal metrology", "food safety", "consumer", "defective", "unfair trade", "e-commerce"),
    "contract": ("indian contract act", "contract", "specific relief act", "limitation act", "code of civil procedure", "negotiable instruments", "promissory note", "sale of goods"),
    "property": ("real estate (regulation and development)", "transfer of property", "registration act", "easements act", "specific relief act", "land acquisition"),
    "employment": ("wages", "industrial relations", "industrial disputes", "payment of gratuity", "provident funds", "state insurance", "maternity benefit", "factories act", "apprentices act", "payment of bonus", "social security code", "occupational safety", "workmen's compensation", "code on wages"),
    "family": ("marriage", "domestic violence", "guardians and wards", "adoption", "maintenance", "hindu succession", "family courts", "child marriage", "dowry prohibition", "muslim women", "bharatiya nagarik suraksha", "criminal procedure", "bnss", "crpc", "senior citizens"),
    "criminal": ("bharatiya nyaya", "bharatiya nagarik suraksha", "criminal procedure", "indian penal code", "negotiable instruments act", "prevention of corruption", "evidence act", "pocso", "narcotic drugs", "information technology act", "theft", "cheating", "fraud", "bns", "bnss"),
    "rti": ("right to information",),
}

TOPIC_QUERY_HINTS = {
    "consumer": "Consumer Protection Act consumer dispute District Commission complaint defective goods defect refund replacement repair removal of defects Section 35 manner in which complaint shall be made Section 39 findings and relief product liability seller warranty",
    "contract": "Indian Contract Act loan debt borrower lender borrowed money repayment promise obligation of parties to contracts refusal to perform promise breach of contract compensation recovery of money limitation civil procedure",
    "property": "property tenancy landlord tenant rent lease security deposit possession Transfer of Property Act state rent law",
    "employment": "employment wages salary remuneration unpaid wages payment of wages arrears employer worker Code on Wages",
    "family": "family personal law marriage divorce maintenance custody guardians domestic violence",
    "criminal": "criminal offence Bharatiya Nyaya Sanhita penal code cheating fraud theft criminal procedure arrest bail evidence punishment",
    "rti": "Right to Information Act public information request public authority appeal",
}

TOPIC_TRIGGERS = {
    "consumer": ("consumer", "refund", "seller", "defective", "defect", "warranty", "product", "goods", "replacement"),
    "contract": ("personal loan", "loan", "borrowed", "borrower", "lender", "debt", "repay", "repayment", "money owed", "lent money", "friend borrowed"),
    "property": ("landlord", "tenant", "rental", "rent", "lease", "property", "evict", "eviction", "security deposit"),
    "employment": ("salary", "wage", "wages", "employer", "employee", "employment", "unpaid", "termination", "fired", "dismissed"),
    "family": ("divorce", "marriage", "custody", "maintenance", "domestic violence", "spouse", "husband", "wife"),
    "criminal": ("police", "fir", "arrest", "bail", "theft", "bribe", "bribery", "corruption", "assault", "cheque"),
    "rti": ("rti", "right to information", "public information"),
}

ISSUE_HINTS = {
    "consumer": ("refund", "seller", "defective", "defect", "warranty", "product", "goods", "replacement", "consumer"),
    "contract": ("loan", "borrowed", "borrower", "lender", "debt", "repay", "repayment", "owed", "lend", "money"),
    "property": ("landlord", "tenant", "rental", "rent", "lease", "deposit", "evict", "possession"),
    "employment": ("salary", "wage", "wages", "paid", "payment", "remuneration", "arrears", "employer", "worker", "termination", "dismissed"),
    "family": ("divorce", "marriage", "custody", "maintenance", "violence", "spouse", "husband", "wife", "guardian"),
    "criminal": ("police", "fir", "arrest", "bail", "theft", "bribe", "bribery", "corruption", "assault", "cheque", "fraud"),
    "rti": ("information", "request", "public authority", "appeal", "disclosure"),
}

# Queries in these areas commonly need Indian legal sources even when the
# user does not use formal legal terminology.
LEGAL_INTENT_TERMS = (
    "law", "legal", "illegal", "act", "section", "article", "court", "judge",
    "lawyer", "advocate", "police", "fir", "arrest", "bail", "rights", "right",
    "complaint", "notice", "contract", "agreement", "fraud", "scam", "cheated",
    "refund", "consumer", "landlord", "tenant", "rent", "evict", "eviction",
    "property", "employer", "employee", "boss", "salary", "wages", "fired",
    "termination", "divorce", "custody", "maintenance", "inheritance", "domestic violence",
    "rti", "constitution", "bns", "bnss", "ipc", "crpc", "tax", "fine", "punishment",
    "bought", "buy", "purchase", "product", "goods", "defective", "defect", "broken",
    "warranty", "seller", "shop", "consumer", "my rights", "can i sue", "is it legal",
    "what can i do if", "dispute", "deposit", "advance", "owed", "owe", "debt",
    "not paying", "unpaid", "not delivered", "not refunded", "refused", "repair",
    "replacement", "neighbor", "neighbour", "noise", "damage", "borrowed", "small claim",
    "acts", "laws", "sections", "statutes", "provisions", "bribe", "bribery", "bribing",
    "corruption", "corrupt", "kickback", "public servant", "public official",
    "government official", "prevention of corruption act", "pc act", "pca"
)


def is_legal_query(query: str, topic: str | None = None) -> bool:
    """Detect explicit legal wording; retrieval can also infer intent from evidence."""
    if topic:
        return True
    normalized = " ".join((query or "").lower().split())
    return infer_topic(normalized) is not None or any(
        re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", normalized)
        for term in LEGAL_INTENT_TERMS
    )


def infer_topic(query: str) -> str | None:
    """Infer a narrow dispute area from explicit everyday-language cues."""
    normalized = " ".join((query or "").casefold().split())
    # Commercial/customs/tax queries mentioning "goods" are not consumer-protection disputes.
    is_customs_or_trade = any(
        _contains_phrase(normalized, term)
        for term in ("customs", "import", "imported", "export", "tariff", "excise", "gst", "clearance")
    )
    order = ("rti", "consumer", "contract", "employment", "property", "family", "criminal")
    for topic in order:
        if topic == "consumer" and is_customs_or_trade:
            continue
        if any(_contains_phrase(normalized, term) for term in TOPIC_TRIGGERS[topic]):
            return topic
    return None


def _contains_phrase(text: str, phrase: str) -> bool:
    return bool(re.search(r"(?<![\w])" + re.escape(phrase) + r"(?![\w])", text, flags=re.UNICODE))


def _source_matches_topic(result: dict, topic: str) -> bool:
    metadata = result.get("metadata", {})
    law_name = str(metadata.get("law_name", "")).casefold()
    title = str(metadata.get("provision_title", "")).casefold()
    return any(term in law_name or term in title for term in TOPIC_SOURCE_TERMS[topic])


def _source_matches_issue(result: dict, query: str, topic: str) -> bool:
    normalized_query = " ".join((query or "").casefold().split())
    issue_terms = [term for term in ISSUE_HINTS[topic] if _contains_phrase(normalized_query, term)]
    if not issue_terms:
        return True
    metadata = result.get("metadata", {})
    evidence = " ".join(
        str(value or "")
        for value in (
            result.get("text", ""),
            metadata.get("law_name", ""),
            metadata.get("provision_title", ""),
        )
    ).casefold()
    matched_terms = sum(_contains_phrase(evidence, term) for term in issue_terms)
    # Property deposit/rent questions need two independent anchors because the
    # corpus also contains unrelated financial "deposit" and "rent" wording.
    minimum = 2 if topic == 'property' and len(issue_terms) > 1 and not any(term in normalized_query for term in ('delhi', 'punjab', 'central provinces', 'transfer of property')) else 1
    return matched_terms >= min(minimum, len(issue_terms))


TOPIC_TITLE_HINTS = {
    "consumer": ("findings of district commission", "manner in which complaint shall be made", "procedure on admission of complaint", "product liability", "liability of product seller", "defect", "deficiency", "refund", "unfair trade practice"),
    "contract": ("what agreements are contracts", "obligation of parties to contracts", "effect of refusal of party to perform promise wholly", "compensation for loss or damage caused by breach of contract", "compensation for breach of contract"),
    "property": ("lease", "rent", "tenant", "transfer of property", "possession"),
    "employment": ("payment of wages", "time limit for payment of wages", "wages", "remuneration", "recovery of dues", "compensation"),
    "family": ("marriage", "divorce", "maintenance", "custody", "domestic violence"),
    "criminal": ("arrest", "bail", "theft", "corruption", "cheque", "offence"),
    "rti": ("right to information", "information request", "appeal"),
}


def _topic_issue_supported(result: dict, query: str, topic: str) -> bool:
    if not _source_matches_topic(result, topic):
        return False
    return _source_matches_issue(result, query, topic)


def _topic_title_supported(result: dict, query: str, topic: str) -> bool:
    """Allow provisions whose headings identify a remedy/process for the issue."""
    normalized_query = " ".join((query or "").casefold().split())
    title = str(result.get("metadata", {}).get("provision_title", "")).casefold()
    if topic == "contract":
        if not any(_contains_phrase(normalized_query, cue) for cue in ISSUE_HINTS[topic]):
            return False
        return any(term in title for term in TOPIC_TITLE_HINTS[topic])
    if topic != "consumer":
        return False
    if "findings of district commission" in title:
        return any(
            _contains_phrase(normalized_query, cue)
            for cue in ("refund", "replacement", "repair", "defect", "defective", "product", "goods")
        )
    if "procedure on admission of complaint" in title:
        return _contains_phrase(normalized_query, "complaint")
    if "manner in which complaint shall be made" in title:
        return _contains_phrase(normalized_query, "complaint")
    return False


def _topic_title_boost(result: dict, query: str, topic: str) -> float:
    """Prefer headings that name the queried remedy or issue, not broad Act hits."""
    normalized_query = " ".join((query or "").casefold().split())
    if not any(_contains_phrase(normalized_query, cue) for cue in ISSUE_HINTS[topic]):
        return 0.0
    title = str(result.get("metadata", {}).get("provision_title", "")).casefold()
    if topic == "consumer":
        if "findings of district commission" in title and any(
            term in normalized_query for term in ("refund", "replacement", "repair", "defect", "defective", "product")
        ):
            return 1.0
        if any(term in title for term in ("manner in which complaint shall be made", "procedure on admission of complaint")):
            return 0.55
        return 0.35 if any(term in title for term in TOPIC_TITLE_HINTS[topic]) else 0.0
    if topic == "contract":
        if "obligation of parties to contracts" in title:
            return 0.85
        if "effect of refusal of party to perform promise wholly" in title:
            return 0.7
        if "compensation for loss or damage caused by breach" in title:
            return 0.65
        if "what agreements are contracts" in title:
            return 0.55
        return 0.0
    if topic == "employment":
        boost = 0.0
        if any(term in title for term in ("time limit for payment of wages", "recovery of wages", "claim for wages")):
            boost += 0.8
        elif any(term in title for term in ("payment of wages", "wages", "remuneration")):
            boost += 0.5
        if "pending proceedings" in title and not any(
            term in normalized_query for term in ("court", "case", "proceeding", "appeal")
        ):
            boost -= 0.6
        return boost
    return 0.35 if any(term in title for term in TOPIC_TITLE_HINTS[topic]) else 0.0


GREETINGS_PATTERN = re.compile(
    r"^(?:"
    r"h+i+|h+e+y+|h+e+l+o+|h+o+l+a+|n+a+m+a+s+t+e+|n+a+m+a+s+k+a+r+|v+a+n+a+k+a+m+|"
    r"good\s+(?:morning|afternoon|evening|night|day)|"
    r"how\s+(?:are\s+you|r\s+u|do\s+you\s+do|is\s+it\s+going)|"
    r"what(?:'s|\s+is)\s+up|sup|yo|"
    r"thanks?|thank\s+you|thx|tq|"
    r"ok(?:ay)?|k|cool|great|nice|fine|alright|sure|"
    r"bye|goodbye|see\s+you|cya|"
    r"who\s+are\s+you|what\s+can\s+you\s+do|what\s+is\s+your\s+name|help(?:\s+me)?|"
    r"test(?:ing)?"
    r")[!.,?\s]*$",
    re.IGNORECASE,
)

SMALL_TALK_WORDS = {
    "hi", "hello", "hey", "hola", "namaste", "namaskar", "vanakkam", "pranam",
    "good morning", "good afternoon", "good evening", "good night", "good day",
    "how are you", "how r u", "how do you do", "whats up", "what s up", "sup",
    "thanks", "thank you", "thx", "tq", "welcome", "you are welcome",
    "ok", "okay", "k", "cool", "great", "nice", "fine", "alright", "sure",
    "bye", "goodbye", "see you", "cya",
    "who are you", "what can you do", "what is your name", "help", "help me",
    "clear chat", "test", "testing",
}


def is_small_talk(query: str) -> bool:
    """Skip statute retrieval for greetings, pleasantries, and general non-legal chit-chat."""
    if not query:
        return True
    q = query.strip().lower()
    if GREETINGS_PATTERN.match(q):
        return True

    normalized = re.sub(r"[^a-z0-9\s]", " ", q)
    normalized = " ".join(normalized.split()).strip()
    collapsed = re.sub(r"([a-z])\1+", r"\1", normalized)

    return normalized in SMALL_TALK_WORDS or collapsed in SMALL_TALK_WORDS


# ============================================================
# RETRIEVE LEGAL CONTEXT
# ============================================================

def retrieve_legal_context(
    query: str,
    top_k: int = 5,
    coverage_query: str | None = None,
    topic: str | None = None,
):
    """
    Retrieve relevant legal provisions for a user query.

    Args:
        query: User's legal question.
        top_k: Number of provisions to retrieve.

    Returns:
        List of retrieved legal provisions.
    """

    if not query or not query.strip():
        return []

    original_query = coverage_query or query.strip()
    retrieval_query = query.strip()
    inferred_topic = topic if topic in TOPIC_SOURCE_TERMS else infer_topic(original_query)
    if inferred_topic:
        retrieval_query += "\nRelated legal concepts: " + TOPIC_QUERY_HINTS[inferred_topic]
    results = search_legal_provisions(
        query=retrieval_query,
        top_k=top_k,
        coverage_query=original_query,
        exact_reference_query=original_query,
    )
    reranked = rerank_results(original_query, results)
    # A learned reranker may reorder context, but must not bury an explicitly
    # requested Act and section below unrelated passages.
    return sorted(reranked, key=lambda result: bool(result.get("exact_provision_match")), reverse=True)


# ============================================================
# CHECK RETRIEVAL RELEVANCE
# ============================================================

def has_retrieval_support(result: dict) -> bool:
    """Require a strong semantic match or meaningful lexical query coverage."""
    return (
        result.get("exact_provision_match", False)
        or result.get("semantic_score", 0.0) >= MIN_SIMILARITY_SCORE
        or result.get("lexical_coverage", 0.0) >= 0.45
    )


def check_retrieval_relevance(results: list):
    """Check whether semantic or lexical evidence supports the leading result."""
    return any(has_retrieval_support(result) for result in results)


def select_relevant_sources(
    results: list,
    query: str,
    limit: int = 5,
    topic: str | None = None,
) -> list:
    """Drop unsupported hits while retaining evidence from relevant documents."""
    topic = topic if topic in TOPIC_SOURCE_TERMS else infer_topic(query)
    query_lower = (query or "").casefold()
    qualified = []
    for result in results:
        meta_row = result.get("metadata") or {}
        if str(meta_row.get("source_collection") or "").casefold() in ("rule", "regulation"):
            if _is_excluded_subordinate(query_lower, str(meta_row.get("law_name") or "").casefold()):
                continue
        topic_supported = bool(
            topic and (
                _topic_issue_supported(result, query, topic)
                or _topic_title_supported(result, query, topic)
            )
        )
        if topic and not _source_matches_topic(result, topic) and not result.get("exact_provision_match"):
            continue
        if topic and not _source_matches_issue(result, query, topic) and not _topic_title_supported(result, query, topic) and not result.get("exact_provision_match"):
            continue
        if not has_retrieval_support(result) and not topic_supported:
            continue
        # If query has no explicit legal intent and no legal topic, do not accept bare vector similarity
        if not topic and not is_legal_query(query):
            if not result.get("exact_provision_match") and result.get("lexical_coverage", 0.0) < 0.45:
                continue
        qualified.append(result)

    if not qualified:
        return []

    if topic:
        qualified.sort(
            key=lambda result: result.get("score", 0.0) + _topic_title_boost(result, query, topic),
            reverse=True,
        )

    deduped = []
    seen = set()
    for res in qualified:
        meta = res.get("metadata", {})
        law = str(meta.get("law_name") or "").casefold()
        prov_num = str(meta.get("provision_number") or "").casefold()
        prov_type = str(meta.get("provision_type") or "").casefold()
        key = (law, prov_num) if (law and prov_num) else (res.get("id"),)
        if key in seen and prov_type == "pdf_chunk":
            continue
        seen.add(key)
        deduped.append(res)
        if len(deduped) >= max(1, limit):
            break

    return deduped if deduped else qualified[:max(1, limit)]


# ============================================================
# BUILD LEGAL CONTEXT
# ============================================================

def build_legal_context(results: list):
    """
    Convert retrieved legal provisions into a context
    that can later be provided to the LLM.
    """

    if not results:
        return "No relevant legal provisions were found."

    context_parts = []

    for i, result in enumerate(results, start=1):

        metadata = result.get("metadata", {})

        law_name = metadata.get("law_name", "Unknown law")
        provision_type = metadata.get("provision_type", "")
        provision_number = metadata.get("provision_number", "")
        provision_title = metadata.get("provision_title", "")
        source_collection = str(metadata.get("source_collection") or "").casefold()
        category = str(result.get("category") or "").casefold()
        if source_collection == "rule" or category == "rules":
            stream_label = "RULE"
        elif source_collection == "regulation" or category == "regulations":
            stream_label = "REGULATION"
        else:
            stream_label = "ACT / STATUTE"

        legal_text = (result.get("text", "") or "").strip()
        if len(legal_text) > 1200:
            legal_text = legal_text[:1200] + "... [truncated]"

        source = f"[{stream_label}] {law_name}"

        if provision_type and provision_number:
            source += f" — {provision_type.title()} {provision_number}"

        if provision_title:
            source += f" — {provision_title}"

        context_parts.append(
            f"""
LEGAL SOURCE {i}
Source: {source}
Similarity Score: {result.get("score", 0):.4f}

Legal Text:
{legal_text}
""".strip()
        )

    return "\n\n".join(context_parts)


# ============================================================
# COMPLETE RAG RETRIEVAL
# ============================================================

def retrieve_and_build_context(query: str, top_k: int = 5, topic: str | None = None):
    """Retrieve sources for dispute descriptions, then infer legal intent from evidence."""
    explicit_legal_intent = is_legal_query(query, topic)
    normalized_query = " ".join((query or "").casefold().split())
    effective_topic = topic if topic in TOPIC_SOURCE_TERMS else infer_topic(query)

    if any(term in normalized_query for term in ("fictional", "fictitious", "made-up", "made up")):
        return {
            "query": query,
            "results": [],
            "context": "The user describes a fictional legal instrument. Do not treat it as real law or infer a similar statute.",
            "relevant": False,
            "legal_intent": True,
        }

    if has_unavailable_explicit_section_reference(query):
        return {
            "query": query,
            "results": [],
            "context": (
                "The query names an Act or code that is not present in the available corpus. "
                "Do not substitute a similarly worded law or cite unrelated provisions."
            ),
            "relevant": False,
            "legal_intent": True,
        }

    if is_small_talk(query) and not topic:
        return {
            "query": query,
            "results": [],
            "context": "This is a general, non-legal question. Do not cite or infer legal provisions.",
            "relevant": False,
            "legal_intent": False,
        }

    # Always try retrieval for substantive questions. Many people describe what
    # happened in everyday language without saying "law", "act", or "section".
    # Retrieve broadly with the cheap dense+lexical RRF stage. An optional local
    # cross-encoder can then rerank this shortlist before evidence is selected.
    retrieved = retrieve_legal_context(
        query=query,
        top_k=top_k * 6,
        coverage_query=query,
        topic=effective_topic,
    )
    results = select_relevant_sources(retrieved, query, limit=top_k, topic=effective_topic)

    if results:
        # Enrich with parallel tri-stream Rules and Regulations only when genuinely relevant.
        asks_for_subordinate = any(
            _contains_phrase(normalized_query, term)
            for term in ("rule", "rules", "regulation", "regulations", "circular", "notification")
        )
        all_exact_act = all(r.get("exact_provision_match") for r in results)
        if not (all_exact_act and not asks_for_subordinate):
            try:
                from rag.search import search_tri_stream_provisions
                tri_res = search_tri_stream_provisions(
                    query.strip(),
                    top_k_acts=2,
                    top_k_rules=2,
                    top_k_regulations=2,
                    coverage_query=query,
                    min_semantic_score=0.52,
                    min_lexical_coverage=0.45,
                    require_title_match_for_subordinate=True,
                )
                existing_ids = {r["id"] for r in results}
                for stream_key in ("rules", "regulations"):
                    for r in tri_res.get(stream_key, []):
                        if r["id"] in existing_ids:
                            continue
                        if _is_excluded_subordinate(normalized_query, str((r.get("metadata") or {}).get("law_name") or "").casefold()):
                            continue
                        results.append(r)
                        existing_ids.add(r["id"])
            except Exception:
                pass

        return {
            "query": query,
            "results": results,
            "context": build_legal_context(results),
            "relevant": True,
            "legal_intent": True,
        }

    if explicit_legal_intent:
        return {
            "query": query,
            "results": [],
            "context": (
                "The available legal sources do not provide enough clearly relevant "
                "information to identify a specific provision. Do not cite unrelated Acts."
            ),
            "relevant": False,
            "legal_intent": True,
        }

    return {
        "query": query,
        "results": [],
        "context": "This is a general question or no sufficiently relevant legal source was found. Do not cite unrelated provisions.",
        "relevant": False,
        "legal_intent": False,
    }


# ============================================================
# DIRECT RAG TEST
# ============================================================

if __name__ == "__main__":

    print("=" * 60)
    print("LEGAL AID PROVIDER - RAG SERVICE TEST")
    print("=" * 60)

    query = input("\nEnter your legal question: ").strip()

    if not query:
        print("\nNo question entered.")
        exit()

    rag_result = retrieve_and_build_context(
        query=query,
        top_k=5
    )

    print("\n" + "=" * 60)
    print("RETRIEVED LEGAL CONTEXT")
    print("=" * 60)

    print(rag_result["context"])

    print("\n" + "=" * 60)
    print("RELEVANCE STATUS")
    print("=" * 60)

    print("Relevant:", rag_result["relevant"])

    print("\n" + "=" * 60)
    print("RAG RETRIEVAL COMPLETED")
    print("=" * 60)
