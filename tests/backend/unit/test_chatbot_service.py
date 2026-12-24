"""WBS-10.3: the conversation flow of the chatbot (US-45, US-46, FR-53, FR-54, NFR-24).

Design Spec 4.5.3. The LLM is the fake LLM behind the real gateway, so the schema checks and the
retries run too. The tools are a fake with the interface of ChatbotTools (#59).
"""

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any

import pytest

from app.ai.errors import AIProviderError
from app.ai.llm import LLMGateway
from app.ai.testing import FakeLLM
from app.ai.tools import ToolCall, ToolStep
from app.ai.usage import Usage
from app.chatbot.service import (
    HISTORY_MESSAGES,
    MAX_QUESTIONS,
    ChatService,
    ChatUnavailable,
    ConversationNotFound,
    Outcome,
    Source,
)
from app.chatbot.store import InMemoryConversationStore, StoredMessage

STUDENT = "student-elif-42"
OTHER = "student-can-7"

LAB = {
    "type": "lab",
    "id": "r1",
    "title": "Robotics Lab",
    "source_url": "https://uni.test/r1",
}
FOUND = {
    "found": True,
    "results": [{"id": "r1", "name": "Robotics Lab"}],
    "sources": [LAB],
}
NOTHING = {"found": False, "results": [], "sources": []}


def answer(kind: str = "answer", text: str = "Robotics Lab works on robots.", ids=("lab:r1",)):
    return json.dumps(
        {"kind": kind, "language": "en", "text": text, "source_ids": list(ids)},
        ensure_ascii=False,
    )


NOT_IN_DATA = answer("not_in_data", "This is not in our data.", ids=[])


def search(query: str = "robotik robotics") -> list[tuple[str, str]]:
    return [("search_university_records", json.dumps({"query": query}))]


@dataclass(frozen=True)
class Spec:
    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass
class FakeTools:
    """The interface of ChatbotTools (#59): definitions and call(name, arguments)."""

    results: list[dict | Exception] = field(default_factory=lambda: [FOUND])
    calls: list[tuple[str, Any]] = field(default_factory=list)
    delay_s: float = 0
    on_call: Any = None  # a function run on each call, for example to turn the switch off
    definitions: list[Spec] = field(
        default_factory=lambda: [
            Spec("search_university_records", "Search records.", {"type": "object"})
        ]
    )

    async def call(self, name: str, arguments: Any) -> dict:
        self.calls.append((name, arguments))
        if self.on_call:
            self.on_call()
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        result = self.results.pop(0) if len(self.results) > 1 else self.results[0]
        if isinstance(result, Exception):
            raise result
        return result


class FakeSwitch:
    def __init__(self, on: bool = True) -> None:
        self.on = on
        self.asked: list[str] = []

    async def is_on(self, feature: str) -> bool:
        self.asked.append(feature)
        return self.on


class FakeAllowance:
    def __init__(self, runs_left: int = 10) -> None:
        self.runs_left = runs_left
        self.reserved: list[tuple[str, str, str]] = []
        self.settled: list[str] = []
        self.released: list[str] = []

    async def reserve(self, student_id: str, feature: str, key: str) -> str | None:
        if self.runs_left <= 0:
            return None
        self.runs_left -= 1
        self.reserved.append((student_id, feature, key))
        return f"reservation-{len(self.reserved)}"

    async def settle(self, reservation: str) -> None:
        self.settled.append(reservation)

    async def release(self, reservation: str) -> None:
        self.released.append(reservation)
        self.runs_left += 1


@dataclass
class World:
    service: ChatService
    llm: FakeLLM
    tools: FakeTools
    switch: FakeSwitch
    allowance: FakeAllowance
    store: InMemoryConversationStore


def world(answers: list, *, tools: FakeTools | None = None, **options) -> World:
    llm = FakeLLM(answers)
    tools = tools or FakeTools()
    switch = FakeSwitch(options.pop("switch_on", True))
    allowance = FakeAllowance(options.pop("runs_left", 10))
    store = InMemoryConversationStore()
    service = ChatService(
        gateway=options.pop("gateway", None) or LLMGateway(llm, timeout_s=5, max_retries=1),
        tools=tools,
        store=store,
        switch=switch,
        allowance=allowance,
        **options,
    )
    return World(service, llm, tools, switch, allowance, store)


async def ask(w: World, text: str = "Which labs work on robotics?", conversation=None, key="k1"):
    return await w.service.send(STUDENT, conversation, text, key)


def tool_messages(call: dict) -> list[dict]:
    return [m for m in call["messages"] if m["role"] == "tool"]


# ---- answers with sources (US-45, FR-53, NFR-24) ---------------------------------------------


async def test_an_answer_links_the_records_of_the_tool_results():
    w = world([search(), answer()])
    result = await ask(w)
    assert result.outcome is Outcome.OK
    assert result.kind == "answer"
    assert result.text == "Robotics Lab works on robots."
    assert result.sources == [Source("lab", "r1", "Robotics Lab", "https://uni.test/r1")]
    assert w.tools.calls == [("search_university_records", {"query": "robotik robotics"})]


async def test_an_invented_source_is_refused_and_the_model_answers_again():
    w = world([search(), answer(ids=["lab:r99"]), answer()])
    result = await ask(w)
    assert [s.id for s in result.sources] == ["r1"]
    assert len(w.llm.calls) == 3  # the gateway sent the invalid answer back once


async def test_an_answer_without_a_source_is_refused():
    w = world([search(), answer(ids=[]), answer()])
    result = await ask(w)
    assert result.kind == "answer" and result.sources


# ---- not in our data, clarifying question (US-46, FR-54) -------------------------------------


async def test_no_record_gives_not_in_our_data():
    w = world(
        [search(), NOT_IN_DATA],
        tools=FakeTools([NOTHING]),
    )
    result = await ask(w)
    assert result.kind == "not_in_data"
    assert result.sources == []


async def test_without_any_record_the_model_cannot_give_an_answer():
    w = world(
        [search(), answer(), NOT_IN_DATA],
        tools=FakeTools([NOTHING]),
    )
    result = await ask(w)
    assert result.kind == "not_in_data"


async def test_a_vague_question_gets_one_clarifying_question():
    w = world([answer("clarify", "Which field are you interested in?", ids=[])])
    result = await ask(w, "Is there something for me?")
    assert result.kind == "clarify"


async def test_no_second_clarifying_question_in_a_row():
    w = world(
        [
            answer("clarify", "Which field?", ids=[]),
            search(),
            answer("clarify", "Which city?", ids=[]),
            answer(),
        ]
    )
    first = await ask(w, "Is there something for me?")
    second = await ask(w, "Something with robots", conversation=first.conversation_id, key="k2")
    assert second.kind == "answer"


async def test_no_second_clarifying_question_even_after_a_failed_turn():
    # #93 review: the rule looks at the last answer, not at the last message.
    w = world(
        [
            answer("clarify", "Which field?", ids=[]),
            AIProviderError("503", retryable=False),
            answer("clarify", "Which city?", ids=[]),
            search(),
            answer(),
        ]
    )
    first = await ask(w, "Is there something for me?")
    with pytest.raises(ChatUnavailable):
        await ask(w, "Robots", conversation=first.conversation_id, key="k2")
    third = await ask(w, "Something with robots", conversation=first.conversation_id, key="k3")
    assert third.kind == "answer"


# ---- numbers in the answer (#93 review, FR-53, NFR-24) -----------------------------------------
# A valid source id does not make the text true. A number (places, years, dates, fees) must be in
# the tool results of the turn, the question or the history. This catches invented numbers only,
# not every invented claim.

DEADLINE = {
    "found": True,
    "results": [{"id": "r1", "name": "Robotics Lab", "deadline": "2026-12-31", "places": 3}],
    "sources": [LAB],
}


async def test_a_number_that_is_not_in_the_data_is_refused():
    invented = answer(text="Robotics Lab offers 10 funded PhD places.")
    w = world([search(), invented, answer()])
    result = await ask(w)
    assert result.text == "Robotics Lab works on robots."
    feedback = w.llm.calls[2]["messages"][-1]["content"]
    assert "number" in feedback and "10" not in feedback


async def test_numbers_from_the_tool_results_are_accepted():
    text = "Robotics Lab has 3 places; apply by 31 December 2026."
    w = world([search(), answer(text=text)], tools=FakeTools([DEADLINE]))
    result = await ask(w)
    assert result.text == text
    assert len(w.llm.calls) == 2


async def test_numbers_from_the_question_are_accepted():
    w = world([NOT_IN_DATA.replace("This is", "Year 2031 is")])
    result = await ask(w, "Is there a call in 2031?")
    assert result.kind == "not_in_data"
    assert len(w.llm.calls) == 1


# ---- the tool loop (findings of the manual check with the local model) -----------------------


async def test_a_repeated_tool_call_is_not_run_again():
    w = world([search("NLP"), search("NLP"), answer()])
    await ask(w)
    assert len(w.tools.calls) == 1
    second_result = tool_messages(w.llm.calls[2])[-1]["content"]
    assert "already" in second_result


async def test_the_last_round_offers_no_tools_so_the_model_must_answer():
    w = world([search("a"), search("b"), answer()])
    await ask(w)
    assert [len(call["tools"]) for call in w.llm.calls] == [1, 1, 0]


async def test_a_tool_call_in_the_answer_only_step_runs_no_tool():
    # #93 review: the last step offers no tools; a call there must not reach the stores.
    w = world([search("a"), search("b"), search("c"), search("d")])
    with pytest.raises(ChatUnavailable):
        await ask(w)
    assert [args["query"] for _, args in w.tools.calls] == ["a", "b"]
    assert w.allowance.released == ["reservation-1"]


class LooseGateway:
    """A gateway that returns any tool call, to test the check of the service itself."""

    timeout_s = 5

    def __init__(self, name: str) -> None:
        self.name = name

    async def call_with_tools(self, messages, tools, schema, *, feature, before_attempt):
        await before_attempt()
        usage = Usage(feature, "llm", "fake", 0, 0, 1, 0.0, True)
        return ToolStep(None, [ToolCall("c1", self.name, {}, "{}")], usage)


async def test_the_service_runs_only_the_tools_it_offered():
    w = world([], gateway=LooseGateway("delete_records"))
    with pytest.raises(ChatUnavailable):
        await ask(w)
    assert w.tools.calls == []


async def test_the_system_prompt_asks_for_keywords_in_turkish_and_english():
    w = world([NOT_IN_DATA])
    await ask(w)
    system = w.llm.calls[0]["messages"][0]
    assert system["role"] == "system"
    assert "Turkish and English" in system["content"]


# ---- switch and AI runs (FR-15, FR-59) ---------------------------------------------------------


async def test_switch_off_makes_no_ai_call():
    w = world([], switch_on=False)
    result = await ask(w)
    assert result.outcome is Outcome.SWITCH_OFF
    assert w.switch.asked == ["chatbot"]
    assert w.llm.calls == [] and w.allowance.reserved == []


async def test_switching_off_during_a_turn_stops_the_next_ai_call():
    # #93 review: each step checks the switch before a new request to the model (FR-15).
    tools = FakeTools()
    w = world([search(), answer()], tools=tools)
    tools.on_call = lambda: setattr(w.switch, "on", False)
    result = await ask(w)
    assert result.outcome is Outcome.SWITCH_OFF
    assert result.conversation_id
    assert len(w.llm.calls) == 1
    assert w.allowance.released == ["reservation-1"]


async def test_switching_off_before_first_dispatch_makes_no_provider_call():
    w = world([NOT_IN_DATA])
    append = w.store.append

    async def save_question(conversation_id, message):
        await append(conversation_id, message)
        w.switch.on = False

    w.store.append = save_question
    assert (await ask(w)).outcome is Outcome.SWITCH_OFF
    assert not w.llm.calls
    assert w.allowance.released == ["reservation-1"]


async def test_switching_off_after_provider_error_stops_tool_gateway_retry():
    w = world([AIProviderError("retryable", retryable=True), NOT_IN_DATA])
    complete = w.llm.complete_with_tools

    async def disable_then_error(messages, tools, schema):
        w.switch.on = False
        return await complete(messages, tools, schema)

    w.llm.complete_with_tools = disable_then_error
    assert (await ask(w)).outcome is Outcome.SWITCH_OFF
    assert len(w.llm.calls) == 1
    assert w.allowance.released == ["reservation-1"]


async def test_a_new_conversation_uses_one_run_and_a_follow_up_uses_none():
    w = world([search(), answer(), search(), answer()])
    first = await ask(w)
    await ask(w, "And the next one?", conversation=first.conversation_id, key="k2")
    assert w.allowance.reserved == [(STUDENT, "chatbot", "k1")]
    assert w.allowance.settled == ["reservation-1"]


async def test_a_failed_first_turn_counts_the_run_on_the_next_answer():
    # Furkan's finding on #93: after a failed first turn the conversation had no counted run.
    w = world(
        [
            AIProviderError("503", retryable=False),
            search(),
            answer(),
            search(),
            answer(),
        ]
    )
    with pytest.raises(ChatUnavailable) as err:
        await ask(w)
    conversation = err.value.conversation_id
    await ask(w, "Which labs work on robotics?", conversation=conversation, key="k2")
    await ask(w, "And the next one?", conversation=conversation, key="k3")
    assert w.allowance.reserved == [
        (STUDENT, "chatbot", "k1"),
        (STUDENT, "chatbot", "k2"),
    ]
    assert w.allowance.released == ["reservation-1"]
    assert w.allowance.settled == ["reservation-2"]


async def test_a_conversation_without_a_counted_run_needs_a_run_left():
    w = world([AIProviderError("503", retryable=False)], runs_left=1)
    with pytest.raises(ChatUnavailable) as err:
        await ask(w)
    w.allowance.runs_left = 0  # the student used the run elsewhere in the meantime
    result = await ask(w, "Again", conversation=err.value.conversation_id, key="k2")
    assert result.outcome is Outcome.LIMIT_REACHED
    assert result.conversation_id == err.value.conversation_id
    assert len(w.llm.calls) == 1


async def test_limit_reached_starts_no_conversation():
    w = world([], runs_left=0)
    result = await ask(w)
    assert result.outcome is Outcome.LIMIT_REACHED
    assert result.conversation_id is None
    assert w.llm.calls == []


async def test_a_conversation_takes_at_most_the_question_limit():
    w = world([NOT_IN_DATA] * MAX_QUESTIONS)
    first = await ask(w)
    for n in range(MAX_QUESTIONS - 1):
        await ask(w, f"Question {n}", conversation=first.conversation_id, key=f"k{n + 2}")
    result = await ask(w, "One more", conversation=first.conversation_id, key="last")
    assert result.outcome is Outcome.CONVERSATION_FULL


# ---- failures (FR-54, UC-15 E1, R5) ------------------------------------------------------------


async def test_an_ai_failure_keeps_the_question_and_releases_the_run():
    w = world([AIProviderError("401", retryable=False)])
    with pytest.raises(ChatUnavailable) as err:
        await ask(w)
    conversation = err.value.conversation_id
    stored = await w.store.messages(conversation, last=HISTORY_MESSAGES)
    assert stored == [StoredMessage("user", "Which labs work on robotics?")]
    assert w.allowance.released == ["reservation-1"]
    assert w.allowance.settled == []


async def test_a_failing_tool_store_is_an_error_not_not_in_our_data():
    w = world([search()], tools=FakeTools([RuntimeError("database down")]))
    with pytest.raises(ChatUnavailable):
        await ask(w)
    assert w.allowance.released == ["reservation-1"]


async def test_one_time_limit_covers_the_whole_turn():
    # #93 review: the gateway limit is per step; the turn, with its tools, has its own limit.
    w = world([search(), answer()], tools=FakeTools(delay_s=1.0), turn_timeout_s=0.05)
    with pytest.raises(ChatUnavailable):
        await ask(w)
    assert w.allowance.released == ["reservation-1"]


def test_the_default_turn_limit_follows_the_gateway_limit():
    w = world([])
    assert w.service.turn_timeout_s > 3 * w.service.gateway.timeout_s


async def test_try_again_does_not_save_the_question_twice():
    # #95 review: the failed question is saved; sending it again answers it, without a copy.
    w = world([AIProviderError("503", retryable=False), search(), answer()])
    with pytest.raises(ChatUnavailable) as err:
        await ask(w)
    conversation = err.value.conversation_id
    result = await ask(w, conversation=conversation, key="k2")
    assert result.outcome is Outcome.OK
    stored = await w.store.messages(conversation, last=HISTORY_MESSAGES)
    assert [m.role for m in stored] == ["user", "assistant"]
    questions = [m for m in w.llm.calls[-1]["messages"] if m["role"] == "user"]
    assert len(questions) == 1


async def test_a_started_conversation_gets_its_first_question():
    w = world([search(), answer()])
    conversation = await w.service.start(STUDENT)
    assert await w.store.messages(conversation, last=HISTORY_MESSAGES) == []
    result = await ask(w, conversation=conversation)
    assert result.conversation_id == conversation
    assert w.allowance.reserved == [(STUDENT, "chatbot", "k1")]
    assert w.allowance.settled == ["reservation-1"]


async def test_the_conversation_stays_after_a_failure():
    w = world(
        [
            search(),
            answer(),
            AIProviderError("503", retryable=False),
            search(),
            answer(),
        ]
    )
    first = await ask(w)
    with pytest.raises(ChatUnavailable):
        await ask(w, "And the next one?", conversation=first.conversation_id, key="k2")
    again = await ask(w, "And the next one?", conversation=first.conversation_id, key="k3")
    assert again.outcome is Outcome.OK


# ---- conversations and the prompt (NFR-07, NFR-11) ---------------------------------------------


async def test_another_students_conversation_is_not_found():
    w = world([search(), answer()])
    first = await ask(w)
    with pytest.raises(ConversationNotFound):
        await w.service.send(OTHER, first.conversation_id, "Hello", "k9")


async def test_only_the_last_messages_go_to_the_model():
    w = world([NOT_IN_DATA] * 6)
    first = await ask(w)
    for n in range(5):
        await ask(w, f"Question {n}", conversation=first.conversation_id, key=f"k{n + 2}")
    last_call = w.llm.calls[-1]["messages"]
    history = [m for m in last_call if m["role"] in ("user", "assistant")]
    assert len(history) == HISTORY_MESSAGES + 1  # the history and the new question


async def test_the_prompt_has_no_student_data():
    w = world([search(), answer()])
    await ask(w)
    sent = json.dumps([call["messages"] for call in w.llm.calls])
    assert STUDENT not in sent


async def test_the_answer_and_its_sources_are_stored():
    w = world([search(), answer()])
    result = await ask(w)
    stored = await w.store.messages(result.conversation_id, last=HISTORY_MESSAGES)
    assert stored[-1].role == "assistant"
    assert stored[-1].kind == "answer"
    assert stored[-1].sources == [Source("lab", "r1", "Robotics Lab", "https://uni.test/r1")]


async def test_tool_results_go_to_the_model_without_links():
    # The model names sources by type and id; the app keeps the links (#93 review, #79).
    w = world([search(), answer()])
    result = await ask(w)
    sent = tool_messages(w.llm.calls[1])[0]["content"]
    assert "source_url" not in sent and "https://" not in sent
    assert "lab" in sent and "r1" in sent
    assert result.sources[0].source_url == "https://uni.test/r1"


async def test_contact_data_of_the_student_does_not_reach_the_model():
    w = world([NOT_IN_DATA, NOT_IN_DATA])
    question = "Mail me at elif.k@itu.edu.tr or call 0532 123 45 67"
    first = await ask(w, question)
    await ask(w, "Any news?", conversation=first.conversation_id, key="k2")
    sent = json.dumps([call["messages"] for call in w.llm.calls], ensure_ascii=False)
    assert "elif.k@itu.edu.tr" not in sent and "0532 123 45 67" not in sent
    assert "[removed]" in sent
    stored = await w.store.messages(first.conversation_id, last=HISTORY_MESSAGES)
    assert stored[0].text == question  # the conversation keeps what the student wrote


# ---- history (GET /chat/conversations/{id}) ----------------------------------------------------


async def test_the_history_has_all_messages_of_the_conversation():
    w = world([NOT_IN_DATA] * 8)
    first = await ask(w)
    for n in range(7):
        await ask(w, f"Question {n}", conversation=first.conversation_id, key=f"k{n + 2}")
    history = await w.service.history(STUDENT, first.conversation_id)
    assert len(history) == 16  # not only the last messages that go to the model
    assert history[0] == StoredMessage("user", "Which labs work on robotics?")


async def test_the_history_of_another_student_is_not_found():
    w = world([NOT_IN_DATA])
    first = await ask(w)
    with pytest.raises(ConversationNotFound):
        await w.service.history(OTHER, first.conversation_id)


async def test_followup_refreshes_the_exact_previous_record():
    opportunity = {
        "type": "opportunity",
        "id": "o1",
        "title": "Internship",
        "source_url": None,
    }
    summary = {"found": True, "results": [{"id": "o1"}], "sources": [opportunity]}
    detail = {
        "found": True,
        "results": [{"id": "o1", "requirements": [{"threshold": {"skill": "Python"}}]}],
        "sources": [opportunity],
    }
    tools = FakeTools([summary, detail])
    tools.definitions.append(Spec("get_opportunity", "Get exact record.", {"type": "object"}))
    w = world(
        [
            search(),
            answer(ids=["opportunity:o1"]),
            answer(text="Python is required.", ids=["opportunity:o1"]),
        ],
        tools=tools,
    )
    first = await ask(w)
    second = await ask(w, "What is the required language?", conversation=first.conversation_id)
    assert second.text == "Python is required."
    assert tools.calls[-1] == ("get_opportunity", {"id": "o1"})
    assert "Python" in w.llm.calls[-1]["messages"][-1]["content"]


async def test_refuses_a_number_from_a_different_cited_record():
    other = {**LAB, "id": "r2", "title": "Other lab"}
    both = {
        "found": True,
        "results": [
            {"id": "r1", "deadline": "2026-12-31"},
            {"id": "r2", "deadline": "2027-01-15"},
        ],
        "sources": [LAB, other],
    }
    w = world(
        [
            search(),
            answer(text="Apply by 15 January 2027."),
            answer(text="Apply by 31 December 2026."),
        ],
        tools=FakeTools([both]),
    )
    assert (await ask(w)).text == "Apply by 31 December 2026."


async def test_english_question_rejects_turkish_reply():
    turkish = json.dumps(
        {
            "kind": "answer",
            "language": "tr",
            "text": "Bu laboratuvar robotik için.",
            "source_ids": ["lab:r1"],
        }
    )
    w = world([search(), turkish, answer()])
    assert (await ask(w, "Which labs work on robotics?")).language == "en"
    assert len(w.llm.calls) == 3


async def test_turkish_question_rejects_english_reply():
    turkish = json.dumps(
        {
            "kind": "answer",
            "language": "tr",
            "text": "Bu laboratuvar robotik için.",
            "source_ids": ["lab:r1"],
        }
    )
    w = world([search(), answer(), turkish])
    assert (await ask(w, "Hangi laboratuvar robotik için uygun?")).language == "tr"


@pytest.mark.parametrize(
    ("question", "reply"),
    [
        (
            "Which notices close before 2028?",
            "NLP intern closes before 2028, on 29 January 2027.",
        ),
        (
            "Which notices are open?",
            "There are 2 open notices: NLP intern and CV intern.",
        ),
        ("Which notices are open?", "1. NLP intern 2. CV intern"),
        (
            "I am a 3rd year student; which notice fits?",
            "As a 3rd year student, NLP intern fits you.",
        ),
    ],
)
async def test_valid_question_numbers_counts_and_numbered_lists_are_not_refused(question, reply):
    both = {
        "found": True,
        "results": [
            {"id": "r1", "deadline": "2027-01-29"},
            {"id": "r2", "deadline": "2027-05-15"},
        ],
        "sources": [LAB, {**LAB, "id": "r2"}],
    }
    w = world(
        [search(), answer(text=reply, ids=["lab:r1", "lab:r2"])],
        tools=FakeTools([both]),
    )
    assert (await ask(w, question)).text == reply
    assert len(w.llm.calls) == 2


async def test_exact_total_count_uses_search_metadata_not_page_length():
    source = {**LAB, "type": "opportunity"}
    tools = FakeTools(
        [
            {
                "found": True,
                "results": [{"id": "r1"}],
                "sources": [source],
                "total_matches": 25,
            }
        ]
    )
    tools.definitions.append(Spec("search_opportunities", "Search notices.", {"type": "object"}))
    w = world([], tools=tools)
    result = await ask(w, "Kaç açık ilan var?")
    assert result.text == "25 açık ilan var. Örnek ilan aşağıdadır."
    assert result.language == "tr"
    assert tools.calls == [("search_opportunities", {"limit": 1})]
    assert not w.llm.calls


async def test_named_internship_deadline_is_read_from_the_exact_imported_record():
    source = {**LAB, "type": "position", "title": "Demo internship"}

    async def lookup(question):
        assert "Demo University" in question
        return {
            "found": True,
            "results": [
                {
                    "id": "r1",
                    "kind": "position",
                    "details": {"application_deadline": "2027-04-15"},
                }
            ],
            "sources": [source],
            "total_matches": 1,
            "simple_deadline": True,
        }

    w = world([], named_internships=lookup)
    result = await ask(w, "What is the internship deadline at Demo University?")
    assert result.text == "Demo internship: application deadline 2027-04-15."
    assert result.sources[0].type == "position"
    assert not w.llm.calls


async def test_turkish_deadline_followup_reads_refreshed_record_not_previous_answer():
    source = {**LAB, "type": "opportunity"}
    summary = {
        "found": True,
        "results": [{"id": "r1", "deadline": "2027-03-01"}],
        "sources": [source],
    }
    detail = {
        "found": True,
        "results": [{"id": "r1", "deadline": "2027-04-15"}],
        "sources": [source],
    }
    tools = FakeTools([summary, detail])
    tools.definitions.append(Spec("get_opportunity", "Get exact record.", {"type": "object"}))
    w = world(
        [search(), answer(text="Apply by 1 March 2027.", ids=["opportunity:r1"])],
        tools=tools,
    )
    first = await ask(w)
    second = await ask(w, "Son başvuru tarihi nedir?", conversation=first.conversation_id, key="k2")
    assert second.text == "Son başvuru tarihi: 2027-04-15."
    assert second.language == "tr"
    assert tools.calls[-1] == ("get_opportunity", {"id": "r1"})
    assert len(w.llm.calls) == 2


async def test_turkish_explicit_language_followup_refreshes_exact_record():
    source = {**LAB, "type": "opportunity"}
    summary = {"found": True, "results": [{"id": "r1"}], "sources": [source]}
    detail = {
        "found": True,
        "results": [{"id": "r1", "requirements": [{"threshold": {"skill": "Python"}}]}],
        "sources": [source],
    }
    tools = FakeTools([summary, detail])
    tools.definitions.append(Spec("get_opportunity", "Get exact record.", {"type": "object"}))
    turkish = json.dumps(
        {
            "kind": "answer",
            "language": "tr",
            "text": "Python zorunlu.",
            "source_ids": ["opportunity:r1"],
        }
    )
    w = world([search(), answer(ids=["opportunity:r1"]), turkish], tools=tools)
    first = await ask(w)
    second = await ask(
        w,
        "Peki o ilanda hangi programlama dili zorunlu?",
        conversation=first.conversation_id,
        key="k2",
    )
    assert second.text == "Python zorunlu."
    assert tools.calls[-1] == ("get_opportunity", {"id": "r1"})
    assert not w.llm.calls[-1]["tools"]
