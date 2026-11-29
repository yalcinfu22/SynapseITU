"""Offline checks of the WBS-15.4 labelled set used by the matching harness."""

import asyncio
import json
import math
from pathlib import Path

from evaluation.baselines import KeywordBaseline
from evaluation.harness import evaluate, load

DATASET = Path(__file__).resolve().parents[3] / "backend/evaluation/data/labelled_set_v1.json"


def test_labelled_set_has_ten_students_with_valid_labels():
    dataset = json.loads(DATASET.read_text(encoding="utf-8"))
    documents, queries = load(DATASET)

    assert len(queries) == len({query["id"] for query in queries}) == 10
    assert len(documents) == len(dataset["documents"])
    assert all(doc.id.strip() and doc.text.strip() for doc in documents.values())

    for query in queries:
        candidates = set(query["candidates"])
        relevant = set(query["relevant"])
        assert query["id"].strip() and query["text"].strip(), query["id"]
        assert len(candidates) == len(query["candidates"]) == 18, query["id"]
        assert len(relevant) == len(query["relevant"]), query["id"]
        assert relevant and relevant < candidates <= documents.keys(), query["id"]


def test_labelled_set_covers_both_cross_language_directions():
    turkish_letters = set("çğıöşüÇĞİÖŞÜ")
    documents, queries = load(DATASET)
    turkish_documents = {
        doc.id for doc in documents.values() if turkish_letters.intersection(doc.text)
    }
    turkish_queries = {
        query["id"] for query in queries if turkish_letters.intersection(query["text"])
    }

    assert len(turkish_documents) == 12
    assert len(turkish_queries) == 5
    language_pairs = {
        (query["id"] in turkish_queries, relevant in turkish_documents)
        for query in queries
        for relevant in query["relevant"]
    }
    assert {(False, True), (True, False)} <= language_pairs


def test_keyword_baseline_scores_every_student():
    documents, queries = load(DATASET)

    report = asyncio.run(evaluate(documents, queries, [KeywordBaseline()]))

    assert report["per_query"].keys() == {query["id"] for query in queries}
    for scores in report["per_query"].values():
        precision = scores["keyword"]["precision@5"]
        assert math.isfinite(precision) and 0 <= precision <= 1
