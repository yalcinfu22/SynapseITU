"""Offline checks of the WBS-15.4 labelled set used by the matching harness."""

import asyncio
import json
import math
from pathlib import Path
from uuid import UUID

import pytest

from evaluation.baselines import KeywordBaseline
from evaluation.harness import evaluate, load

DATA_DIR = Path(__file__).resolve().parents[3] / "backend/evaluation/data"
BATCHES = ("v1", "computing", "engineering", "interdisciplinary")


@pytest.fixture(params=BATCHES)
def dataset_path(request):
    return DATA_DIR / f"labelled_set_{request.param}.json"


def test_labelled_set_has_ten_students_with_valid_labels(dataset_path):
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    documents, queries = load(dataset_path)

    assert len(queries) == len({query["id"] for query in queries}) == 10
    assert len(documents) == len(dataset["documents"]) == 24
    assert all(doc.id.strip() and doc.text.strip() for doc in documents.values())

    for query in queries:
        candidates = set(query["candidates"])
        relevant = set(query["relevant"])
        assert query["id"].strip() and query["text"].strip(), query["id"]
        assert len(candidates) == len(query["candidates"]) == 18, query["id"]
        assert len(relevant) == len(query["relevant"]), query["id"]
        assert relevant and relevant < candidates <= documents.keys(), query["id"]


@pytest.mark.parametrize("batch", BATCHES[1:])
def test_new_opportunity_ids_are_opaque_uuids(batch):
    documents, _ = load(DATA_DIR / f"labelled_set_{batch}.json")

    for doc_id in documents:
        parsed = UUID(doc_id)
        assert parsed.version == 4 and str(parsed) == doc_id


def test_labelled_set_covers_both_cross_language_directions(dataset_path):
    turkish_letters = set("çğıöşüÇĞİÖŞÜ")
    documents, queries = load(dataset_path)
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

    if dataset_path.stem != "labelled_set_v1":
        for query in queries:
            assert len(query["relevant"]) == 2
            assert sum(doc_id in turkish_documents for doc_id in query["relevant"]) == 1


def test_keyword_baseline_scores_every_student(dataset_path):
    documents, queries = load(dataset_path)

    report = asyncio.run(evaluate(documents, queries, [KeywordBaseline()]))

    assert report["per_query"].keys() == {query["id"] for query in queries}
    for scores in report["per_query"].values():
        precision = scores["keyword"]["precision@5"]
        assert math.isfinite(precision) and 0 <= precision <= 1


def test_batches_use_distinct_profiles_and_opportunities():
    ids = set()
    texts = set()
    for batch in BATCHES:
        dataset = json.loads((DATA_DIR / f"labelled_set_{batch}.json").read_text(encoding="utf-8"))
        for item in dataset["documents"] + dataset["queries"]:
            normalized = " ".join(item["text"].casefold().split())
            assert item["id"] not in ids, item["id"]
            assert normalized not in texts, item["id"]
            ids.add(item["id"])
            texts.add(normalized)
