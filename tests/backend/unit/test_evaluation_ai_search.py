"""WBS-8.2 in the matching evaluation harness (WBS-15.4): the third system for NFR-26."""

from evaluation.baselines import AISearchSystem, Doc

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
