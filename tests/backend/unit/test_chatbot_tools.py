"""WBS-10.3: the tools that give the university chatbot its platform data (FR-53, FR-54).

The decisions D-10.3-01 to D-10.3-13 and the conditions C10-1 and C10-3 are in the decision
log of issue #57. The fakes for the data of other owners (opportunities 5.1, university
records 13.2) are here, not in ``backend/app``. These are the critical tests; the wider
local suite is not in the repository.
"""

import json
from datetime import date

import pytest

from app.chatbot_tools.ports import RecordLink, UniversityRecord
from app.chatbot_tools.tools import ChatbotTools
from app.eligibility.models import Opportunity, Requirement

TODAY = date(2026, 11, 28)


# --- Fakes for the ports ---------------------------------------------------------------------


class FakeOpportunities:
    """Opportunities (WBS-5.1). Like the real port, it gives open-status records only."""

    def __init__(self, opportunities: list[Opportunity]) -> None:
        self.items = opportunities

    async def open_opportunities(self) -> list[Opportunity]:
        return [o for o in self.items if o.status == "open"]

    async def opportunity(self, opportunity_id: str) -> Opportunity | None:
        return next((o for o in await self.open_opportunities() if o.id == opportunity_id), None)


class FakeRecords:
    """University records (WBS-13.2). Like the real port, it gives active records only."""

    def __init__(
        self, records: list[UniversityRecord], links: dict[str, list[tuple[str, str]]]
    ) -> None:
        self.records = {r.id: r for r in records}
        self._links = links

    async def active(self, kind: str | None = None) -> list[UniversityRecord]:
        return [r for r in self.records.values() if kind is None or r.kind == kind]

    async def get(self, record_id: str) -> UniversityRecord | None:
        return self.records.get(record_id)

    async def links(self, record_id: str) -> list[RecordLink]:
        return [
            RecordLink(relation=relation, record=self.records[target])
            for relation, target in self._links.get(record_id, [])
        ]


class BrokenOpportunities(FakeOpportunities):
    async def open_opportunities(self) -> list[Opportunity]:
        raise RuntimeError("database is down")


def requirement(rid: str, rule_type: str, must_have: bool = True, **threshold) -> Requirement:
    return Requirement(id=rid, rule_type=rule_type, threshold=threshold, must_have=must_have)


def opportunities() -> list[Opportunity]:
    """Port order: vision, nlp, power, old, closed."""
    return [
        Opportunity(
            id="vision",
            title="Medical image segmentation assistant",
            description="PyTorch models for MRI segmentation.",
            institution="ITU",
            deadline=date(2026, 12, 31),
            requirements=[
                requirement("r1", "skill", skill="PyTorch"),
                requirement("p1", "skill", must_have=False, skill="medical imaging"),
            ],
        ),
        Opportunity(
            id="nlp",
            title="Turkish NLP intern",
            description="Python text classification for Turkish.",
            institution="ITU",
        ),
        Opportunity(
            id="power",
            title="MSc position in power systems",
            description="Grid stability research with Python.",
            institution="Other University",
            deadline=date(2026, 12, 10),
        ),
        Opportunity(
            id="old",
            title="Summer school assistant",
            description="Python help in the summer school.",
            institution="ITU",
            deadline=date(2026, 11, 1),
        ),
        Opportunity(
            id="closed",
            title="Closed Python position",
            description="Python and PyTorch.",
            institution="ITU",
            status="closed",
        ),
    ]


def records() -> FakeRecords:
    """Port order: prog-ai, lab-vision, pos-ra, lab-power. The payloads also have staff data."""
    return FakeRecords(
        [
            UniversityRecord(
                id="prog-ai",
                kind="program",
                name="MSc Artificial Intelligence",
                description="Graduate program in machine learning and robotics.",
                institution="ITU",
                source_url="https://uni.example/programs/ai",
                details={
                    "department": "Computer Engineering",
                    "degree_level": "MSc",
                    "coordinator_name": "Dr. Ayse Yilmaz",
                    "contact_email": "ayse.yilmaz@mail.example",
                },
            ),
            UniversityRecord(
                id="lab-vision",
                kind="lab",
                name="Computer Vision Lab",
                description="Research on medical image analysis.",
                institution="ITU",
                source_url="https://uni.example/labs/vision",
                details={
                    "research_areas": ["computer vision", "medical imaging"],
                    "head": "Prof. Mehmet Demir",
                    "email": "mehmet.demir@mail.example",
                },
            ),
            UniversityRecord(
                id="pos-ra",
                kind="position",
                name="Research assistant in vision",
                description="Work on segmentation models.",
                institution="ITU",
                source_url="https://uni.example/positions/ra",
                details={
                    "position_type": "Research Assistant",
                    "status": "open",
                    "application_deadline": "2026-12-20",
                    "lab_id": "lab-vision",
                    "program_id": "prog-ai",
                    "supervisor": "Prof. Mehmet Demir",
                    "phone": "+90 212 000 00 00",
                },
            ),
            UniversityRecord(
                id="lab-power",
                kind="lab",
                name="Power Systems Lab",
                description="Grid stability and energy research.",
                institution="Other University",
                source_url="https://other.example/labs/power",
                details={"research_areas": ["power systems"]},
            ),
        ],
        links={"pos-ra": [("position_lab", "lab-vision"), ("position_program", "prog-ai")]},
    )


@pytest.fixture
def tools() -> ChatbotTools:
    return ChatbotTools(
        opportunities=FakeOpportunities(opportunities()),
        records=records(),
        today=lambda: TODAY,
    )


def ids(result: dict) -> list[str]:
    return [item["id"] for item in result["results"]]


def assert_frame(result: dict, *extra: str) -> None:
    """Every answer has the same frame, is plain JSON, and has one source for each result."""
    assert set(result) == {"found", "results", "sources", *extra}
    assert json.loads(json.dumps(result)) == result
    assert result["found"] is bool(result["results"])
    assert [s["id"] for s in result["sources"]][: len(result["results"])] == ids(result)


def error_code(result: dict) -> str:
    assert set(result) == {"found", "results", "sources", "error"}
    assert result["found"] is False and result["results"] == [] and result["sources"] == []
    assert result["error"]["message"]
    return result["error"]["code"]


# --- The tool set (D-10.3-01, D-10.3-02, D-10.3-08) ------------------------------------------

CALLS = {
    "search_opportunities": {"query": "python"},
    "get_opportunity": {"id": "vision"},
    "compare_opportunities": {"ids": ["vision", "nlp"]},
    "search_university_records": {"query": "vision"},
    "get_university_record": {"id": "pos-ra"},
}


async def test_there_are_five_tools_and_an_unknown_tool_comes_back_as_data(tools):
    assert {d.name for d in tools.definitions} == set(CALLS)
    assert error_code(await tools.call("delete_everything", {})) == "unknown_tool"


async def test_no_tool_takes_the_student(tools):
    """NFR-07 by structure: a tool has no input for the student, so no result is personal."""
    for name, arguments in CALLS.items():
        extra = {
            "compare_opportunities": ("not_found",),
            "search_opportunities": ("total_matches",),
        }.get(name, ())
        assert_frame(await tools.call(name, arguments), *extra)
        for field in ("student_id", "user_id", "profile"):
            result = await tools.call(name, {**arguments, field: "student-42"})
            assert error_code(result) == "invalid_arguments", (name, field)


async def test_a_failing_store_is_an_error_not_an_empty_answer():
    """A store failure must not become "not in our data" (D-10.3-08)."""
    broken = ChatbotTools(
        opportunities=BrokenOpportunities(opportunities()),
        records=records(),
        today=lambda: TODAY,
    )
    with pytest.raises(RuntimeError, match="database is down"):
        await broken.call("search_opportunities", {"query": "python"})


# --- search_opportunities (FR-53: search and filter; C10-1) ----------------------------------


async def test_search_opportunities_by_keywords(tools):
    result = await tools.call("search_opportunities", {"query": "segmentation"})
    assert result == {
        "found": True,
        "total_matches": 1,
        "results": [
            {
                "id": "vision",
                "title": "Medical image segmentation assistant",
                "institution": "ITU",
                "deadline": "2026-12-31",
                "summary": "PyTorch models for MRI segmentation.",
            }
        ],
        "sources": [
            {
                "type": "opportunity",
                "id": "vision",
                "title": "Medical image segmentation assistant",
                "source_url": None,
            }
        ],
    }


async def test_search_leaves_out_closed_opportunities_and_passed_deadlines(tools):
    """ "old" and "closed" also have the word Python (D-10.3-06)."""
    assert ids(await tools.call("search_opportunities", {"query": "python"})) == [
        "nlp",
        "power",
    ]
    # More shared terms come first; letter case does not matter.
    result = await tools.call("search_opportunities", {"query": "PYTHON power systems"})
    assert ids(result) == ["power", "nlp"]


async def test_search_without_a_query_lists_all_by_nearest_deadline(tools):
    result = await tools.call("search_opportunities", {})
    assert_frame(result, "total_matches")
    assert ids(result) == ["power", "vision", "nlp"]  # no deadline comes last
    limited = await tools.call("search_opportunities", {"limit": 1})
    assert ids(limited) == ["power"]
    assert limited["total_matches"] == 3


async def test_search_with_no_match_says_not_found(tools):
    """FR-54: the chat then answers "not in our data"."""
    result = await tools.call("search_opportunities", {"query": "astronomy telescope"})
    assert result == {"found": False, "results": [], "sources": [], "total_matches": 0}


async def test_search_filters_alone_and_with_keywords(tools):
    """An opportunity with no deadline passes every deadline filter: it stays open."""
    cases = [
        ({"institution": "other university"}, ["power"]),  # letter case does not matter
        ({"institution": "Unknown University"}, []),
        ({"deadline_from": "2026-12-15"}, ["vision", "nlp"]),
        ({"deadline_from": "2027-01-01"}, ["nlp"]),
        ({"query": "python", "institution": "ITU"}, ["nlp"]),
        ({"query": "python", "deadline_from": "2026-12-15"}, ["nlp"]),
        ({"query": "segmentation", "institution": "Other University"}, []),
        (
            {"query": "python", "institution": "ITU", "deadline_from": "2027-01-01"},
            ["nlp"],
        ),
    ]
    for arguments, expected in cases:
        assert ids(await tools.call("search_opportunities", arguments)) == expected, arguments


async def test_wrong_arguments_come_back_as_data(tools):
    """The model can correct a wrong call (D-10.3-08)."""
    wrong = [
        ("search_opportunities", {"query": "x" * 301}),
        ("search_opportunities", {"limit": 11}),
        ("search_opportunities", {"deadline_from": "next month"}),
        ("search_opportunities", {"keywords": "python"}),
        ("get_opportunity", {}),
        ("get_opportunity", {"id": 7}),
        ("search_university_records", {}),
        ("search_university_records", {"query": "vision", "kind": "course"}),
        ("get_university_record", {"id": ""}),
    ]
    for name, arguments in wrong:
        result = await tools.call(name, arguments)
        assert error_code(result) == "invalid_arguments", (name, arguments)


# --- get_opportunity and compare_opportunities (FR-53: compare; D-10.3-11) -------------------


async def test_get_opportunity_gives_the_details_and_the_requirements(tools):
    result = await tools.call("get_opportunity", {"id": "vision"})
    assert_frame(result)
    assert result["results"] == [
        {
            "id": "vision",
            "title": "Medical image segmentation assistant",
            "institution": "ITU",
            "deadline": "2026-12-31",
            "description": "PyTorch models for MRI segmentation.",
            "requirements": [
                {
                    "rule_type": "skill",
                    "threshold": {"skill": "PyTorch"},
                    "must_have": True,
                },
                {
                    "rule_type": "skill",
                    "threshold": {"skill": "medical imaging"},
                    "must_have": False,
                },
            ],
        }
    ]


async def test_get_opportunity_finds_only_opportunities_that_accept_applications(tools):
    for opportunity_id in ("nope", "old", "closed"):
        result = await tools.call("get_opportunity", {"id": opportunity_id})
        assert result == {
            "found": False,
            "results": [],
            "sources": [],
        }, opportunity_id


async def test_compare_gives_the_same_fields_in_the_order_of_the_ids(tools):
    result = await tools.call("compare_opportunities", {"ids": ["power", "vision"]})
    assert_frame(result, "not_found")
    assert ids(result) == ["power", "vision"] and result["not_found"] == []
    single = await tools.call("get_opportunity", {"id": "power"})
    assert result["results"][0] == single["results"][0]


async def test_compare_keeps_the_records_it_has_and_names_the_missing_ids(tools):
    result = await tools.call("compare_opportunities", {"ids": ["nope", "vision", "old"]})
    assert_frame(result, "not_found")
    assert result["found"] is True  # 1 of 3 exists: the flow must not say "not in our data"
    assert ids(result) == ["vision"] and result["not_found"] == ["nope", "old"]

    none = await tools.call("compare_opportunities", {"ids": ["nope", "closed"]})
    assert none == {
        "found": False,
        "results": [],
        "sources": [],
        "not_found": ["nope", "closed"],
    }


async def test_compare_needs_2_to_5_different_ids(tools):
    for wrong in ([], ["vision"], ["vision", "vision"], ["a", "b", "c", "d", "e", "f"]):
        result = await tools.call("compare_opportunities", {"ids": wrong})
        assert error_code(result) == "invalid_arguments", wrong


# --- University records (FR-53: program, lab and position details; C10-3) --------------------


async def test_search_university_records_covers_all_kinds_and_filters(tools):
    result = await tools.call("search_university_records", {"query": "vision"})
    assert_frame(result)
    assert ids(result) == ["lab-vision", "pos-ra"]
    assert result["results"][0] == {
        "id": "lab-vision",
        "kind": "lab",
        "name": "Computer Vision Lab",
        "institution": "ITU",
        "summary": "Research on medical image analysis.",
        "source_url": "https://uni.example/labs/vision",
    }
    assert [s["type"] for s in result["sources"]] == ["lab", "position"]

    cases = [
        ({"query": "vision", "kind": "position"}, ["pos-ra"]),
        ({"query": "lab", "institution": "other university"}, ["lab-power"]),
        ({"query": "research", "kind": "lab", "institution": "ITU"}, ["lab-vision"]),
        ({"query": "astronomy"}, []),
    ]
    for arguments, expected in cases:
        result = await tools.call("search_university_records", arguments)
        assert ids(result) == expected, arguments


async def test_get_a_position_with_its_lab_and_program(tools):
    result = await tools.call("get_university_record", {"id": "pos-ra"})
    assert_frame(result)
    [position] = result["results"]
    assert position["details"] == {
        "position_type": "Research Assistant",
        "status": "open",
        "application_deadline": "2026-12-20",
    }
    assert position["links"] == [
        {
            "relation": "position_lab",
            "id": "lab-vision",
            "kind": "lab",
            "name": "Computer Vision Lab",
        },
        {
            "relation": "position_program",
            "id": "prog-ai",
            "kind": "program",
            "name": "MSc Artificial Intelligence",
        },
    ]
    # The linked records are sources too, so the answer can link to them (NFR-24).
    assert [(s["type"], s["id"]) for s in result["sources"]] == [
        ("position", "pos-ra"),
        ("lab", "lab-vision"),
        ("program", "prog-ai"),
    ]
    unknown = await tools.call("get_university_record", {"id": "nope"})
    assert unknown == {"found": False, "results": [], "sources": []}


async def test_no_staff_data_of_a_payload_reaches_a_result(tools):
    """NFR-07: only the allowed detail fields of each kind are kept; all other keys are dropped."""
    calls = [
        ("get_university_record", {"id": "prog-ai"}),
        ("get_university_record", {"id": "lab-vision"}),
        ("get_university_record", {"id": "pos-ra"}),
        ("search_university_records", {"query": "vision research program"}),
    ]
    for name, arguments in calls:
        text = json.dumps(await tools.call(name, arguments))
        for personal in (
            "Ayse",
            "Yilmaz",
            "Demir",
            "@mail.example",
            "+90",
            "supervisor",
        ):
            assert personal not in text, (arguments, personal)
        assert "lab_id" not in text and "program_id" not in text  # links, not details

    program = await tools.call("get_university_record", {"id": "prog-ai"})
    assert program["results"][0]["details"] == {
        "department": "Computer Engineering",
        "degree_level": "MSc",
    }


async def test_a_detail_key_of_another_kind_is_dropped():
    """ "department" is allowed for a program only."""
    extra = FakeRecords(
        [
            UniversityRecord(
                id=f"{kind}-1",
                kind=kind,
                name=f"A {kind}",
                description="Text.",
                institution="ITU",
                source_url=f"https://uni.example/{kind}",
                details={"new_field_of_the_agent": "value", "department": "Physics"},
            )
            for kind in ("program", "lab", "position")
        ],
        links={},
    )
    tools = ChatbotTools(opportunities=FakeOpportunities([]), records=extra, today=lambda: TODAY)
    details = {}
    for kind in ("program", "lab", "position"):
        result = await tools.call("get_university_record", {"id": f"{kind}-1"})
        details[kind] = result["results"][0]["details"]
    assert details == {"program": {"department": "Physics"}, "lab": {}, "position": {}}


# --- After the review of #59 (D-10.3-14 to D-10.3-19; FR-54, NFR-07) -------------------------

RECORD_ID = "550e8400-e29b-41d4-a716-446655440000"


def tools_with(items: list[Opportunity], university: list[UniversityRecord]) -> ChatbotTools:
    return ChatbotTools(
        opportunities=FakeOpportunities(items),
        records=FakeRecords(university, links={}),
        today=lambda: TODAY,
    )


def lab(record_id: str, **fields) -> UniversityRecord:
    values = {
        "name": "Python lab",
        "description": "Python research.",
        "institution": "ITU",
        "source_url": "https://uni.example/lab",
    }
    return UniversityRecord(id=record_id, kind="lab", **(values | fields))


async def test_the_institution_filter_takes_words_and_initials_and_names_the_known_names():
    """The model does not know our exact names, so "İTÜ" must find the record (FR-54)."""
    names = ["Istanbul Technical University", "Orta Doğu Teknik Üniversitesi", "ITU"]
    tools = tools_with(
        [
            Opportunity(id=f"o{i}", title="Python intern", description="Python.", institution=n)
            for i, n in enumerate(names)
        ],
        [lab(f"r{i}", institution=n) for i, n in enumerate(names)],
    )
    cases = [
        ("ITU", [0, 2]),  # the initials of a name, and the name itself
        ("İTÜ", [0, 2]),
        ("i.t.u.", [0, 2]),
        ("istanbul technical", [0]),  # all words of the filter are in the name
        ("University, Istanbul", [0]),
        (
            "Istanbul Technical University",
            [0, 2],
        ),  # "ITU" has the initials of the filter
        ("odtü", [1]),
        ("teknik üniversite", [1]),
    ]
    for institution, expected in cases:
        found = await tools.call("search_opportunities", {"institution": institution})
        assert ids(found) == [f"o{i}" for i in expected], institution
        found = await tools.call(
            "search_university_records", {"query": "python", "institution": institution}
        )
        assert ids(found) == [f"r{i}" for i in expected], institution

    # No institution matches: this is not "not in our data". The model gets the names.
    for name, arguments in [
        ("search_opportunities", {"institution": "Ankara University"}),
        (
            "search_opportunities",
            {"query": "python", "institution": "Istanbul Medical"},
        ),
        (
            "search_university_records",
            {"query": "python", "institution": "Ankara University"},
        ),
    ]:
        result = await tools.call(name, arguments)
        assert error_code(result) == "unknown_institution", arguments
        assert all(n in result["error"]["message"] for n in names)
        assert "Ankara" not in result["error"]["message"]  # the input is not repeated

    # The institution exists and nothing matches the keywords: the usual "not found".
    result = await tools.call("search_opportunities", {"query": "astronomy", "institution": "ITU"})
    assert result == {"found": False, "results": [], "sources": [], "total_matches": 0}


async def test_detail_descriptions_are_cut_and_summaries_keep_their_length():
    """A long text makes the prompt slow and gives more data than the answer needs."""
    long_text = "segmentation " * 400  # 5,200 characters
    tools = tools_with(
        [
            Opportunity(id="a", title="A", description=long_text, institution="ITU"),
            Opportunity(id="b", title="B", description=long_text, institution="ITU"),
        ],
        [lab("lab-1", description=long_text)],
    )
    details = [
        await tools.call("get_opportunity", {"id": "a"}),
        await tools.call("compare_opportunities", {"ids": ["a", "b"]}),
        await tools.call("get_university_record", {"id": "lab-1"}),
    ]
    for result in details:
        for item in result["results"]:
            assert item["description"] == long_text[:1500]
    summaries = [
        await tools.call("search_opportunities", {"query": "segmentation"}),
        await tools.call("search_university_records", {"query": "segmentation"}),
    ]
    for result in summaries:
        assert [item["summary"] for item in result["results"]] == [long_text[:300]] * len(
            result["results"]
        )


async def test_personal_data_inside_an_allowed_field_does_not_reach_a_result():
    """NFR-07: an owner or a university page can write contact data into a free text.

    The data here is synthetic. The texts lose e-mail addresses and phone numbers, a
    threshold keeps only the keys of its rule type, and a link must be an http(s) address.
    """
    tools = tools_with(
        [
            Opportunity(
                id=RECORD_ID,
                title="Vision assistant (ask ayse.yilmaz@mail.example)",
                description="PyTorch work. Call +90 212 555 01 01 or 0532 555 01 02, "
                "or write to mehmet.demir@mail.example.",
                institution="ITU, office@mail.example",
                deadline=date(2026, 12, 31),
                requirements=[
                    requirement(
                        "r1",
                        "skill",
                        skill="PyTorch (demir@mail.example)",
                        note="Demir",
                    ),
                    requirement("r2", "grade", min=3.0, scale=4.0, contact="0532 555 01 02"),
                    requirement("r3", "field_of_study", fields=["Physics", "a@mail.example"]),
                ],
            ),
            Opportunity(id="other", title="Other", description="PyTorch.", institution="ITU"),
        ],
        [
            lab(
                "lab-1",
                name="Vision lab (head: c@mail.example)",
                description="PyTorch research. Phone (0212) 555 01 03.",
                source_url="https://ayse:secret@uni.example/lab",
                details={"research_areas": ["vision", "d@mail.example", "+90 532 555 01 04"]},
            ),
            lab("lab-2", name="PyTorch lab", source_url="mailto:e@mail.example"),
            UniversityRecord(
                id="pos-1",
                kind="position",
                name="PyTorch assistant",
                description="PyTorch.",
                source_url="https://uni.example/positions/1?page=2",
                details={
                    "position_type": "RA, f@mail.example",
                    "application_deadline": "2026-12-20",
                },
            ),
        ],
    )
    calls = [
        ("search_opportunities", {"query": "pytorch"}),
        ("get_opportunity", {"id": RECORD_ID}),
        ("compare_opportunities", {"ids": [RECORD_ID, "other"]}),
        ("search_university_records", {"query": "pytorch vision"}),
        ("get_university_record", {"id": "lab-1"}),
        ("get_university_record", {"id": "lab-2"}),
        ("get_university_record", {"id": "pos-1"}),
    ]
    answers = {}
    for name, arguments in calls:
        answers[name, arguments.get("id")] = result = await tools.call(name, arguments)
        text = json.dumps(result)
        for personal in ("@mail.example", "555 01", "Demir", "secret", "contact"):
            assert personal not in text, (name, arguments, personal)

    # What the answer needs is still there, and ids, dates and numbers are not changed.
    detail = answers["get_opportunity", RECORD_ID]["results"][0]
    assert detail["id"] == RECORD_ID and detail["deadline"] == "2026-12-31"
    assert detail["description"].startswith("PyTorch work. Call [removed] or [removed], or")
    assert detail["requirements"] == [
        {
            "rule_type": "skill",
            "threshold": {"skill": "PyTorch ([removed])"},
            "must_have": True,
        },
        {
            "rule_type": "grade",
            "threshold": {"min": 3.0, "scale": 4.0},
            "must_have": True,
        },
        {
            "rule_type": "field_of_study",
            "threshold": {"fields": ["Physics", "[removed]"]},
            "must_have": True,
        },
    ]
    lab_1 = answers["get_university_record", "lab-1"]
    assert lab_1["results"][0]["details"] == {
        "research_areas": ["vision", "[removed]", "[removed]"]
    }
    assert lab_1["results"][0]["source_url"] is None and lab_1["sources"][0]["source_url"] is None
    assert answers["get_university_record", "lab-2"]["results"][0]["source_url"] is None
    position = answers["get_university_record", "pos-1"]["results"][0]
    assert position["source_url"] == "https://uni.example/positions/1?page=2"
    assert position["details"] == {
        "position_type": "RA, [removed]",
        "application_deadline": "2026-12-20",
    }


async def test_total_open_matches_is_not_the_page_size():
    items = [
        Opportunity(id=f"o{i}", title="Internship", description="Work.", institution="ITU")
        for i in range(25)
    ]
    tools = tools_with(items, [])
    result = await tools.call("search_opportunities", {"limit": 10})
    assert len(result["results"]) == 10
    assert result["total_matches"] == 25


async def test_named_internship_search_uses_both_stores_and_never_another_institution():
    tools = tools_with(
        [
            Opportunity(
                id="other",
                title="Internship",
                description="Other.",
                institution="Other University",
                deadline=date(2027, 6, 1),
            ),
        ],
        [
            UniversityRecord(
                id="target",
                kind="position",
                name="Research Internship",
                description="Work.",
                institution="Demo University",
                source_url="https://demo.test/position",
                details={
                    "application_deadline": "2027-04-15",
                    "position_type": "internship",
                    "contact_email": "private@example.test",
                },
            ),
            UniversityRecord(
                id="different",
                kind="position",
                name="Internship",
                description="Work.",
                institution="Other University",
                source_url="https://other.test/position",
                details={"application_deadline": "2027-03-01"},
            ),
        ],
    )
    result = await tools.named_internships("What is the internship deadline at Demo University?")
    assert result is not None
    assert result["total_matches"] == 1
    assert ids(result) == ["target"]
    assert result["results"][0]["details"]["application_deadline"] == "2027-04-15"
    assert "private@example.test" not in json.dumps(result)
    assert await tools.named_internships("What is an internship?") is None
    assert (
        await tools.named_internships("Compare internships at Demo University and Other University")
        is None
    )
    other = await tools.named_internships("Internships at Other University")
    assert other is not None and set(ids(other)) == {"other", "different"}
