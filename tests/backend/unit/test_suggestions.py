"""Suggestions for the skill, interest and field-of-study fields."""

from fastapi.testclient import TestClient

from app.main import create_app
from app.suggestions.service import SuggestionService


class FakeTerms:
    def __init__(self, **terms: list[str]) -> None:
        self.by_kind = terms
        self.asked: list[str] = []

    async def terms(self, kind):
        self.asked.append(kind)
        return self.by_kind.get(kind, [])


async def test_catalogue_skills_match_the_start_of_any_spelling_first():
    found = await SuggestionService().suggest("skill", "pyt")

    assert found[0].value == "Python"
    # "golang" is an alias of Go: an alias finds the entry, which shows its name.
    assert [s.value for s in await SuggestionService().suggest("skill", "golang")] == ["Go"]


async def test_a_match_inside_a_term_comes_after_the_matches_at_its_start():
    # Neither is a catalogue entry.
    service = SuggestionService(FakeTerms(skill=["Spectral zymography", "Zymography imaging"]))

    values = [s.value for s in await service.suggest("skill", "zymograph")]

    assert values == ["Zymography imaging", "Spectral zymography"]


async def test_a_published_term_that_starts_with_the_text_is_not_crowded_out():
    service = SuggestionService(FakeTerms(skill=["Quantum annealing"]))

    values = [s.value for s in await service.suggest("skill", "q", limit=5)]

    # Short texts match many catalogue entries inside a word; a start match still shows.
    assert "Quantum annealing" in values


async def test_the_label_is_in_the_page_language_and_the_value_is_the_catalogue_name():
    [english] = [
        s
        for s in await SuggestionService().suggest("interest", "machine")
        if s.value == "Machine learning"
    ]
    [turkish] = [
        s
        for s in await SuggestionService().suggest("interest", "makine", language="tr")
        if s.value == "Machine learning"
    ]

    assert english.label == "Machine learning"
    assert turkish.label != turkish.value  # the Turkish name, "Makine öğrenmesi"


async def test_published_terms_are_added_once_and_the_catalogue_name_wins():
    service = SuggestionService(
        FakeTerms(skill=["python", "Quantum annealing", "  Quantum   annealing "])
    )

    values = [s.value for s in await service.suggest("skill", "q")]
    python = [s.value for s in await service.suggest("skill", "python")]

    assert values.count("Quantum annealing") == 1
    assert python.count("Python") == 1 and "python" not in python


async def test_fields_of_study_come_from_public_data_only():
    terms = FakeTerms(field_of_study=["Computer Engineering", "Chemistry"])

    found = await SuggestionService(terms).suggest("field_of_study", "comp")

    assert [s.value for s in found] == ["Computer Engineering"]
    assert terms.asked == ["field_of_study"]
    assert await SuggestionService().suggest("field_of_study", "comp") == []


async def test_turkish_letters_and_case_do_not_matter():
    terms = FakeTerms(field_of_study=["Bilgisayar Mühendisliği"])

    found = await SuggestionService(terms).suggest("field_of_study", "MUHENDIS")

    assert [s.value for s in found] == ["Bilgisayar Mühendisliği"]


async def test_an_empty_query_and_the_limit():
    assert await SuggestionService().suggest("skill", "   ") == []
    assert len(await SuggestionService().suggest("skill", "a", limit=3)) == 3


def test_the_route_answers_from_the_catalogue_without_a_database():
    client = TestClient(create_app())

    response = client.get("/suggestions", params={"kind": "skill", "q": "pyth", "lang": "tr"})

    assert response.status_code == 200
    assert response.json()["items"][0] == {"value": "Python", "label": "Python"}


def test_the_route_refuses_an_unknown_kind_or_a_long_query():
    client = TestClient(create_app())

    assert client.get("/suggestions", params={"kind": "password", "q": "a"}).status_code == 422
    assert client.get("/suggestions", params={"kind": "skill", "q": "a" * 101}).status_code == 422
