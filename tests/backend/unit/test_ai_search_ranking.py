"""WBS-8.2 ranking: shortlist, parallel LLM batches, answer validation, fallbacks and cache.

The decisions D-8.2-03, 04, 05, 09 and 13 are in the decision log of issue #51.
"""

import json
import re

import pytest
from ai_search_fakes import (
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
from app.ai_search.prompts import PERSON_RULE
from app.ai_search.ranking import Mode, batch_schema
from app.eligibility.models import Opportunity


def ids(ranking) -> list[str]:
    return [item.opportunity.id for item in ranking.items]


# --- Shortlist and batches (FR-38, D-8.2-04) -------------------------------------------------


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

    # Equal scores keep the similarity order.
    pool = numbered_pool(7)
    parts = make_ranker(similarity=descending(pool))  # every score is 50
    ranking = await parts.ranker.rank(SUMMARY, list(reversed(pool)))
    assert ids(ranking) == [o.id for o in pool]


# --- Answer validation (NFR-22, D-8.2-03) ----------------------------------------------------


def answer(*rows: tuple[str, int, str]) -> str:
    return json.dumps(
        {"rankings": [{"opportunity_id": i, "score": s, "fit": r, "gap": ""} for i, s, r in rows]}
    )


INVALID_ANSWERS = {
    "not-json": "not json",
    "unknown-id": answer(("a", 50, "x"), ("invented", 50, "x")),
    "missing-id": answer(("a", 50, "x")),
    "duplicate-id": answer(("a", 50, "x"), ("a", 60, "x"), ("b", 50, "x")),
    "score-too-high": answer(("a", 101, "x"), ("b", 50, "x")),
    "score-too-low": answer(("a", -1, "x"), ("b", 50, "x")),
    "empty-fit": answer(("a", 50, ""), ("b", 50, "x")),
    "long-fit": answer(("a", 50, "x" * 401), ("b", 50, "x")),
    "no-rankings": json.dumps({"rankings": []}),
}


@pytest.mark.parametrize("invalid", INVALID_ANSWERS.values(), ids=INVALID_ANSWERS.keys())
def test_the_batch_schema_rejects_an_invalid_answer(invalid):
    with pytest.raises(ValidationError):
        batch_schema(["a", "b"]).model_validate_json(invalid)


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


# --- Vector cache (D-8.2-05, condition C3) ---------------------------------------------------


async def test_the_cv_summary_vector_is_never_cached(make_ranker):
    """NFR-06: only opportunity texts stay in the cache; the query is embedded each time."""
    pool = numbered_pool(3)
    parts = make_ranker(similarity=descending(pool))
    await parts.ranker.rank(SUMMARY, pool)
    await parts.ranker.rank(SUMMARY, pool)
    assert parts.embedder.query_texts == [QUERY_PREFIX + SUMMARY] * 2


async def test_a_request_keeps_its_vectors_when_the_cache_drops_one_of_them(make_ranker):
    """A full cache drops its oldest vector for a new one. The dropped one can be a vector
    that the same request needs: the request must still rank, not fail."""
    pool = numbered_pool(3)
    # The LLM fails, so the result is the similarity order: it shows that each vector is right.
    parts = make_ranker(
        similarity=descending(pool), llm=ScoringLLM(fail_ids={"o00", "o02"}), cache_size=2
    )
    await parts.ranker.rank(SUMMARY, pool[:2])  # the cache has o00 and o01
    await parts.ranker.rank(SUMMARY, pool[2:])  # o02 comes in, o00 goes
    calls_before = len(parts.embedder.calls)

    ranking = await parts.ranker.rank(SUMMARY, pool[:2])  # o00 comes in again, o01 goes

    assert ranking.mode is Mode.SIMILARITY and ids(ranking) == ["o00", "o01"]
    # Only the missing text was embedded: the vector of o01 was read before it left.
    documents = [t for call in parts.embedder.calls[calls_before:] for t in call]
    assert [t for t in documents if not t.startswith(QUERY_PREFIX)] == [pool[0].search_text()]
    assert len(parts.ranker._cache) == 2


async def test_a_pool_with_more_texts_than_the_cache_is_ranked(make_ranker):
    pool = numbered_pool(5)
    parts = make_ranker(similarity=descending(pool), llm=ScoringLLM(fail_ids={"o00"}), cache_size=2)
    ranking = await parts.ranker.rank(SUMMARY, pool)
    assert ranking.mode is Mode.SIMILARITY
    assert ids(ranking) == ["o00", "o01", "o02", "o03", "o04"]
    assert len(parts.ranker._cache) == 2  # the limit of the cache holds


# --- Personal data and usage (NFR-07, D-8.2-13) ----------------------------------------------


# --- Personal data (NFR-07, D-8.2-13) ------------------------------------------------------------


async def test_the_prompt_has_the_summary_and_the_opportunity_fields(make_ranker):
    """Contact data in a free text goes neither to the LLM nor to the embedding provider.

    The CV summary and the opportunity texts are free texts, so they can have an e-mail
    address or a phone number in them. The data here is synthetic.
    """
    contacts = (
        "ayse.yilmaz@mail.example",
        "+90 212 555 01 01",
        "0532 555 01 02",
        "lab@mail.example",
    )
    summary = f"{SUMMARY} Contact: {contacts[0]}, {contacts[1]}."
    pool = [
        Opportunity(
            id="lab-7",
            title=f"Robotics intern ({contacts[2]})",
            description=f"Write to {contacts[3]}. " + "d" * 1000 + "TAIL-OF-THE-DESCRIPTION",
            institution="ITU Robotics Lab",
        )
    ]
    parts = make_ranker(similarity={"Robotics": 0.9})
    ranking = await parts.ranker.rank(summary, pool)
    sent = parts.llm.text
    for part in (SUMMARY, "lab-7", "Robotics intern", "ITU Robotics Lab", "d" * 900):
        assert part in sent
    assert "TAIL-OF-THE-DESCRIPTION" not in sent  # first 1,000 characters only

    embedded = [text for call in parts.embedder.calls for text in call]
    assert len(embedded) == 2  # the CV summary and the opportunity text
    for text in (sent, *embedded):
        assert "Robotics" in text or SUMMARY in text
        for contact in contacts:
            assert contact not in text
    # The student still gets the record as the owner wrote it.
    assert ranking.mode == Mode.LLM and ranking.items[0].opportunity == pool[0]


# --- A reason speaks about the CV summary, never about the CV (FR-38) -------------------------


async def system_text(make_ranker, language: str) -> str:
    """The system message of a ranking in this language; each call of the run has the same."""
    pool = numbered_pool(7)  # two calls
    parts = make_ranker(similarity=descending(pool))
    await parts.ranker.rank(SUMMARY, pool, language=language)
    assert {call["messages"][0]["role"] for call in parts.llm.calls} == {"system"}
    [text] = {call["messages"][0]["content"] for call in parts.llm.calls}
    return text


@pytest.mark.parametrize(("language", "name"), [("en", "CV summary"), ("tr", "CV özeti")])
async def test_the_model_is_told_that_it_has_the_summary_and_not_the_cv(
    make_ranker, language, name
):
    """The summary is shorter than the CV: what it does not show can still be in the CV.

    A reason that says "not stated in the CV" is thus a claim that the ranker cannot make.
    """
    system = await system_text(make_ranker, language)
    assert "You have a summary of the CV, not the CV." in system
    assert "Never write that the CV or the student lacks a thing" in system
    # An absence is said only of the summary, with the name that the pages of the student use.
    assert f'write only that the "{name}" does not show it' in system


async def test_the_rule_of_the_reasons_is_the_same_in_both_languages(make_ranker):
    english = await system_text(make_ranker, "en")
    turkish = await system_text(make_ranker, "tr")
    # Only the example of how a reason speaks to the student is in the language of the reasons.
    turkish = turkish.replace(PERSON_RULE["tr"], PERSON_RULE["en"])
    assert turkish.replace("CV özeti", "CV summary").replace("Turkish", "English") == english


# --- At most 20 results in every mode (FR-38 shortlist, D-8.2-09) ----------------------------


async def test_the_shortlist_and_the_full_text_order_are_cut_at_20(make_ranker):
    pool = numbered_pool(25)
    # The 20 most similar opportunities go to the LLM.
    parts = make_ranker(similarity=descending(pool))
    ranking = await parts.ranker.rank(SUMMARY, list(reversed(pool)))
    sent = sorted(i for batch in parts.llm.batches for i in batch)
    assert sent == [o.id for o in pool[:20]]
    assert ranking.mode is Mode.LLM and len(ranking.items) == 20

    # The full-text fallback has the same cut.
    embedder = ScriptedEmbedder(error=AIProviderError("server error", retryable=True))
    parts = make_ranker(embedder=embedder)
    ranking = await parts.ranker.rank(SUMMARY, pool)
    assert ranking.mode is Mode.FULL_TEXT and len(ranking.items) == 20


# --- A cold cache fills over the requests (D-8.2-05, NFR-17) ---------------------------------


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


# --- A fallback leaves one log line with its stage and cause (NFR-19) ------------------------


def fallback_lines(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == "app.ai_search.ranking"]


async def test_an_llm_fallback_logs_the_stage_and_the_error_without_the_summary(
    make_ranker, caplog
):
    pool = numbered_pool(3)
    failure = AIProviderError(
        "https://llm.test/v1/chat/completions returned HTTP 400", retryable=False
    )
    llm = ScoringLLM({}, fail_ids={"o00"}, failure=failure)
    with caplog.at_level("WARNING", logger="app.ai_search.ranking"):
        ranking = await make_ranker(similarity=descending(pool), llm=llm).ranker.rank(SUMMARY, pool)

    assert ranking.mode is Mode.SIMILARITY
    [line] = fallback_lines(caplog)
    assert "stage=llm" in line and "mode=similarity" in line
    assert "error=AIProviderError" in line and "returned HTTP 400" in line
    assert re.search(r" seconds=\d+\.\d ", line + " ")
    assert SUMMARY not in caplog.text and "Python" not in caplog.text


async def test_an_invalid_answer_logs_only_the_kind_of_the_error(make_ranker, caplog):
    pool = numbered_pool(3)
    llm = ScoringLLM({}, fail_ids={"o00"}, failure="PRIVATE words of the model")
    with caplog.at_level("WARNING", logger="app.ai_search.ranking"):
        await make_ranker(similarity=descending(pool), llm=llm).ranker.rank(SUMMARY, pool)

    [line] = fallback_lines(caplog)
    assert "stage=llm" in line and "error=AIResponseError" in line
    assert "PRIVATE" not in caplog.text


async def test_an_embedding_fallback_logs_its_stage(make_ranker, caplog):
    embedder = ScriptedEmbedder(delay_s=1)
    with caplog.at_level("WARNING", logger="app.ai_search.ranking"):
        ranking = await make_ranker(embedder=embedder, embedding_timeout_s=0.05).ranker.rank(
            "Skills: Python, PyTorch.", text_pool()
        )

    assert ranking.mode is Mode.FULL_TEXT
    [line] = fallback_lines(caplog)
    assert "stage=embedding" in line and "mode=full_text" in line
    assert "error=AITimeoutError" in line


async def test_a_fallback_line_keeps_no_secret_of_the_address_or_the_message(make_ranker, caplog):
    pool = numbered_pool(3)
    failure = AIProviderError(
        "cannot reach https://user:pass@llm.test:8443/v1/chat/completions?key=SECRET1&x=1#frag:"
        " Bearer SECRET2 api_key=SECRET3 token: SECRET4",
        retryable=False,
    )
    llm = ScoringLLM({}, fail_ids={"o00"}, failure=failure)
    with caplog.at_level("WARNING", logger="app.ai_search.ranking"):
        await make_ranker(similarity=descending(pool), llm=llm).ranker.rank(SUMMARY, pool)

    [line] = fallback_lines(caplog)
    assert "https://llm.test:8443/v1/chat/completions" in line
    assert "SECRET" not in line and "user:pass" not in line
    assert "#frag" not in line and "?" not in line


async def test_the_detail_of_a_fallback_line_has_at_most_200_characters(make_ranker, caplog):
    pool = numbered_pool(3)
    failure = AIProviderError("no answer " + "x" * 500, retryable=False)
    llm = ScoringLLM({}, fail_ids={"o00"}, failure=failure)
    with caplog.at_level("WARNING", logger="app.ai_search.ranking"):
        await make_ranker(similarity=descending(pool), llm=llm).ranker.rank(SUMMARY, pool)

    [line] = fallback_lines(caplog)
    assert len(line.split(" detail=", 1)[1]) <= 200


async def test_a_run_with_no_fallback_logs_nothing(make_ranker, caplog):
    pool = numbered_pool(3)
    with caplog.at_level("WARNING", logger="app.ai_search.ranking"):
        ranking = await make_ranker(similarity=descending(pool)).ranker.rank(SUMMARY, pool)

    assert ranking.mode is Mode.LLM and fallback_lines(caplog) == []
