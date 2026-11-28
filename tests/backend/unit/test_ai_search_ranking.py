"""WBS-8.2 ranking: shortlist, parallel LLM batches, answer validation, fallbacks and cache.

The decisions D-8.2-03, 04, 05, 09 and 13 are in the decision log of issue #51.
"""

import json

import pytest
from conftest import (
    SUMMARY,
    ScoringLLM,
    ScriptedEmbedder,
    descending,
    numbered_pool,
    ranking_answer,
)
from pydantic import ValidationError

from app.ai.embeddings import QUERY_PREFIX
from app.ai.errors import AIProviderError
from app.ai.testing import FakeLLM
from app.ai_search.ranking import Mode, batch_schema
from app.eligibility.models import Opportunity


def ids(ranking) -> list[str]:
    return [item.opportunity.id for item in ranking.items]


# --- Shortlist and batches (FR-38, D-8.2-04) -------------------------------------------------


async def test_the_shortlist_has_the_20_most_similar_opportunities(make_ranker):
    pool = numbered_pool(25)
    parts = make_ranker(similarity=descending(pool))
    ranking = await parts.ranker.rank(SUMMARY, list(reversed(pool)))
    sent = sorted(i for batch in parts.llm.batches for i in batch)
    assert sent == [o.id for o in pool[:20]]
    assert ranking.mode is Mode.LLM and len(ranking.items) == 20


@pytest.mark.parametrize(
    ("pool_size", "batch_sizes"), [(1, [1]), (5, [5]), (7, [3, 4]), (20, [5, 5, 5, 5])]
)
async def test_one_llm_call_for_each_batch_of_5(make_ranker, pool_size, batch_sizes):
    pool = numbered_pool(pool_size)
    parts = make_ranker(similarity=descending(pool))
    ranking = await parts.ranker.rank(SUMMARY, pool)
    assert sorted(len(b) for b in parts.llm.batches) == batch_sizes
    assert sorted(i for b in parts.llm.batches for i in b) == [o.id for o in pool]
    assert sorted(ids(ranking)) == [o.id for o in pool]


async def test_batches_are_striped_over_the_similarity_order(make_ranker):
    """Each call gets a similar mix of strong and weak candidates."""
    pool = numbered_pool(7)
    parts = make_ranker(similarity=descending(pool))
    await parts.ranker.rank(SUMMARY, pool)
    assert {frozenset(b) for b in parts.llm.batches} == {
        frozenset({"o00", "o02", "o04", "o06"}),
        frozenset({"o01", "o03", "o05"}),
    }


async def test_the_batches_run_in_parallel(make_ranker):
    pool = numbered_pool(20)
    parts = make_ranker(similarity=descending(pool), llm=ScoringLLM(delay_s=0.05))
    await parts.ranker.rank(SUMMARY, pool)
    assert parts.llm.max_in_flight == 4


async def test_scores_of_separate_batches_are_merged_by_score(make_ranker):
    pool = numbered_pool(2)
    parts = make_ranker(similarity=descending(pool), scores={"o00": 30, "o01": 95}, batch_size=1)
    ranking = await parts.ranker.rank(SUMMARY, pool)
    assert len(parts.llm.batches) == 2
    assert ids(ranking) == ["o01", "o00"]


async def test_equal_scores_keep_the_similarity_order(make_ranker):
    pool = numbered_pool(7)
    parts = make_ranker(similarity=descending(pool))  # every score is 50
    ranking = await parts.ranker.rank(SUMMARY, list(reversed(pool)))
    assert ids(ranking) == [o.id for o in pool]


async def test_each_result_has_the_reason_of_the_llm(make_ranker):
    pool = numbered_pool(7)
    parts = make_ranker(similarity=descending(pool))
    ranking = await parts.ranker.rank(SUMMARY, pool)
    assert all(item.reason == f"Fits {item.opportunity.id}." for item in ranking.items)


async def test_an_empty_pool_needs_no_ai_call(make_ranker):
    parts = make_ranker()
    ranking = await parts.ranker.rank(SUMMARY, [])
    assert ranking.items == [] and parts.llm.calls == [] and parts.embedder.calls == []


# --- Answer validation (NFR-22, D-8.2-03) ----------------------------------------------------


def answer(*rows: tuple[str, int, str]) -> str:
    return json.dumps(
        {"rankings": [{"opportunity_id": i, "score": s, "reason": r} for i, s, r in rows]}
    )


INVALID_ANSWERS = {
    "not-json": "not json",
    "unknown-id": answer(("a", 50, "x"), ("invented", 50, "x")),
    "missing-id": answer(("a", 50, "x")),
    "duplicate-id": answer(("a", 50, "x"), ("a", 60, "x"), ("b", 50, "x")),
    "score-too-high": answer(("a", 101, "x"), ("b", 50, "x")),
    "score-too-low": answer(("a", -1, "x"), ("b", 50, "x")),
    "empty-reason": answer(("a", 50, ""), ("b", 50, "x")),
    "long-reason": answer(("a", 50, "x" * 401), ("b", 50, "x")),
    "no-rankings": json.dumps({"rankings": []}),
}


def test_the_batch_schema_accepts_each_id_exactly_once():
    schema = batch_schema(["a", "b"])
    schema.model_validate_json(answer(("b", 0, "x"), ("a", 100, "x" * 400)))


@pytest.mark.parametrize("invalid", INVALID_ANSWERS.values(), ids=INVALID_ANSWERS.keys())
def test_the_batch_schema_rejects_an_invalid_answer(invalid):
    with pytest.raises(ValidationError):
        batch_schema(["a", "b"]).model_validate_json(invalid)


def test_the_json_schema_lists_the_ids_of_the_batch():
    """The provider gets the ids as an enumeration, so it cannot invent an id."""
    text = json.dumps(batch_schema(["a", "b"]).model_json_schema())
    assert '"a"' in text and '"b"' in text
    assert '"a"' in json.dumps(batch_schema(["a"]).model_json_schema())


@pytest.mark.parametrize("invalid", INVALID_ANSWERS.values(), ids=INVALID_ANSWERS.keys())
async def test_an_invalid_answer_gives_the_similarity_order(make_ranker, invalid):
    pool = [
        Opportunity(id="b", title="Second", description="x"),
        Opportunity(id="a", title="First", description="x"),
    ]
    parts = make_ranker(similarity={"First": 0.9, "Second": 0.5}, llm=FakeLLM([invalid]))
    ranking = await parts.ranker.rank(SUMMARY, pool)
    assert ranking.mode is Mode.SIMILARITY
    assert ids(ranking) == ["a", "b"]
    assert [item.reason for item in ranking.items] == [None, None]


async def test_the_gateway_retries_an_answer_with_a_wrong_id_set(make_ranker):
    """The id rule is in the schema, so the retry of the LLM gateway covers it."""
    pool = numbered_pool(2)
    llm = FakeLLM([ranking_answer(["o00"]), ranking_answer(["o00", "o01"], {"o01": 80})])
    parts = make_ranker(similarity=descending(pool), llm=llm, max_retries=1)
    ranking = await parts.ranker.rank(SUMMARY, pool)
    assert ranking.mode is Mode.LLM and len(llm.calls) == 2
    assert ids(ranking) == ["o01", "o00"]


# --- LLM failure: similarity order (FR-39, NFR-17, US-37) ------------------------------------


@pytest.mark.parametrize(
    "failure",
    ["not json", AIProviderError("bad request", retryable=False)],
    ids=["invalid-answer", "provider-error"],
)
async def test_one_failed_batch_gives_the_similarity_order_for_all(make_ranker, failure):
    pool = numbered_pool(7)
    llm = ScoringLLM({"o06": 99}, fail_ids={"o01"}, failure=failure)
    parts = make_ranker(similarity=descending(pool), llm=llm)
    ranking = await parts.ranker.rank(SUMMARY, list(reversed(pool)))
    assert ranking.mode is Mode.SIMILARITY
    assert ids(ranking) == [o.id for o in pool]
    assert all(item.reason is None for item in ranking.items)


async def test_an_llm_timeout_gives_the_similarity_order(make_ranker):
    pool = numbered_pool(7)
    parts = make_ranker(similarity=descending(pool), llm=ScoringLLM(delay_s=1), llm_timeout_s=0.05)
    ranking = await parts.ranker.rank(SUMMARY, list(reversed(pool)))
    assert ranking.mode is Mode.SIMILARITY
    assert ids(ranking) == [o.id for o in pool]


async def test_the_similarity_order_has_at_most_20_results(make_ranker):
    pool = numbered_pool(25)
    parts = make_ranker(similarity=descending(pool), llm=ScoringLLM(fail_ids={"o00"}))
    ranking = await parts.ranker.rank(SUMMARY, pool)
    assert ranking.mode is Mode.SIMILARITY
    assert ids(ranking) == [o.id for o in pool[:20]]


# --- Embedding failure: full-text order (FR-39, NFR-17, D-8.2-09) ----------------------------


def text_pool() -> list[Opportunity]:
    """Pool order: none, one, none2, two. The names give the number of shared terms."""
    return [
        Opportunity(id="none", title="Marine biology field work", description="Sea turtles."),
        Opportunity(id="one", title="Web developer", description="Python and Django."),
        Opportunity(id="none2", title="Chemistry assistant", description="Polymer analysis."),
        Opportunity(id="two", title="Vision intern", description="PyTorch and Python models."),
    ]


@pytest.mark.parametrize(
    "embedder",
    [
        ScriptedEmbedder(delay_s=1),
        ScriptedEmbedder(error=AIProviderError("server error", retryable=True)),
    ],
    ids=["timeout", "provider-error"],
)
async def test_an_embedding_failure_gives_the_full_text_order(make_ranker, embedder):
    parts = make_ranker(embedder=embedder, embedding_timeout_s=0.05)
    ranking = await parts.ranker.rank("Skills: Python, PyTorch.", text_pool())
    assert ranking.mode is Mode.FULL_TEXT
    # Opportunities with no shared term stay in the list, at the end, in pool order.
    assert ids(ranking) == ["two", "one", "none", "none2"]
    assert all(item.reason is None for item in ranking.items)
    assert parts.llm.calls == []


async def test_the_full_text_order_has_at_most_20_results(make_ranker):
    embedder = ScriptedEmbedder(error=AIProviderError("server error", retryable=True))
    parts = make_ranker(embedder=embedder)
    ranking = await parts.ranker.rank(SUMMARY, numbered_pool(25))
    assert ranking.mode is Mode.FULL_TEXT and len(ranking.items) == 20


# --- Vector cache (D-8.2-05, condition C3) ---------------------------------------------------


async def test_the_summary_is_a_query_and_the_opportunities_are_documents(make_ranker):
    pool = numbered_pool(3)
    parts = make_ranker(similarity=descending(pool))
    await parts.ranker.rank(SUMMARY, pool)
    assert parts.embedder.query_texts == [QUERY_PREFIX + SUMMARY]
    assert len(parts.embedder.document_texts) == 3
    assert all(any(o.title in t for t in parts.embedder.document_texts) for o in pool)


async def test_a_second_search_embeds_no_opportunity_again(make_ranker):
    pool = numbered_pool(7)
    parts = make_ranker(similarity=descending(pool))
    await parts.ranker.rank(SUMMARY, pool)
    await parts.ranker.rank(SUMMARY, pool)
    assert len(parts.embedder.document_texts) == 7


async def test_the_cv_summary_vector_is_never_cached(make_ranker):
    """NFR-06: only opportunity texts stay in the cache; the query is embedded each time."""
    pool = numbered_pool(3)
    parts = make_ranker(similarity=descending(pool))
    await parts.ranker.rank(SUMMARY, pool)
    await parts.ranker.rank(SUMMARY, pool)
    assert parts.embedder.query_texts == [QUERY_PREFIX + SUMMARY] * 2


async def test_a_changed_opportunity_text_is_embedded_again(make_ranker):
    pool = numbered_pool(7)
    parts = make_ranker(similarity=descending(pool))
    await parts.ranker.rank(SUMMARY, pool)
    pool[3] = pool[3].model_copy(update={"description": "A new description."})
    await parts.ranker.rank(SUMMARY, pool)
    new_texts = parts.embedder.document_texts[7:]
    assert len(new_texts) == 1 and "A new description." in new_texts[0]


async def test_opportunities_are_embedded_in_chunks_of_16(make_ranker):
    pool = numbered_pool(20)
    parts = make_ranker(similarity=descending(pool))
    await parts.ranker.rank(SUMMARY, pool)
    assert sorted(len(c) for c in parts.embedder.document_calls) == [4, 16]


async def test_a_failed_chunk_is_the_only_one_embedded_in_the_next_search(make_ranker):
    pool = numbered_pool(20)
    embedder = ScriptedEmbedder(descending(pool), fail_on="Position 00")
    parts = make_ranker(embedder=embedder)

    first = await parts.ranker.rank(SUMMARY, pool)
    assert first.mode is Mode.FULL_TEXT and parts.llm.calls == []
    [failed] = embedder.failed_calls

    embedder.fail_on = None
    calls_before = len(embedder.calls)
    second = await parts.ranker.rank(SUMMARY, pool)
    assert second.mode is Mode.LLM
    new_texts = [t for call in embedder.calls[calls_before:] for t in call]
    assert sorted(t for t in new_texts if not t.startswith(QUERY_PREFIX)) == sorted(failed)


# --- Personal data and usage (NFR-07, D-8.2-13) ----------------------------------------------


async def test_the_prompt_has_the_summary_and_the_opportunity_fields(make_ranker):
    pool = [
        Opportunity(
            id="lab-7",
            title="Robotics intern",
            description="d" * 1000 + "TAIL-OF-THE-DESCRIPTION",
            institution="ITU Robotics Lab",
        )
    ]
    parts = make_ranker(similarity={"Robotics": 0.9})
    await parts.ranker.rank(SUMMARY, pool)
    sent = parts.llm.text
    for part in (SUMMARY, "lab-7", "Robotics intern", "ITU Robotics Lab", "d" * 1000):
        assert part in sent
    assert "TAIL-OF-THE-DESCRIPTION" not in sent  # first 1,000 characters only


async def test_every_ai_call_reports_the_feature_ai_search(make_ranker):
    pool = numbered_pool(7)
    parts = make_ranker(similarity=descending(pool))
    await parts.ranker.rank(SUMMARY, pool)
    assert {u.kind for u in parts.usage} == {"llm", "embedding"}
    assert {u.feature for u in parts.usage} == {"ai_search"}
