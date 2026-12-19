"""Acceptance scenario of the customer request "hide opportunities" (issue #139).

The Gherkin runner (WBS-15.1) is not in the repository yet, so the scenario is a plain test
with its Given / When / Then steps. The stores, the allowance and the models are fakes.
"""

from datetime import date

from app.ai_search.ranking import Mode
from app.ai_search.service import Outcome
from app.eligibility.models import Opportunity, Profile
from app.eligibility.service import (
    EligibilityService,
    InMemoryHiddenOpportunities,
    InMemoryStore,
)

TODAY = date(2026, 12, 12)
ELIF = "student-elif-hides"
SUMMARY = "Skills: Python, PyTorch. Interests: medical image segmentation."


def ids(result) -> list[str]:
    return [item.opportunity.id for item in result.items]


async def test_a_hidden_opportunity_stays_out_of_most_fitting_until_shown_again(make_search):
    # Given a verified Student with a Most Fitting result
    pool = [
        Opportunity(id="vision", title="Vision assistant", description="MRI segmentation."),
        Opportunity(id="nlp", title="NLP intern", description="Turkish text."),
        Opportunity(id="robot", title="Robot lab", description="Control of arms."),
    ]
    store = InMemoryStore(pool, [Profile(student_id=ELIF)])
    parts = make_search(
        store=store,
        similarity={"Vision": 0.9, "NLP": 0.6, "Robot": 0.3},
        scores={"vision": 90, "nlp": 60, "robot": 30},
        runs_left=3,
    )
    marks = InMemoryHiddenOpportunities()
    eligibility = EligibilityService(store, today=lambda: TODAY, hidden=marks)
    parts.search.eligibility = eligibility
    parts.search.summaries.summaries[ELIF] = SUMMARY

    first = await parts.search.run(ELIF, "request-1")
    assert first.mode is Mode.LLM and ids(first) == ["vision", "nlp", "robot"]

    # When the Student selects "Not interested" on the first card
    await eligibility.hide(ELIF, "vision")
    # Then no AI run starts and the monthly allowance does not change
    assert len(parts.allowance.reserve_calls) == 1 and len(parts.allowance.settled) == 1
    assert len(parts.llm.calls) == 1

    # When the Student starts a new run
    second = await parts.search.run(ELIF, "request-2")
    # Then the result does not contain the hidden opportunity
    assert second.mode is Mode.LLM and ids(second) == ["nlp", "robot"]
    assert "vision" not in [i for batch in parts.llm.batches[1:] for i in batch]

    # When the Student selects "Show again" (no run, no allowance)
    await eligibility.show(ELIF, "vision")
    assert len(parts.allowance.reserve_calls) == 2 and len(parts.allowance.settled) == 2
    # Then the next run can contain it
    third = await parts.search.run(ELIF, "request-3")
    assert ids(third) == ["vision", "nlp", "robot"]

    # And only the three runs used the allowance: the limit of 3 is reached now
    assert len(parts.allowance.settled) == 3
    fourth = await parts.search.run(ELIF, "request-4")
    assert fourth.outcome is Outcome.LIMIT_REACHED
