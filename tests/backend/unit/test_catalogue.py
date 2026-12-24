"""The catalogue of skills and interests: one entry for one thing, found by each spelling."""

import pytest

from app.catalogue import ENTRIES, KINDS, find, key
from app.catalogue import lookup as lookup_module


@pytest.mark.parametrize(
    "kind, spelling, name",
    [
        ("skill", "ReactJS", "React"),
        ("skill", "node js", "Node.js"),
        ("skill", "JS", "JavaScript"),
        ("skill", "makine ogrenmesi", "Machine learning"),
        ("interest", "Yapay zekâ", "Artificial intelligence"),
        ("skill", "Ｐｙｔｈｏｎ", "Python"),
        ("skill", "React Native developer", None),  # never a part of a longer text
        ("skill", "Robotics", None),  # an interest, not a skill
        ("skill", " . - ", None),
        # laboratory, engineering, business and design
        ("skill", "FTIR", "FT-IR spectroscopy"),
        ("skill", "UV-VIS", "UV-Vis spectroscopy"),
        ("skill", "hücre kültürü", "Cell culture"),
        ("skill", "SAP 2000", "SAP2000"),
        ("skill", "SAP", "SAP"),
        ("skill", "MUHASEBE", "Accounting"),
        # a word of ordinary text is no spelling of a program or a method
        ("skill", "in design", None),
        ("skill", "after effects", None),
        ("skill", "Inventor", None),
        ("skill", "SEM", None),  # also search engine marketing
    ],
)
def test_a_spelling_finds_its_entry_and_another_text_finds_nothing(kind, spelling, name):
    term = find(kind, spelling)
    assert (term.name if term else None) == name


def test_related_things_are_different_entries():
    pairs = [("Java", "JavaScript"), ("C", "C++"), ("C", "C#"), ("SQL", "PostgreSQL")]
    assert all(find("skill", a) is not find("skill", b) for a, b in pairs)
    assert key("scikit-learn") == key("Scikit Learn") and key("C++") != key("C") != key("C#")


def test_each_entry_has_an_english_and_a_turkish_name_that_find_it():
    assert len(ENTRIES) >= 200
    for term in ENTRIES:
        assert term.name.strip() and term.tr.strip()
        assert term.kinds and term.kinds <= set(KINDS)
        for kind in term.kinds:
            assert all(find(kind, spelling) is term for spelling in term.spellings)


def test_two_entries_of_one_kind_with_one_key_stop_the_import(monkeypatch):
    rows = (("React", "React", (), "skill"), ("React.js", "React.js", ("REACT",), "skill"))
    monkeypatch.setattr(lookup_module, "TERMS", rows)
    with pytest.raises(ValueError, match="has the key of 'React'"):
        lookup_module._build()
