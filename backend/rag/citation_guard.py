"""Small deterministic checks for text presented as a quotation."""

import re


def quoted_text_is_supported(answer: str, sources: list[dict]) -> bool:
    """Require substantial double-quoted passages (4+ words) to appear in retrieved source text."""
    quoted_spans = []
    for pattern in (r'"([^"]+)"', r"“([^”]+)”"):
        quoted_spans.extend(re.findall(pattern, answer or ""))
    # Filter to substantial quotes (at least 4 words and >= 20 characters).
    # Short words/phrases in quotes (e.g. "consumer", "defective goods", "as is")
    # are everyday conversational terminology and should not cause validation failure.
    substantial_quotes = [
        q for q in quoted_spans
        if len(q.strip().split()) >= 4 and len(q.strip()) >= 20
    ]
    if not substantial_quotes:
        return True

    def normalize(value: str) -> str:
        return " ".join((value or "").casefold().split())

    evidence = normalize(" ".join(str(source.get("text") or "") for source in sources))
    return all(normalize(quote) in evidence for quote in substantial_quotes)
