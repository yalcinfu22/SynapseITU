"""WBS-10.3: the conversation flow of the chatbot (US-45, US-46, FR-53, FR-54, NFR-24).

Design Spec 4.5.3. The LLM is the fake LLM behind the real gateway, so the schema checks and the
retries run too. The tools are a fake with the interface of ChatbotTools (#59).
"""

import json
from dataclasses import dataclass, field
from typing import Any

import pytest

from app.ai.errors import AIProviderError
from app.ai.llm import LLMGateway
from app.ai.testing import FakeLLM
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

LAB = {"type": "lab", "id": "r1", "title": "Robotics Lab", "source_url": "https://uni.test/r1"}
FOUND = {"found": True, "results": [{"id": "r1", "name": "Robotics Lab"}], "sources": [LAB]}
NOTHING = {"found": False, "results": [], "sources": []}


def answer(kind: str = "answer", text: str = "Robotics Lab works on robots.", ids=("lab:r1",)):
    return json.dumps(
        {"kind": kind, "language": "en", "text": text, "source_ids": list(ids)}, ensure_ascii=False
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
    definitions: list[Spec] = field(
        default_factory=lambda: [
            Spec("search_university_records", "Search records.", {"type": "object"})
        ]
    )

    async def call(self, name: str, arguments: Any) -> dict:
        self.calls.append((name, arguments))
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
        gateway=LLMGateway(llm, timeout_s=5, max_retries=1),
        tools=tools,
        store=store,
        switch=switch,
        allowance=allowance,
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


async def test_a_new_conversation_uses_one_run_and_a_follow_up_uses_none():
    w = world([search(), answer(), search(), answer()])
    first = await ask(w)
    await ask(w, "And the next one?", conversation=first.conversation_id, key="k2")
    assert w.allowance.reserved == [(STUDENT, "chatbot", "k1")]
    assert w.allowance.settled == ["reservation-1"]


async def test_a_failed_first_turn_counts_the_run_on_the_next_answer():
    # Furkan's finding on #93: after a failed first turn the conversation had no counted run.
    w = world([AIProviderError("503", retryable=False), search(), answer(), search(), answer()])
    with pytest.raises(ChatUnavailable) as err:
        await ask(w)
    conversation = err.value.conversation_id
    await ask(w, "Which labs work on robotics?", conversation=conversation, key="k2")
    await ask(w, "And the next one?", conversation=conversation, key="k3")
    assert w.allowance.reserved == [(STUDENT, "chatbot", "k1"), (STUDENT, "chatbot", "k2")]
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


async def test_the_conversation_stays_after_a_failure():
    w = world([search(), answer(), AIProviderError("503", retryable=False), search(), answer()])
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
