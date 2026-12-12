"""WBS-8.2 in the matching evaluation harness (WBS-15.4): the third system for NFR-26."""

import pytest
from ai_search_fakes import ScoringLLM

from evaluation.baselines import AISearchSystem, Doc
from evaluation.harness import nfr26_passed

DOCS = [
    Doc("d1", "Economics survey assistant"),
    Doc("d2", "Vision intern for image models"),
    Doc("d3", "Chemistry lab assistant"),
]
SIMILARITY = {"Economics": 0.2, "Vision": 0.9, "Chemistry": 0.5}


async def test_the_ai_search_is_a_system_of_the_harness(make_ranker):
    parts = make_ranker(similarity=SIMILARITY, scores={"d1": 10, "d2": 60, "d3": 95})
    system = AISearchSystem(parts.ranker)
    assert system.name == "ai_search"
    assert await system.rank("Skills: Python.", DOCS) == ["d3", "d2", "d1"]
    assert system.modes == {"llm": 1}

    # A fallback gives the order of the embedding baseline. The harness must show it:
    # a run counts for NFR-26 only when every query has the mode "llm".
    broken = make_ranker(similarity=SIMILARITY, llm=ScoringLLM(fail_ids={"d1"}))
    system = AISearchSystem(broken.ranker)
    assert await system.rank("Skills: Python.", DOCS) == ["d2", "d3", "d1"]
    assert await system.rank("Skills: Python.", DOCS) == ["d2", "d3", "d1"]
    assert system.modes == {"similarity": 2}


@pytest.mark.parametrize(
    ("queries", "modes", "precision", "expected"),
    [
        (2, {"llm": 2}, 0.4, True),
        (2, {"llm": 2}, 0.3, False),
        (2, {"llm": 2}, 0.2, False),
        (2, {"llm": 1, "similarity": 1}, 0.4, False),
        (2, {"llm": 1}, 0.4, False),
        (0, {}, 0.4, False),
    ],
)
def test_nfr26_requires_strict_improvement_and_llm_for_each_query(
    queries, modes, precision, expected
):
    report = {
        "queries": queries,
        "summary": {
            "keyword": {"precision@5": 0.2},
            "embedding": {"precision@5": 0.3},
            "ai_search": {"precision@5": precision},
        },
        "ai_search_modes": modes,
    }
    assert nfr26_passed(report) is expected
