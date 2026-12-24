"""Acceptance scenarios of the Requirements Specification for WBS-10.1 (US-44, UC-14, FR-52).

The Gherkin runner (WBS-15.1) is not in the repository yet, so each scenario is a plain test
with its Given / When / Then steps.
"""

from uuid import uuid4

from ai_search_fakes import FakeSwitch

from app.ai.embeddings import EmbeddingClient
from app.ai.testing import FakeEmbedder
from app.knowledge_search.repository import InMemoryKnowledgeSearchRepository
from app.knowledge_search.service import KnowledgeSearchService

BOARD = uuid4()


def board_with_an_answered_question():
    repo = InMemoryKnowledgeSearchRepository()
    question, answer = uuid4(), uuid4()
    repo.add_post(
        question, BOARD, "question", "Can 2nd-years apply?", title="Robotics lab internship"
    )
    repo.add_post(
        answer, BOARD, "reply", "Yes, the robotics lab takes 2nd-years.", parent_id=question
    )
    return repo, question, answer


async def test_us44_a_user_gets_linked_past_answers():
    # Given a board where a question about the robotics lab was answered
    repo, question, answer = board_with_an_answered_question()
    search = KnowledgeSearchService(
        repo, EmbeddingClient(FakeEmbedder(), on_usage=lambda u: None), switch=FakeSwitch()
    )
    await search.index_all()
    # When anyone (no account is needed) asks about the robotics lab
    result = await search.search("Does the robotics lab accept 2nd-years?")
    # Then snippets of past posts are returned AND every snippet links to its post
    assert result.answer_found
    assert answer in {s.post_id for s in result.snippets}
    for s in result.snippets:
        assert s.link == f"/posts/{question}#post-{s.post_id}"
        assert s.excerpt


async def test_uc14_a1_nothing_relevant_gives_no_answer_found():
    # Given a board without posts about housing
    repo, _, _ = board_with_an_answered_question()
    search = KnowledgeSearchService(
        repo, EmbeddingClient(FakeEmbedder(), on_usage=lambda u: None), switch=FakeSwitch()
    )
    await search.index_all()
    # When a user asks about housing
    result = await search.search("dormitory housing")
    # Then "no answer found" (the client then offers to post the question)
    assert result.answer_found is False and result.snippets == []


async def test_uc14_e1_slow_similarity_falls_back_to_full_text():
    # Given the embedding call takes longer than its limit (NFR-17: 4 s; shortened here)
    repo, _, answer = board_with_an_answered_question()
    slow = EmbeddingClient(FakeEmbedder(delay_s=1), timeout_s=0.05, on_usage=lambda u: None)
    search = KnowledgeSearchService(repo, slow, switch=FakeSwitch())
    # When a user asks about the robotics lab
    result = await search.search("robotics lab")
    # Then the full-text search answers, with links
    assert result.mode == "full_text"
    assert answer in {s.post_id for s in result.snippets}
