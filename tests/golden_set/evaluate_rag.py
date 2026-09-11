"""Offline retrieval evaluation over the real controlled-corpus index."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, Field

from tests.golden_set.schema import RagGoldenSet
from tools.corpus_retrieval import CorpusIndex, CorpusQuery


class RagRetrievalRun(BaseModel):
    """One paraphrase run with its expected-source rank and gap decision."""

    case_id: str
    question: str
    expected_no_answer: bool
    actual_no_answer: bool
    expected_rank: int | None = None
    hit_locations: list[str] = Field(default_factory=list)


class RagRetrievalEvaluation(BaseModel):
    """Metrics kept separate so high citation quality cannot hide weak recall."""

    retrieval_profile: str = "baseline"
    total_questions: int
    answerable_questions: int
    recall_at_5: float
    mrr: float
    citation_locator_rate: float
    no_answer_accuracy: float
    paraphrase_consistency: float
    runs: list[RagRetrievalRun] = Field(default_factory=list)


def _expected_rank(case, hits) -> int | None:
    matched_ranks = []
    matched_expected = set()
    for rank, hit in enumerate(hits, start=1):
        for expected_index, expected in enumerate(case.expected_sources):
            if hit.source_path != expected.file:
                continue
            if expected.page is None or hit.page == expected.page:
                if expected.sheet is not None and hit.sheet != expected.sheet:
                    continue
                if expected.cell_range is not None and hit.cell_range != expected.cell_range:
                    continue
                if expected.modality is not None and hit.modality != expected.modality:
                    continue
                matched_ranks.append(rank)
                matched_expected.add(expected_index)
    if case.require_all_sources:
        return max(matched_ranks) if len(matched_expected) == len(case.expected_sources) else None
    return min(matched_ranks) if matched_ranks else None


def run_rag_evaluation(
    golden_set: RagGoldenSet,
    index: CorpusIndex,
    *,
    retrieval_profile: str = "baseline",
) -> RagRetrievalEvaluation:
    """Run every question variant through the same public search seam as the agent."""

    runs = []
    answerable = 0
    recalled = 0
    reciprocal_rank = 0.0
    citation_count = 0
    located_citations = 0
    no_answer_checks = []
    case_consistency = []
    for case in golden_set.cases:
        case_outcomes = []
        for question in case.question_variants:
            response = index.search(
                CorpusQuery(
                    query=question,
                    top_k=5,
                    retrieval_profile=retrieval_profile,
                )
            )
            rank = _expected_rank(case, response.hits)
            if case.expected_no_answer:
                no_answer_checks.append(response.no_answer)
                case_outcomes.append(response.no_answer)
            else:
                answerable += 1
                recalled += rank is not None
                reciprocal_rank += 1 / rank if rank is not None else 0.0
                case_outcomes.append(rank is not None)
            citation_count += len(response.hits)
            located_citations += sum(bool(hit.locator) for hit in response.hits)
            runs.append(
                RagRetrievalRun(
                    case_id=case.id,
                    question=question,
                    expected_no_answer=case.expected_no_answer,
                    actual_no_answer=response.no_answer,
                    expected_rank=rank,
                    hit_locations=[f"{hit.source_path}:{hit.locator}" for hit in response.hits],
                )
            )
        case_consistency.append(len(set(case_outcomes)) == 1)
    return RagRetrievalEvaluation(
        retrieval_profile=retrieval_profile,
        total_questions=len(runs),
        answerable_questions=answerable,
        recall_at_5=recalled / answerable if answerable else 0.0,
        mrr=reciprocal_rank / answerable if answerable else 0.0,
        citation_locator_rate=(located_citations / citation_count if citation_count else 1.0),
        no_answer_accuracy=(
            sum(no_answer_checks) / len(no_answer_checks) if no_answer_checks else 1.0
        ),
        paraphrase_consistency=(
            sum(case_consistency) / len(case_consistency) if case_consistency else 0.0
        ),
        runs=runs,
    )


def decide_profile_promotion(
    baseline: RagRetrievalEvaluation,
    candidate: RagRetrievalEvaluation,
) -> dict:
    """Return an auditable promotion decision without changing runtime defaults."""

    checks = {
        "same_question_count": candidate.total_questions == baseline.total_questions,
        "recall_not_lower": candidate.recall_at_5 >= baseline.recall_at_5,
        "mrr_improved": candidate.mrr > baseline.mrr,
        "citation_not_lower": (candidate.citation_locator_rate >= baseline.citation_locator_rate),
        "no_answer_not_lower": candidate.no_answer_accuracy >= baseline.no_answer_accuracy,
    }
    allowed = all(checks.values())
    return {
        "allowed": allowed,
        "recommended_profile": (
            candidate.retrieval_profile if allowed else baseline.retrieval_profile
        ),
        "checks": checks,
        "delta": {
            "recall_at_5": candidate.recall_at_5 - baseline.recall_at_5,
            "mrr": candidate.mrr - baseline.mrr,
            "paraphrase_consistency": (
                candidate.paraphrase_consistency - baseline.paraphrase_consistency
            ),
        },
    }


def main() -> int:
    """Persist and print the real index's retrieval metrics for CI and demos."""

    root = Path(__file__).resolve().parents[2]
    golden = RagGoldenSet.load(Path(__file__).with_name("rag_retrieval.v2.json"))
    index = CorpusIndex.load(root / "data" / "corpus_index.v2.json", root / "data")
    baseline = run_rag_evaluation(golden, index, retrieval_profile="baseline")
    candidate = run_rag_evaluation(
        golden,
        index,
        retrieval_profile="local_semantic_candidate",
    )
    result = {
        "schema_version": 1,
        "dataset_id": golden.dataset_id,
        "baseline": baseline.model_dump(mode="json"),
        "candidate": candidate.model_dump(mode="json"),
        "promotion": decide_profile_promotion(baseline, candidate),
    }
    serialized = json.dumps(result, ensure_ascii=False, indent=2)
    output_path = root / "logs" / "output" / "rag_retrieval_profile_comparison.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(serialized, encoding="utf-8")
    print(serialized)
    print(f"[产物] {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
