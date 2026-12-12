"""Chat with the chatbot in the terminal, with sample data and the local model (WBS-10.3, #91).

A development tool, not part of the app: the app never wires the sample data (R3). The flow is
the real ``ChatService`` with the real gateway; only the data, the switch and the AI limit are
stand-ins. The sample tools have the interface of ``ChatbotTools`` (#59), so they can be swapped
when #59 is in ``dev``.

Run from backend/, with ``ollama serve`` running:

    PYTHONPATH=. LLM_TIMEOUT_SECONDS=180 uv run --locked python spikes/chat_demo.py
    PYTHONPATH=. LLM_TIMEOUT_SECONDS=180 uv run --locked python spikes/chat_demo.py "a question"

A laptop without a GPU needs the longer timeout. The records below are made up.
"""

import asyncio
import sys
import time
from dataclasses import dataclass
from typing import Any

from app.ai import build_llm_gateway
from app.ai.usage import Usage
from app.chatbot.service import ChatService, ChatUnavailable, Outcome
from app.chatbot.store import InMemoryConversationStore
from app.text import tokenize

RECORDS = [
    ("lab", "r1", "Robotics and Autonomy Lab", "Mobile robots, drones and robot learning."),
    ("lab", "r2", "Computer Vision Lab", "Medical image segmentation and görüntü işleme."),
    ("lab", "r3", "Turkish NLP Group", "Language models and doğal dil işleme for Turkish."),
    ("program", "p1", "MSc in Computer Engineering", "Thesis master's program in English."),
]
OPPORTUNITIES = [
    ("o1", "Drone navigation internship", "Summer internship on drone path planning. 3 places."),
    (
        "o2",
        "Research assistant in medical imaging",
        "Segmentation of MR images with PyTorch. 2 places, deadline 2027-03-15.",
    ),
]


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_schema: dict[str, Any]


QUERY = {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}
NOT_FOUND = 'found=false: nothing matches. Answer "not in our data".'


def _matches(query: str, text: str) -> bool:
    return bool(set(tokenize(query)) & set(tokenize(text)))


class SampleTools:
    """Two of the five tools of #59, over the sample data above, with the same answer frame."""

    definitions = [
        Tool(
            "search_university_records",
            f"Search university programs, labs and positions by keywords. {NOT_FOUND}",
            QUERY,
        ),
        Tool("search_opportunities", f"Search open opportunities by keywords. {NOT_FOUND}", QUERY),
    ]

    async def call(self, name: str, arguments: Any) -> dict[str, Any]:
        if not isinstance(arguments, dict) or not isinstance(arguments.get("query"), str):
            error = {"code": "invalid_arguments", "message": "query: a string is required"}
            return {"found": False, "results": [], "sources": [], "error": error}
        query = arguments["query"]
        if name == "search_university_records":
            hits = [r for r in RECORDS if _matches(query, f"{r[2]} {r[3]}")]
            results = [{"id": i, "kind": k, "name": n, "summary": s} for k, i, n, s in hits]
            sources = [{"type": k, "id": i, "title": n, "source_url": None} for k, i, n, _ in hits]
        elif name == "search_opportunities":
            hits = [o for o in OPPORTUNITIES if _matches(query, f"{o[1]} {o[2]}")]
            results = [{"id": i, "title": t, "summary": s} for i, t, s in hits]
            sources = [{"type": "opportunity", "id": i, "title": t} for i, t, _ in hits]
        else:
            error = {"code": "unknown_tool", "message": f"No tool {name!r}."}
            return {"found": False, "results": [], "sources": [], "error": error}
        print(f"   [tool] {name}({query!r}) -> {len(hits)} result(s)")
        return {"found": bool(hits), "results": results, "sources": sources}


class AlwaysOn:
    async def is_on(self, feature: str) -> bool:
        return True


class NoLimit:
    async def reserve(self, student_id: str, feature: str, key: str) -> str | None:
        return "demo"

    async def settle(self, reservation: str) -> None: ...

    async def release(self, reservation: str) -> None: ...


def show_usage(usage: Usage) -> None:
    print(f"   [llm] {usage.seconds:.0f} s, {usage.attempts} attempt(s), ok={usage.ok}")


async def main(questions: list[str]) -> None:
    gateway = build_llm_gateway()
    gateway.on_usage = show_usage
    service = ChatService(
        gateway=gateway,
        tools=SampleTools(),
        store=InMemoryConversationStore(),
        switch=AlwaysOn(),
        allowance=NoLimit(),
    )
    conversation = None
    interactive = not questions
    print("Ask about labs, programs or opportunities. An empty line ends the chat.\n")
    n = 0
    while True:
        if interactive:
            question = (await asyncio.to_thread(input, "You: ")).strip()
        else:
            if n == len(questions):
                return
            question = questions[n]
            print(f"You: {question}")
        n += 1
        if not question:
            return
        start = time.perf_counter()
        try:
            result = await service.send("demo-student", conversation, question, key=str(n))
        except ChatUnavailable as err:
            conversation = err.conversation_id
            print("Bot: (the AI did not answer in time; ask again)\n")
            continue
        if result.outcome is not Outcome.OK:
            print(f"Bot: ({result.outcome})\n")
            return
        conversation = result.conversation_id
        print(f"Bot [{result.kind}, {time.perf_counter() - start:.0f} s]: {result.text}")
        for source in result.sources:
            print(f"   -> {source.type}:{source.id} {source.title}")
        print()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
