"""Small, deterministic context policy shared by chat and retrieval evaluation."""

import re
from typing import Any


EXPLICIT_PROVISION_PATTERN = re.compile(
    r"\b(?:articles?|arts?\.?|sections?|secs?\.?|clauses?|schedules?|parts?|chapters?|acts?|codes?|adhiniyam|sanhita|constitution)\b",
    re.IGNORECASE,
)
FOLLOW_UP_PATTERN = re.compile(
    r"\b(?:that|this|it|those|these|same|above|mentioned)\b|"
    r"\b(?:what should i do next|what can i do next|how do i proceed|after sending|after that|based on that|given that)\b|"
    r"^\s*(?:and\b|also\b|what about\b|how about\b|what if\b|in that case\b|then\b)",
    re.IGNORECASE,
)
USER_FACT_PATTERN = re.compile(
    r"^\s*(?:i live in|i am in|i am from|my state is|it happened|this happened|"
    r"i bought|i signed|i paid|i received|the incident happened|the date was)\b",
    re.IGNORECASE,
)


def extract_latest_user_turn(messages: list[Any]) -> tuple[str | None, list[str], list[dict[str, str]]]:
    """Return the latest user question, earlier user context, and history through that turn."""
    latest_index = next(
        (
            index
            for index in range(len(messages) - 1, -1, -1)
            if (messages[index].get("role") if isinstance(messages[index], dict) else messages[index].role) == "user"
        ),
        None,
    )
    if latest_index is None:
        return None, [], []

    current = messages[latest_index]
    current_content = current.get("content") if isinstance(current, dict) else current.content
    prior_user_messages = []
    for message in messages[:latest_index]:
        role = message.get("role") if isinstance(message, dict) else message.role
        if role == "user":
            prior_user_messages.append(message.get("content") if isinstance(message, dict) else message.content)

    conversation = [
        {
            "role": message.get("role") if isinstance(message, dict) else message.role,
            "content": message.get("content") if isinstance(message, dict) else message.content,
        }
        for message in messages[:latest_index + 1][-20:]
    ]
    return current_content, prior_user_messages[-3:], conversation


def build_retrieval_query(current_question: str, prior_user_messages: list[str]) -> str:
    """Carry earlier facts into clear follow-ups, but isolate new legal citations."""
    if not prior_user_messages or EXPLICIT_PROVISION_PATTERN.search(current_question):
        return current_question
    if FOLLOW_UP_PATTERN.search(current_question) or USER_FACT_PATTERN.search(current_question):
        return "\n".join([*prior_user_messages, current_question])
    return current_question
