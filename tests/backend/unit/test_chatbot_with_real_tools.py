"""WBS-10.3: the conversation flow with the real chatbot tools (FR-53, FR-54, NFR-07, NFR-24).

``ChatService`` (#93, #95) and ``ChatbotTools`` (#59) have their own tests with a fake of the
other side. These tests join the two: the real service, the real gateway and the real tools.
Only the model is a fake (scripted answers), and the stores of the tools are fakes for the
data of other owners (opportunities 5.1, university records 13.2). All data is synthetic.
"""

import json
from datetime import date

import pytest

from app.ai.llm import LLMGateway
from app.ai.testing import FakeLLM
from app.chatbot.service import ChatService, ChatUnavailable, Outcome
from app.chatbot.store import InMemoryConversationStore
from app.chatbot_tools.ports import UniversityRecord
from app.chatbot_tools.tools import ChatbotTools
from app.eligibility.models import Opportunity

STUDENT = "student-elif-42"
TODAY = date(2026, 12, 16)
TOPICS = ["data pipelines", "web backend", "machine learning", "computer vision", "automation"]


def opportunities() -> list[Opportunity]:
    interns = [
        Opportunity(
            id=f"py{n}",
            title=f"Python internship in {topic}",
            description=f"Internship with Python for {topic}.",
            institution="ITU",
            deadline=date(2027, 1, 10 + n),
        )
        for n, topic in enumerate(TOPICS, start=1)
    ]
    contact = Opportunity(
        id="py6",
        title="Python internship in bioinformatics (ask ayse.yilmaz@mail.example)",
        description="Python for genome data. Call +90 212 555 01 01 or write to "
        "mehmet.demir@mail.example.",
        institution="ITU, office@mail.example",
        deadline=date(2027, 1, 16),
    )
    # Open by its status, but the deadline is over: the tools must not offer it.
    late = Opportunity(
        id="late",
        title="Python internship of last term",
        description="Python.",
        institution="ITU",
        deadline=date(2026, 12, 1),
    )
    return [*interns, contact, late]


LAB = UniversityRecord(
    id="lab-vision",
    kind="lab",
    name="Vision Lab",
    description="Research on medical image analysis.",
    institution="ITU",
    source_url="https://uni.example/labs/vision",
)


class Opportunities:
    """Opportunities (WBS-5.1). It counts its reads."""

    def __init__(self, items: list[Opportunity], broken: bool = False) -> None:
        self.items = items
        self.broken = broken
        self.reads = 0

    async def open_opportunities(self) -> list[Opportunity]:
        self.reads += 1
        if self.broken:
            raise RuntimeError("database is down")
        return [o for o in self.items if o.status == "open"]

    async def opportunity(self, opportunity_id: str) -> Opportunity | None:
        return next((o for o in await self.open_opportunities() if o.id == opportunity_id), None)


class Records:
    """University records (WBS-13.2)."""

    async def active(self, kind: str | None = None) -> list[UniversityRecord]:
        return [LAB] if kind in (None, "lab") else []

    async def get(self, record_id: str) -> UniversityRecord | None:
        return LAB if record_id == LAB.id else None

    async def links(self, record_id: str) -> list:
        return []


class Switch:
    async def is_on(self, feature: str) -> bool:
        return True


class Allowance:
    def __init__(self) -> None:
        self.settled: list[str] = []
        self.released: list[str] = []

    async def reserve(self, student_id: str, feature: str, key: str) -> str | None:
        return "reservation-1"

    async def settle(self, reservation: str) -> None:
        self.settled.append(reservation)

    async def release(self, reservation: str) -> None:
        self.released.append(reservation)


class World:
    def __init__(self, answers: list, *, broken_store: bool = False) -> None:
        self.llm = FakeLLM(answers)
        self.opportunities = Opportunities(opportunities(), broken_store)
        self.tools = ChatbotTools(self.opportunities, Records(), today=lambda: TODAY)
        self.allowance = Allowance()
        self.service = ChatService(
            gateway=LLMGateway(self.llm, timeout_s=5, max_retries=1),
            tools=self.tools,
            store=InMemoryConversationStore(),
            switch=Switch(),
            allowance=self.allowance,
        )

    async def ask(self, text: str = "List the open Python internships."):
        return await self.service.send(STUDENT, None, text, "key-1")

    def tool_results(self, step: int) -> list[dict]:
        """The tool results that the model got before its answer number ``step`` (from 1)."""
        messages = self.llm.calls[step - 1]["messages"]
        return [json.loads(m["content"]) for m in messages if m["role"] == "tool"]

    def sent_to_the_model(self) -> str:
        return json.dumps([call["messages"] for call in self.llm.calls], ensure_ascii=False)


def call(name: str, **arguments) -> list[tuple[str, str]]:
    return [(name, json.dumps(arguments))]


def answer(kind: str, text: str, ids: list[str]) -> str:
    return json.dumps({"kind": kind, "language": "en", "text": text, "source_ids": ids})


NOT_IN_DATA = answer("not_in_data", "This is not in our data.", [])


async def test_the_model_gets_the_five_real_tools_as_function_definitions():
    w = World([NOT_IN_DATA])
    await w.ask("Hello")

    offered = {tool.name: tool for tool in w.llm.calls[0]["tools"]}
    assert set(offered) == {
        "search_opportunities",
        "get_opportunity",
        "compare_opportunities",
        "search_university_records",
        "get_university_record",
    }
    for tool in offered.values():
        assert tool.description and tool.input_schema["type"] == "object"
        assert tool.input_schema["additionalProperties"] is False


async def test_a_list_question_is_answered_from_one_search_with_no_second_tool_call():
    # The search result has the title, the institution and the deadline of each opportunity,
    # so the answer needs no get_opportunity call (the chat allows 5 tool calls in a step).
    ids = [f"opportunity:py{n}" for n in range(1, 7)]
    text = "; ".join(
        f"Python internship in {topic} (ITU, deadline 2027-01-{10 + n})"
        for n, topic in enumerate(TOPICS, start=1)
    )
    w = World([call("search_opportunities", query="python", limit=10), answer("answer", text, ids)])

    result = await w.ask()

    assert result.outcome is Outcome.OK and result.kind == "answer"
    assert [s.id for s in result.sources] == [f"py{n}" for n in range(1, 7)]
    assert len(w.llm.calls) == 2 and w.opportunities.reads == 1
    [search] = w.tool_results(step=2)
    # Six of the seven: the one with a deadline in the past is not offered.
    assert search["found"] is True and len(search["results"]) == 6
    assert "late" not in {item["id"] for item in search["results"]}
    for item in search["results"]:
        assert set(item) == {"id", "title", "institution", "deadline", "summary"}
        assert item["title"] and item["institution"] and item["deadline"]


async def test_no_contact_data_no_link_and_no_user_id_goes_to_the_model():
    # NFR-07: a free text of an owner can have contact data; the student's question too.
    w = World(
        [
            call("search_opportunities", query="bioinformatics")
            + call("search_university_records", query="vision"),
            answer("answer", "Vision Lab works on image analysis.", ["lab:lab-vision"]),
        ]
    )

    result = await w.ask("Which lab fits me? Write to elif@mail.example or 0532 555 01 02.")

    sent = w.sent_to_the_model()
    for secret in ("mail.example", "555 01", "uni.example", "source_url", STUDENT):
        assert secret not in sent, secret
    opportunity, lab = w.tool_results(step=2)
    assert opportunity["results"][0]["title"].startswith("Python internship in bioinformatics")
    # The page still gets the link of the source: the application keeps it (NFR-24).
    assert [(s.type, s.id, s.source_url) for s in result.sources] == [
        ("lab", LAB.id, LAB.source_url)
    ]
    assert lab["results"][0]["name"] == "Vision Lab"


async def test_a_tool_that_does_not_exist_runs_nothing_and_the_model_gets_the_tool_names():
    w = World([call("delete_everything"), call("delete_everything")])

    with pytest.raises(ChatUnavailable):
        await w.ask()

    assert w.opportunities.reads == 0  # no tool ran, so no store was read
    feedback = w.llm.calls[1]["messages"][-1]["content"]
    assert "search_opportunities" in feedback and "delete_everything" not in feedback
    assert w.allowance.settled == [] and w.allowance.released == ["reservation-1"]


async def test_wrong_arguments_come_back_as_data_and_the_model_can_correct_the_call():
    # D-10.3-08: a wrong call is data for the model, not an error of the turn.
    w = World(
        [
            call("search_opportunities", query="python", limit=50),
            call("search_opportunities", query="python", limit=5),
            answer("answer", "Python internship in data pipelines (ITU).", ["opportunity:py1"]),
        ]
    )

    result = await w.ask()

    wrong, right = w.tool_results(step=3)
    assert wrong["found"] is False and wrong["error"]["code"] == "invalid_arguments"
    assert right["found"] is True and len(right["results"]) == 5
    assert result.outcome is Outcome.OK and [s.id for s in result.sources] == ["py1"]


async def test_no_match_gives_not_in_data_and_an_answer_with_no_source_is_refused():
    # FR-54: found=false gives no source, so the answer schema has no kind "answer".
    w = World(
        [
            call("search_opportunities", query="quantum"),
            answer("answer", "There is a quantum internship.", []),
            NOT_IN_DATA,
        ]
    )

    result = await w.ask("Is there a quantum internship?")

    [search] = w.tool_results(step=2)
    assert search == {"found": False, "results": [], "sources": [], "total_matches": 0}
    assert result.outcome is Outcome.OK and result.kind == "not_in_data"
    assert result.sources == [] and len(w.llm.calls) == 3


async def test_a_failing_store_of_the_tools_is_unavailable_and_never_not_in_data():
    # R5: a failure never looks like "no data".
    w = World([call("search_opportunities", query="python"), NOT_IN_DATA], broken_store=True)

    with pytest.raises(ChatUnavailable):
        await w.ask()

    assert len(w.llm.calls) == 1  # the model does not get an empty result to answer from
    assert w.allowance.settled == [] and w.allowance.released == ["reservation-1"]
