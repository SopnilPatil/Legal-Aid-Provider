"""Run the project's versioned retrieval smoke dataset (no LLM or DB writes)."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import time

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent
DEFAULT_DATASET = Path(__file__).resolve().parent / "evaluations" / "retrieval_smoke_v0_2.json"
DEFAULT_OUTPUT = Path(__file__).resolve().parent / "evaluations" / "results" / "retrieval_smoke_v0_2.json"

# Evaluation uses the already-cached embedding model and never needs to contact
# a model registry or any hosted generation service.
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from rag.rag_service import retrieve_and_build_context  # noqa: E402
from rag.query_context import build_retrieval_query  # noqa: E402
from rag.search import legal_records  # noqa: E402


def score_case(case: dict, k: int) -> dict:
    effective_query = build_retrieval_query(
        case["query"], case.get("prior_user_messages", [])
    )
    started = time.perf_counter()
    retrieval = retrieve_and_build_context(
        effective_query,
        top_k=k,
        topic=case.get("topic"),
    )
    elapsed_ms = round((time.perf_counter() - started) * 1000)
    returned_ids = [item["id"] for item in retrieval["results"][:k]]
    expected_ids = set(case["expected_evidence_ids"])

    if case["answerable"]:
        relevant_ranks = [rank for rank, record_id in enumerate(returned_ids, 1) if record_id in expected_ids]
        hit = bool(relevant_ranks)
        recall = len(set(returned_ids) & expected_ids) / len(expected_ids) if expected_ids else 0.0
        reciprocal_rank = 1.0 / relevant_ranks[0] if relevant_ranks else 0.0
        correct_abstention = None
    else:
        hit = None
        recall = None
        reciprocal_rank = None
        correct_abstention = not returned_ids

    return {
        "query_id": case["query_id"],
        "language": case["language"],
        "category": case["category"],
        "answerable": case["answerable"],
        "expected_evidence_ids": sorted(expected_ids),
        "returned_ids_at_k": returned_ids,
        "hit_at_k": hit,
        "recall_at_k": recall,
        "reciprocal_rank_at_k": reciprocal_rank,
        "correct_abstention": correct_abstention,
        "latency_ms": elapsed_ms,
    }


def mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 4) if values else None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--k", type=int, default=5)
    args = parser.parse_args()
    if args.k < 1:
        parser.error("--k must be at least 1")

    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    cases = dataset["queries"]
    missing_labels = sorted({
        record_id
        for case in cases
        for record_id in case["expected_evidence_ids"]
        if record_id not in legal_records
    })
    if missing_labels:
        raise SystemExit("Expected evidence IDs are absent from the active corpus: " + ", ".join(missing_labels))

    results = [score_case(case, args.k) for case in cases]
    answerable_results = [result for result in results if result["answerable"]]
    no_answer_results = [result for result in results if not result["answerable"]]
    categories = sorted({result["category"] for result in results})
    category_metrics = {}
    for category in categories:
        rows = [result for result in results if result["category"] == category]
        positive_rows = [result for result in rows if result["answerable"]]
        negative_rows = [result for result in rows if not result["answerable"]]
        category_metrics[category] = {
            "queries": len(rows),
            "hit_rate_at_k": mean([float(row["hit_at_k"]) for row in positive_rows]),
            "mean_recall_at_k": mean([row["recall_at_k"] for row in positive_rows]),
            "mrr_at_k": mean([row["reciprocal_rank_at_k"] for row in positive_rows]),
            "no_answer_accuracy": mean([float(row["correct_abstention"]) for row in negative_rows]),
        }

    output = {
        "run_at": datetime.now(timezone.utc).isoformat(),
        "dataset_version": dataset["dataset_version"],
        "dataset_purpose": dataset["purpose"],
        "k": args.k,
        "corpus_records": len(legal_records),
        "query_count": len(results),
        "answerable_query_count": len(answerable_results),
        "no_answer_query_count": len(no_answer_results),
        "metrics": {
            "hit_rate_at_k": mean([float(row["hit_at_k"]) for row in answerable_results]),
            "mean_recall_at_k": mean([row["recall_at_k"] for row in answerable_results]),
            "mrr_at_k": mean([row["reciprocal_rank_at_k"] for row in answerable_results]),
            "no_answer_accuracy": mean([float(row["correct_abstention"]) for row in no_answer_results]),
        },
        "by_category": category_metrics,
        "results": results,
        "limitations": [
            "All questions are synthetic and hand-authored; this smoke set is not representative or practitioner-reviewed.",
            "Retrieval metrics do not assess answer grounding, claim-level citation support, legal correctness, or source freshness.",
            "The dataset is development-only; do not use it as a held-out model selection or launch gate.",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.output), "metrics": output["metrics"], "by_category": category_metrics}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
