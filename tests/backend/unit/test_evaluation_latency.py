"""WBS-15.5: the time of the ranking part of the AI search (component evidence for MC-04)."""

import asyncio
import json

import pytest
from ai_search_fakes import ScoringLLM, ScriptedEmbedder

from app.ai.errors import AIProviderError
from app.ai_search.ranking import Mode, Ranking
from evaluation.baselines import Doc
from evaluation.latency import Sample, main, measure, percentile, summarize, to_markdown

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
    assert samples == [Sample("q1", 2.5, "llm"), Sample("q2", 0.25, "llm")]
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
            pass

        async def rank(self, cv_summary, pool):
            loops.append(asyncio.get_running_loop())
            return Ranking(Mode.LLM, [])

    monkeypatch.setattr("evaluation.latency.Ranker", LoopRecordingRanker)
    monkeypatch.setattr("evaluation.latency.build_embedding_client", lambda settings: None)
    monkeypatch.setattr("evaluation.latency.build_llm_gateway", lambda settings: None)
    labelled = {"documents": [{"id": d.id, "text": d.text} for d in DOCS.values()]}
    paths = [tmp_path / "set_a.json", tmp_path / "set_b.json"]
    for path in paths:
        path.write_text(json.dumps(labelled | {"queries": QUERIES}), encoding="utf-8")
    out = tmp_path / "latency.json"

    assert main(["--data", *map(str, paths), "--out", str(out)]) == 0

    assert len(loops) == 4
    assert len(set(loops)) == 1
    samples = json.loads(out.read_text(encoding="utf-8"))["samples"]
    assert [s["query_id"] for s in samples] == ["set_a:q1", "set_a:q2", "set_b:q1", "set_b:q2"]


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


def test_the_table_names_the_settings_of_the_run():
    report = summarize([Sample("q1", 3.0, "llm"), Sample("q2", 0.4, "similarity")])
    report["settings"] = {"llm_model": "m-llm", "llm_timeout_s": 12, "embedding_timeout_s": 4}
    text = to_markdown(report)
    for part in ("m-llm", "12 s", "4 s", "llm 1", "similarity 1", "2 requests", "not MC-04"):
        assert part in text
