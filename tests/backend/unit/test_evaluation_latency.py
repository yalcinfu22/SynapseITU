"""WBS-15.5: the time of the ranking part of the AI search (component evidence for MC-04)."""

import asyncio
import json
from types import SimpleNamespace

import pytest
from ai_search_fakes import ScoringLLM, ScriptedEmbedder

from app.ai.errors import AIProviderError
from app.ai_search.ranking import Mode, Ranking
from evaluation.baselines import Doc
from evaluation.latency import (
    Sample,
    main,
    measure,
    measure_sets,
    model_settings,
    percentile,
    settings_report,
    summarize,
    to_markdown,
)

DOCS = {
    "d1": Doc("d1", "Economics survey assistant"),
    "d2": Doc("d2", "Vision intern for image models"),
}
QUERIES = [
    {"id": "q1", "text": "Skills: Python.", "relevant": ["d2"]},
    {"id": "q2", "text": "Skills: statistics.", "candidates": ["d1"], "relevant": ["d1"]},
]


def clock(*times: float):
    """A clock that gives the times of the test, one for each read."""
    left = list(times)
    return lambda: left.pop(0)


@pytest.mark.parametrize(
    ("values", "p", "expected"),
    [
        (range(1, 21), 95, 19),  # rank ceil(0.95 * 20) = 19; an interpolation gives 19.05
        (range(1, 31), 95, 29),  # rank ceil(28.5) = 29; the maximum is 30
        ([4, 1, 3, 2], 50, 2),  # the order of the input does not matter
        ([7.5], 95, 7.5),
    ],
)
def test_the_percentile_is_the_nearest_rank(values, p, expected):
    assert percentile(list(values), p) == expected


def test_no_percentile_of_nothing():
    with pytest.raises(ValueError):
        percentile([], 95)


async def test_each_request_has_its_seconds_and_its_mode(make_ranker):
    parts = make_ranker(scores={"d1": 10, "d2": 90})
    samples = await measure(DOCS, QUERIES, parts.ranker, clock=clock(10.0, 12.5, 20.0, 20.25))
    # q1 embeds both documents; q2 ranks one whose vector the Ranker has kept.
    assert samples == [Sample("q1", 2.5, "llm", 2), Sample("q2", 0.25, "llm", 0)]
    # The real ranker ran, and each request ranked only its candidates (the eligible pool).
    assert [sorted(batch) for batch in parts.llm.batches] == [["d1", "d2"], ["d1"]]


async def test_a_fallback_is_counted_as_its_own_mode(make_ranker):
    no_llm = make_ranker(llm=ScoringLLM(fail_ids={"d1"}))
    no_embedding = make_ranker(
        embedder=ScriptedEmbedder(error=AIProviderError("down", retryable=False))
    )
    samples = await measure(DOCS, QUERIES[:1], no_llm.ranker, clock=clock(0, 1))
    samples += await measure(DOCS, QUERIES[:1], no_embedding.ranker, clock=clock(0, 1))
    assert [s.mode for s in samples] == ["similarity", "full_text"]


def test_all_sets_run_in_one_event_loop(tmp_path, monkeypatch):
    # The HTTP clients of the models keep their connections, and a connection of a closed
    # event loop cannot be used again. Thus a second set in a new loop fails.
    loops = []

    class LoopRecordingRanker:
        def __init__(self, embedder, llm):
            self.embedder = embedder

        async def rank(self, cv_summary, pool):
            loops.append(asyncio.get_running_loop())
            return Ranking(Mode.LLM, [])

    monkeypatch.setattr("evaluation.latency.Ranker", LoopRecordingRanker)
    monkeypatch.setattr(
        "evaluation.latency.build_embedding_client", lambda settings: SimpleNamespace(embed=None)
    )
    # The report names only the host of a server: an address can carry a key.
    monkeypatch.setenv("LLM_BASE_URL", "http://user:address-secret@127.0.0.1:11434/v1")
    monkeypatch.delenv("EMBEDDING_BASE_URL", raising=False)
    monkeypatch.delenv("AI_SEARCH_LLM_BASE_URL", raising=False)
    monkeypatch.setattr("evaluation.latency.build_llm_gateway", lambda settings: None)
    labelled = {"documents": [{"id": d.id, "text": d.text} for d in DOCS.values()]}
    paths = [tmp_path / "set_a.json", tmp_path / "set_b.json"]
    for path in paths:
        path.write_text(json.dumps(labelled | {"queries": QUERIES}), encoding="utf-8")
    out = tmp_path / "latency.json"

    assert main(["--data", *map(str, paths), "--out", str(out)]) == 0

    assert len(loops) == 4
    assert len(set(loops)) == 1
    report = json.loads(out.read_text(encoding="utf-8"))
    samples = report["samples"]
    assert [s["query_id"] for s in samples] == ["set_a:q1", "set_a:q2", "set_b:q1", "set_b:q2"]
    assert [s["embedded_documents"] for s in samples] == [0, 0, 0, 0]  # this ranker embeds nothing
    assert (report["settings"]["llm_host"], report["settings"]["embedding_host"]) == (
        "127.0.0.1",
        "127.0.0.1",
    )
    assert "address-secret" not in out.read_text(encoding="utf-8")


def test_the_summary_gives_the_p95_with_the_share_of_llm_answers():
    samples = [Sample(f"q{n}", float(n), "llm") for n in range(1, 29)]
    samples += [Sample("q29", 29.0, "similarity"), Sample("q30", 30.0, "full_text")]
    report = summarize(samples)
    assert report["requests"] == 30
    assert report["enough_requests"] is True  # MC-04 asks for at least 30
    assert report["modes"] == {"llm": 28, "similarity": 1, "full_text": 1}
    assert report["llm_share"] == 0.9333
    assert report["first_request_s"] == 1.0
    assert (report["p50_s"], report["p95_s"], report["max_s"]) == (15.0, 29.0, 30.0)
    # A fast fallback must not hide a slow LLM: the LLM answers also have their own p95.
    assert report["llm_p95_s"] == 27.0
    assert summarize(samples[:29])["enough_requests"] is False


async def test_the_number_is_of_the_documents_that_the_request_sends_to_the_embedding_server(
    make_ranker,
):
    parts = make_ranker(scores={"d1": 10, "d2": 90})
    embed_of_the_ranker = parts.ranker.embedder.embed
    one = [{"id": "q1", "text": "Skills: statistics.", "candidates": ["d1"], "relevant": ["d1"]}]
    both = [{"id": "q2", "text": "Skills: Python.", "relevant": ["d2"]}]
    samples = await measure(DOCS, one, parts.ranker, clock=clock(0, 1))
    assert parts.ranker.embedder.embed == embed_of_the_ranker  # the counter is gone after a run
    samples += await measure(DOCS, both + one, parts.ranker, clock=clock(0, 1, 2, 3))
    # Not only the first request, and one Ranker over two calls (two sets) keeps its vectors.
    assert [s.embedded_documents for s in samples] == [1, 1, 0]
    # The Ranker keeps the vectors by the text: the same id with another text is embedded.
    other_set = {"d1": Doc("d1", "Robotics lab assistant")}
    samples = await measure(other_set, one, parts.ranker, clock=clock(0, 1))
    assert samples[0].embedded_documents == 1
    # The summary of the student is a query, not a document: it is not in the number.
    documents = [t for call in parts.embedder.calls for t in call if "Skills:" not in t]
    assert len(documents) == 3


async def test_the_sets_of_one_run_share_the_vectors_of_the_ranker(make_ranker, tmp_path):
    labelled = {"documents": [{"id": d.id, "text": d.text} for d in DOCS.values()]}
    paths = [tmp_path / "set_a.json", tmp_path / "set_b.json"]
    for path in paths:
        path.write_text(json.dumps(labelled | {"queries": QUERIES}), encoding="utf-8")
    parts = make_ranker(scores={"d1": 10, "d2": 90})

    samples = await measure_sets(paths, parts.ranker)

    assert [s.query_id for s in samples] == ["set_a:q1", "set_a:q2", "set_b:q1", "set_b:q2"]
    # A text that set_a embedded is not sent again for set_b.
    assert [s.embedded_documents for s in samples] == [2, 0, 0, 0]


async def test_a_request_after_an_embedding_failure_embeds_again_and_the_report_says_so(
    make_ranker,
):
    """The Ranker keeps only the vectors of a chunk that succeeded. So the same pool after a
    failure is embedded again; a count of "texts seen before" would say 0 here."""
    embedder = ScriptedEmbedder(fail_on="Economics")
    parts = make_ranker(embedder=embedder, scores={"d1": 10, "d2": 90})

    [failed] = await measure(DOCS, QUERIES[:1], parts.ranker, clock=clock(0, 1))
    embedder.fail_on = None
    [again, kept] = await measure(DOCS, QUERIES[:1] * 2, parts.ranker, clock=clock(0, 1, 2, 3))

    assert (failed.mode, failed.embedded_documents) == ("full_text", 2)  # sent, with no result
    assert (again.mode, again.embedded_documents) == ("llm", 2)
    assert (kept.mode, kept.embedded_documents) == ("llm", 0)


async def test_a_document_that_left_the_cache_of_the_ranker_is_counted_again(make_ranker):
    docs = DOCS | {"d3": Doc("d3", "Soil chemistry field work")}
    parts = make_ranker(scores={"d1": 10, "d2": 90, "d3": 50}, cache_size=2)
    queries = [
        {"id": "a", "text": "Skills: Python.", "candidates": ["d1", "d2"], "relevant": []},
        {"id": "b", "text": "Skills: Python.", "candidates": ["d3"], "relevant": []},  # d1 goes
        {"id": "c", "text": "Skills: Python.", "candidates": ["d1"], "relevant": []},
    ]
    samples = await measure(docs, queries, parts.ranker, clock=clock(0, 1, 2, 3, 4, 5))
    assert [s.embedded_documents for s in samples] == [2, 1, 1]


def test_the_run_uses_the_model_settings_of_the_ranker_of_the_application():
    shared = {"LLM_BASE_URL": "http://127.0.0.1:11434/v1", "LLM_MODEL": "shared-model"}
    assert model_settings(shared).llm_model == "shared-model"
    own = {"AI_SEARCH_LLM_BASE_URL": "http://10.0.0.5:8000/v1", "AI_SEARCH_LLM_MODEL": "own"}
    settings = model_settings(shared | own)
    assert (settings.llm_model, settings.llm_base_url) == ("own", "http://10.0.0.5:8000/v1")


def test_the_report_names_the_ranker_settings_of_the_run_and_no_key():
    shared = {"LLM_BASE_URL": "http://127.0.0.1:11434/v1", "LLM_MODEL": "shared-model"}
    own = {
        "AI_SEARCH_LLM_BASE_URL": "https://ranker.example.com/v1",
        "AI_SEARCH_LLM_MODEL": "own-model",
        "AI_SEARCH_LLM_API_KEY": "secret-key",
        "AI_SEARCH_LLM_REASONING_EFFORT": "low",
        "AI_SEARCH_LLM_TEMPERATURE": "",
    }
    env = shared | own
    settings = settings_report(model_settings(env), env)
    assert settings["llm_settings"] == "AI_SEARCH_LLM_*"
    assert (settings["llm_model"], settings["llm_host"]) == ("own-model", "ranker.example.com")
    assert (settings["llm_reasoning_effort"], settings["llm_temperature"]) == ("low", None)
    assert "secret-key" not in json.dumps(settings)
    assert settings_report(model_settings(shared), shared)["llm_settings"] == "LLM_*"
    text = to_markdown(summarize([Sample("q1", 3.0, "llm")]) | {"settings": settings})
    for part in ("`AI_SEARCH_LLM_*`", "reasoning effort low", "temperature none"):
        assert part in text


def test_the_summary_separates_the_requests_that_embed_documents():
    # Four requests embed documents and are slow; twenty send no document to the embedder.
    samples = [Sample(f"new{n}", 30.0 + n, "llm", 3) for n in range(1, 5)]
    samples += [Sample(f"old{n}", float(n), "llm", 0) for n in range(1, 21)]
    report = summarize(samples)
    slow = {"requests": 4, "p50_s": 32.0, "p95_s": 34.0, "max_s": 34.0}
    fast = {"requests": 20, "p50_s": 10.0, "p95_s": 19.0, "max_s": 20.0}
    assert (report["with_document_embedding"], report["without_document_embedding"]) == (
        slow,
        fast,
    )
    assert report["p95_s"] == 33.0  # the percentile of all requests does not change
    text = to_markdown(report)
    assert "| with document embedding (4) | 32.00 | 34.00 | 34.00 |" in text
    assert "| no document embedding (20) | 10.00 | 19.00 | 20.00 |" in text


def test_a_run_with_no_request_of_one_kind_has_no_row_for_it():
    report = summarize([Sample("q1", 3.0, "llm", 2)])
    assert report["without_document_embedding"] is None
    assert "no document embedding" not in to_markdown(report)
    assert "| with document embedding (1) | 3.00 | 3.00 | 3.00 |" in to_markdown(report)


def test_the_table_names_the_settings_of_the_run():
    report = summarize([Sample("q1", 3.0, "llm"), Sample("q2", 0.4, "similarity")])
    report["settings"] = {"llm_model": "m-llm", "llm_timeout_s": 12, "embedding_timeout_s": 4}
    text = to_markdown(report)
    for part in ("m-llm", "12 s", "4 s", "llm 1", "similarity 1", "2 requests", "not MC-04"):
        assert part in text
