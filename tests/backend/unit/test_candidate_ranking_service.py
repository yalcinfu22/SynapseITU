"""WBS-8.4: AI ranking of candidates for an owner (US-26, FR-43, NFR-07, NFR-23, NFR-25).

Design Spec 4.5.3. The model is a fake behind the real gateway, so the schema checks and the
retries run too. The fake reads the aliases of each batch from the prompt, because the
batches run in parallel and their order is not fixed.

#117 review: the model gives a score and evidence only; the service builds the explanation
(requirements with and without evidence) from the checked evidence: no free text.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field

import pytest

from app.ai.errors import AIProviderError
from app.ai.llm import ChatReply, LLMGateway
from app.candidate_ranking.ports import Applicant, OpportunityForRanking
from app.candidate_ranking.service import (
    BATCH_SIZE,
    MAX_RANKED,
    READ_BATCH,
    CandidateRankingService,
    Evidence,
    Mode,
    NotOwner,
    OpportunityNotFound,
    Outcome,
)
from app.eligibility.models import Requirement

OWNER = "owner-ayse-3"
OTHER_OWNER = "owner-mert-8"
OPPORTUNITY = "opp-1"

PYTHON = Requirement(id="req-python", rule_type="skill", threshold={"skill": "Python"})
CPU = Requirement(id="req-cpu", rule_type="skill", threshold={"skill": "CPU design"})

SUMMARIES = {
    "student-1": "Skills: Python, machine learning. Interests: computer vision.",
    "student-2": "Skills: CPU design, Verilog. Interests: hardware.",
    "student-3": "Skills: Java. Interests: web pages.",
}


def application(n: int) -> Applicant:
    return Applicant(application_id=f"app-{n}", student_id=f"student-{n}")


def candidates_in(prompt: str) -> list[dict]:
    return json.loads(prompt.split("Candidates:\n", 1)[1])


def opportunity_in(prompt: str) -> dict:
    return json.loads(prompt.split("Opportunity:\n", 1)[1].split("\n\nCandidates:", 1)[0])


def first_user_message(messages) -> str:
    """The prompt; on a retry, the gateway adds the answer and its error after it."""
    return next(m["content"] for m in messages if m["role"] == "user")


def score_by_skill(candidate: dict) -> dict:
    """A valid answer: a phrase from the summary as evidence."""
    summary = candidate["summary"]
    if "Python" in summary:
        return {"score": 90, "evidence": [{"requirement_id": "req-python", "phrase": "Python"}]}
    if "CPU" in summary:
        return {"score": 70, "evidence": [{"requirement_id": "req-cpu", "phrase": "CPU design"}]}
    return {"score": 20, "evidence": [{"requirement_id": "general", "phrase": "Java"}]}


class RankingLLM:
    """Answers each batch from its prompt. ``first`` changes the first answer of each batch."""

    model = "fake-llm"

    def __init__(
        self,
        judge: Callable[[dict], dict] = score_by_skill,
        *,
        first: Callable[[list[dict]], list[dict]] | None = None,
        fail: bool = False,
        fail_alias: str | None = None,
    ) -> None:
        self.judge = judge
        self.first = first
        self.fail = fail
        self.fail_alias = fail_alias  # fail only the batch with this alias
        self.calls: list[dict] = []

    async def complete(self, messages, schema) -> ChatReply:
        self.calls.append({"messages": list(messages), "schema": schema})
        prompt = first_user_message(messages)
        aliases = [c["alias"] for c in candidates_in(prompt)]
        if self.fail or self.fail_alias in aliases:
            raise AIProviderError("503", retryable=False)
        retry = len([m for m in messages if m["role"] == "user"]) > 1
        rankings = [{"alias": c["alias"]} | self.judge(c) for c in candidates_in(prompt)]
        if self.first and not retry:
            rankings = self.first(rankings)
        return ChatReply(json.dumps({"rankings": rankings}), 10, 5)

    def prompts(self) -> list[str]:
        return [first_user_message(call["messages"]) for call in self.calls]


@dataclass
class FakeOpportunities:
    items: dict[str, OpportunityForRanking] = field(
        default_factory=lambda: {
            OPPORTUNITY: OpportunityForRanking(
                id=OPPORTUNITY,
                owner_id=OWNER,
                title="Hardware and ML intern",
                description="Work on chips and models. Contact: lab@uni.test",
                requirements=[PYTHON, CPU],
            )
        }
    )

    async def opportunity(self, opportunity_id: str) -> OpportunityForRanking | None:
        return self.items.get(opportunity_id)


@dataclass
class FakeApplications:
    open: list[Applicant] = field(default_factory=lambda: [application(n) for n in (1, 2, 3)])
    asked: list[str] = field(default_factory=list)

    async def open_applications(self, opportunity_id: str) -> list[Applicant]:
        self.asked.append(opportunity_id)
        return list(self.open)


@dataclass
class FakeSummaries:
    texts: dict[str, str] = field(default_factory=lambda: dict(SUMMARIES))
    read: list[str] = field(default_factory=list)

    async def text(self, student_id: str) -> str | None:
        self.read.append(student_id)
        return self.texts.get(student_id)


class FakeSwitch:
    """``failing`` holds the numbers of the reads (from 1) that fail, as a database error."""

    def __init__(self, on: bool = True) -> None:
        self.on = on
        self.asked: list[str] = []
        self.failing: set[int] = set()

    async def is_on(self, feature: str) -> bool:
        self.asked.append(feature)
        if len(self.asked) in self.failing:
            raise ConnectionError("settings database unavailable")
        return self.on


@dataclass
class World:
    service: CandidateRankingService
    llm: RankingLLM
    applications: FakeApplications
    summaries: FakeSummaries
    switch: FakeSwitch


def world(llm: RankingLLM | None = None, **options) -> World:
    llm = llm or RankingLLM()
    applications = options.pop("applications", None) or FakeApplications()
    summaries = options.pop("summaries", None) or FakeSummaries()
    opportunities = options.pop("opportunities", None) or FakeOpportunities()
    switch = FakeSwitch(options.pop("switch_on", True))
    service = CandidateRankingService(
        gateway=LLMGateway(llm, timeout_s=5, max_retries=1),
        opportunities=opportunities,
        applications=applications,
        summaries=summaries,
        switch=switch,
    )
    return World(service, llm, applications, summaries, switch)


async def rank(w: World, owner: str = OWNER, opportunity: str = OPPORTUNITY):
    return await w.service.rank(owner, opportunity)


# ---- the ranking (US-26, FR-43) ----------------------------------------------------------------


async def test_the_applicants_are_ranked_with_reasons_and_evidence():
    w = world()
    result = await rank(w)
    assert result.outcome is Outcome.OK
    assert result.mode is Mode.LLM
    assert [c.application_id for c in result.candidates] == ["app-1", "app-2", "app-3"]
    assert [c.score for c in result.candidates] == [90, 70, 20]
    first = result.candidates[0]
    assert first.evidence == [Evidence("req-python", "Python")]
    # The explanation comes from the checked evidence, not from the model's text.
    assert (first.with_evidence, first.without_evidence) == (["req-python"], ["req-cpu"])
    assert w.switch.asked == ["candidate_ranking", "candidate_ranking"]


async def test_the_ranking_changes_no_application():
    # NFR-25: the service reads applications through a read-only port and decides nothing.
    w = world()
    before = list(w.applications.open)
    await rank(w)
    assert w.applications.open == before
    assert w.applications.asked == [OPPORTUNITY]


async def test_switch_change_during_summary_reads_stops_dispatch_and_can_be_reenabled():
    w = world()
    original = w.summaries.text

    async def disable_on_read(student_id):
        w.switch.on = False
        return await original(student_id)

    w.summaries.text = disable_on_read
    assert (await rank(w)).outcome is Outcome.SWITCH_OFF
    assert not w.llm.calls

    w.summaries.text = original
    w.switch.on = True
    assert (await rank(w)).mode is Mode.LLM
    assert len(w.llm.calls) == 1


async def test_equal_scores_keep_the_order_of_the_applications():
    w = world(RankingLLM(lambda c: score_by_skill(c) | {"score": 50}))
    result = await rank(w)
    assert [c.application_id for c in result.candidates] == ["app-1", "app-2", "app-3"]


# ---- what the model gets (NFR-07) --------------------------------------------------------------


async def test_free_text_of_the_model_is_not_accepted():
    # #117 review: a valid phrase next to an invented reason ("5 years of AWS").
    def with_reason(rankings):
        for r in rankings:
            r["reason"] = "5 years of AWS experience"
        return rankings

    w = world(RankingLLM(first=with_reason))
    result = await rank(w)
    assert len(w.llm.calls) == 2  # the answer with a reason is refused
    assert all(not hasattr(c, "reason") for c in result.candidates)


async def test_the_model_gets_aliases_and_summaries_but_no_ids():
    summaries = FakeSummaries(SUMMARIES | {"student-1": "Skills: Python. Mail: elif@itu.edu.tr"})
    w = world(summaries=summaries)
    await rank(w)
    [prompt] = w.llm.prompts()
    assert [c["alias"] for c in candidates_in(prompt)] == ["C1", "C2", "C3"]
    for secret in ("student-1", "app-1", OWNER, "elif@itu.edu.tr", "lab@uni.test"):
        assert secret not in prompt
    assert "[removed]" in prompt
    requirement_ids = [r["id"] for r in opportunity_in(prompt)["requirements"]]
    assert requirement_ids == ["req-python", "req-cpu"]


async def test_the_model_gets_the_requirements_but_not_the_title_and_description():
    # Design Spec 4.5 AI data table: the requirements and the CV summaries only (FR-43).
    w = world()
    await rank(w)
    [prompt] = w.llm.prompts()
    assert "Hardware and ML intern" not in prompt
    assert "Work on chips" not in prompt
    assert set(opportunity_in(prompt)) == {"requirements"}


async def test_only_plain_threshold_values_go_to_the_model():
    nested = Requirement(
        id="req-python",
        rule_type="skill",
        threshold={"skill": "Python", "note": {"contact": "SECRET-MARKER"}, "list": ["X-MARKER"]},
    )
    opportunities = FakeOpportunities()
    opportunities.items[OPPORTUNITY].requirements[:] = [nested]
    w = world(opportunities=opportunities)
    await rank(w)
    prompt = w.llm.prompts()[0]
    assert "SECRET-MARKER" not in prompt and "X-MARKER" not in prompt
    assert opportunity_in(prompt)["requirements"][0]["threshold"] == {"skill": "Python"}


# ---- the checks of the answer (NFR-22, NFR-23) -------------------------------------------------


async def test_invented_evidence_is_refused_and_the_model_answers_again():
    def invent(rankings):
        rankings[0]["evidence"] = [{"requirement_id": "req-python", "phrase": "Rust expert"}]
        return rankings

    w = world(RankingLLM(first=invent))
    result = await rank(w)
    assert len(w.llm.calls) == 2  # the gateway sent the invalid answer back once
    assert result.candidates[0].evidence == [Evidence("req-python", "Python")]


async def test_evidence_matches_word_stems_in_any_order():
    # "design a CPU" = "CPU design" (CLAUDE.md: the no-invented-skills check uses word stems).
    def reorder(c):
        if "CPU" in c["summary"]:
            return {
                "score": 70,
                "evidence": [{"requirement_id": "req-cpu", "phrase": "designs a CPU"}],
            }
        return score_by_skill(c)

    w = world(RankingLLM(reorder))
    result = await rank(w)
    assert len(w.llm.calls) == 1
    assert Evidence("req-cpu", "designs a CPU") in result.candidates[1].evidence


async def test_evidence_from_different_sentences_is_refused():
    # Furkan's example on #117: "5", "years" and "Python" are in three sentences.
    summary = "Completed a Python course. Built 5 small projects. 2 years of volunteer work."

    def combine(rankings):
        rankings[0]["evidence"] = [{"requirement_id": "req-python", "phrase": "5 years of Python"}]
        return rankings

    w = world(
        RankingLLM(first=combine), summaries=FakeSummaries(SUMMARIES | {"student-1": summary})
    )
    await rank(w)
    assert len(w.llm.calls) == 2


async def test_a_longer_word_with_the_same_start_is_refused():
    # "machinery" is not "machine": the check uses whole words, not the first 5 letters.
    def longer(rankings):
        rankings[0]["evidence"] = [{"requirement_id": "general", "phrase": "machinery"}]
        return rankings

    w = world(RankingLLM(first=longer))
    await rank(w)
    assert len(w.llm.calls) == 2


async def test_a_plural_matches_its_word():
    def plural(c):
        if "CPU" in c["summary"]:
            return {"score": 70, "evidence": [{"requirement_id": "req-cpu", "phrase": "CPUs"}]}
        return score_by_skill(c)

    w = world(RankingLLM(plural))
    await rank(w)
    assert len(w.llm.calls) == 1


async def test_a_small_spelling_slip_in_a_long_word_is_accepted():
    # The local model wrote "bilgisarli" for "bilgisayarli" (manual check on #117).
    def typo(c):
        return {"score": 80, "evidence": [{"requirement_id": "general", "phrase": "bilgisarlı"}]}

    summaries = FakeSummaries(
        {f"student-{n}": "İlgi alanları: bilgisayarlı görü." for n in (1, 2, 3)}
    )
    w = world(RankingLLM(typo), summaries=summaries)
    await rank(w)
    assert len(w.llm.calls) == 1


async def test_the_feedback_does_not_repeat_the_rejected_phrase():
    def invent(rankings):
        rankings[0]["evidence"] = [{"requirement_id": "req-python", "phrase": "Rust MARKER"}]
        return rankings

    w = world(RankingLLM(first=invent))
    await rank(w)
    feedback = w.llm.calls[1]["messages"][-1]["content"]
    assert "MARKER" not in feedback
    # The path names the candidate; the message is fixed (#146 sends only its code).
    assert "rankings.0" in feedback and "summary" in feedback


async def test_evidence_with_an_unknown_requirement_is_refused():
    def unknown(rankings):
        rankings[0]["evidence"] = [{"requirement_id": "req-made-up", "phrase": "Python"}]
        return rankings

    w = world(RankingLLM(first=unknown))
    await rank(w)
    assert len(w.llm.calls) == 2


async def test_each_alias_must_be_ranked_exactly_once():
    w = world(RankingLLM(first=lambda rankings: rankings[:-1] + rankings[:1]))
    result = await rank(w)
    assert len(w.llm.calls) == 2
    assert len(result.candidates) == 3


# ---- applicants that are not ranked (UC-11 A1) -------------------------------------------------


async def test_an_applicant_without_a_cv_summary_is_not_ranked_and_not_sent():
    summaries = FakeSummaries({k: v for k, v in SUMMARIES.items() if k != "student-2"})
    w = world(summaries=summaries)
    result = await rank(w)
    assert [c.application_id for c in result.candidates] == ["app-1", "app-3", "app-2"]
    assert result.candidates[-1].not_ranked == "no_summary"
    assert result.candidates[-1].score is None
    assert len(candidates_in(w.llm.prompts()[0])) == 2


async def test_an_empty_or_blank_summary_counts_as_no_summary():
    summaries = FakeSummaries(SUMMARIES | {"student-1": "   ", "student-2": ""})
    w = world(summaries=summaries)
    result = await rank(w)
    assert [c.not_ranked for c in result.candidates] == [None, "no_summary", "no_summary"]


async def test_without_a_usable_summary_no_ranking_is_claimed():
    # #117 review: no AI call happened, so the mode must not say "llm".
    w = world(summaries=FakeSummaries({}))
    result = await rank(w)
    assert result.mode is Mode.NOTHING_TO_RANK
    assert w.llm.calls == []
    assert [c.not_ranked for c in result.candidates] == ["no_summary"] * 3


async def test_summaries_are_read_only_as_far_as_needed():
    # #117 review: no read of every applicant before the limit.
    many = [application(n) for n in range(1, 3 * MAX_RANKED + 1)]
    summaries = FakeSummaries({a.student_id: "Skills: Python." for a in many})
    w = world(applications=FakeApplications(many), summaries=summaries)
    result = await rank(w)
    assert len(summaries.read) <= MAX_RANKED + READ_BATCH
    over = [c for c in result.candidates if c.not_ranked == "over_limit"]
    assert len(over) == 2 * MAX_RANKED


async def test_at_most_the_limit_is_ranked_in_batches():
    many = [application(n) for n in range(1, MAX_RANKED + 4)]
    summaries = FakeSummaries({a.student_id: "Skills: Python." for a in many})
    w = world(applications=FakeApplications(many), summaries=summaries)
    result = await rank(w)
    assert len(w.llm.calls) == MAX_RANKED // BATCH_SIZE
    assert all(len(candidates_in(p)) <= BATCH_SIZE for p in w.llm.prompts())
    ranked = [c for c in result.candidates if c.not_ranked is None]
    assert len(ranked) == MAX_RANKED
    over = [c.application_id for c in result.candidates if c.not_ranked == "over_limit"]
    assert over == [f"app-{n}" for n in range(MAX_RANKED + 1, MAX_RANKED + 4)]


async def test_no_open_application_makes_no_ai_call():
    w = world(applications=FakeApplications([]))
    result = await rank(w)
    assert result.outcome is Outcome.OK
    assert result.mode is Mode.NOTHING_TO_RANK
    assert result.candidates == []
    assert w.llm.calls == []


# ---- failures, switch and access (UC-11 E1, FR-15, FR-43) --------------------------------------


async def test_an_ai_failure_gives_the_unranked_list():
    w = world(RankingLLM(fail=True))
    result = await rank(w)
    assert result.outcome is Outcome.OK
    assert result.mode is Mode.UNRANKED
    assert [c.application_id for c in result.candidates] == ["app-1", "app-2", "app-3"]
    assert all(c.score is None and c.not_ranked == "ai_unavailable" for c in result.candidates)


async def test_the_fallback_keeps_the_order_of_the_applications():
    # #117 review: ready A, no summary B, ready C -> A, B, C, each with its own reason.
    summaries = FakeSummaries({k: v for k, v in SUMMARIES.items() if k != "student-2"})
    w = world(RankingLLM(fail=True), summaries=summaries)
    result = await rank(w)
    assert result.mode is Mode.UNRANKED
    assert [(c.application_id, c.not_ranked) for c in result.candidates] == [
        ("app-1", "ai_unavailable"),
        ("app-2", "no_summary"),
        ("app-3", "ai_unavailable"),
    ]


async def test_one_failed_batch_gives_the_unranked_list_in_order():
    many = [application(n) for n in range(1, MAX_RANKED + 3)]
    texts = {a.student_id: "Skills: Python." for a in many}
    del texts["student-4"]
    w = world(
        RankingLLM(fail_alias="C7"),
        applications=FakeApplications(many),
        summaries=FakeSummaries(texts),
    )
    result = await rank(w)
    assert result.mode is Mode.UNRANKED
    assert [c.application_id for c in result.candidates] == [a.application_id for a in many]
    reasons = {c.application_id: c.not_ranked for c in result.candidates}
    assert reasons["app-4"] == "no_summary"
    assert reasons["app-1"] == "ai_unavailable"
    assert reasons[f"app-{MAX_RANKED + 2}"] == "over_limit"


async def test_switch_off_makes_no_ai_call():
    w = world(switch_on=False)
    result = await rank(w)
    assert result.outcome is Outcome.SWITCH_OFF
    assert result.candidates == []
    assert w.llm.calls == [] and w.applications.asked == []


# #252: a settings read that fails counts as off; no AI call, no 500.


async def test_a_failed_first_settings_read_is_switch_off_without_ai_call():
    w = world()
    w.switch.failing = {1}
    result = await rank(w)
    assert result.outcome is Outcome.SWITCH_OFF
    assert w.llm.calls == [] and w.applications.asked == []


async def test_a_failed_read_before_the_call_sends_nothing():
    w = world()
    w.switch.failing = {2}
    result = await rank(w)
    assert result.outcome is Outcome.SWITCH_OFF
    assert w.llm.calls == []


async def test_a_failed_read_before_a_retry_stops_the_retry():
    def invent(rankings):
        rankings[0]["evidence"] = [{"requirement_id": "req-python", "phrase": "Rust expert"}]
        return rankings

    w = world(RankingLLM(first=invent))
    w.switch.failing = {3}  # the start, the first call, then the retry
    result = await rank(w)
    assert result.outcome is Outcome.SWITCH_OFF
    assert len(w.llm.calls) == 1


async def test_the_ranking_works_again_when_the_settings_can_be_read():
    w = world()
    w.switch.failing = {1}
    assert (await rank(w)).outcome is Outcome.SWITCH_OFF
    result = await rank(w)
    assert (result.outcome, result.mode) == (Outcome.OK, Mode.LLM)
    assert len(w.llm.calls) == 1


async def test_only_the_owner_of_the_opportunity_can_rank():
    w = world()
    with pytest.raises(NotOwner):
        await rank(w, owner=OTHER_OWNER)
    assert w.llm.calls == [] and w.applications.asked == []


async def test_an_unknown_opportunity_is_not_found():
    w = world()
    with pytest.raises(OpportunityNotFound):
        await rank(w, opportunity="opp-missing")
