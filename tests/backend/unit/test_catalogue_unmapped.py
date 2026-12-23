"""The list of the texts that are not in the catalogue yet (``python -m app.catalogue.unmapped``)."""

from app.catalogue.unmapped import Texts, report, unmapped


def test_it_lists_each_unknown_text_once_with_its_counts_most_used_first():
    texts = Texts(
        profile_skills=["Three.js", "three js", "React", "Welding", "THREE.JS"],
        required_skills=["Three.js", "reactjs", "Blueprint reading"],
        profile_interests=["Yapay zeka", "Chess", "chess"],
    )
    rows = unmapped(texts)
    assert [(r.kind, r.text, r.profiles, r.requirements) for r in rows] == [
        ("skill", "Three.js", 3, 1),
        ("interest", "Chess", 2, 0),
        ("skill", "Blueprint reading", 0, 1),
        ("skill", "Welding", 1, 0),
    ]


def test_a_known_spelling_is_not_listed_in_any_form():
    texts = Texts(
        profile_skills=["REACT.JS", "makine ogrenmesi", "node js", "  Python  "],
        required_skills=["Postgres", "C#"],
        profile_interests=["Robotik", "YAPAY ZEKÂ"],
    )
    assert unmapped(texts) == []


def test_a_skill_name_in_the_interests_is_unknown_as_an_interest():
    rows = unmapped(Texts(profile_skills=[], required_skills=[], profile_interests=["Python"]))
    assert [(r.kind, r.text) for r in rows] == [("interest", "Python")]


def test_the_report_has_only_the_text_and_the_two_numbers():
    texts = Texts(profile_skills=["Welding"], required_skills=["Welding"], profile_interests=[])
    lines = report(unmapped(texts)).splitlines()
    assert lines[0].split() == ["kind", "profiles", "requirements", "text"]
    assert lines[1].split() == ["skill", "1", "1", "Welding"]
    assert report([]) == "Each text is an entry of the catalogue."
