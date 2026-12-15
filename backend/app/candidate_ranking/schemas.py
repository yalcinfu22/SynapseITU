"""HTTP bodies of the candidate ranking (WBS-8.4; ADR-0004)."""

from typing import Literal

from pydantic import BaseModel

from app.candidate_ranking.service import CandidateRanking, NotRanked


class EvidenceOut(BaseModel):
    requirement_id: str  # an id of the opportunity's requirements, or "general"
    phrase: str  # a phrase of the applicant's CV summary


class CandidateOut(BaseModel):
    """``with_evidence`` and ``without_evidence`` are requirement ids; the page writes the
    explanation from them and from the evidence phrases, so it shows no text that the model
    wrote (#117 review)."""

    application_id: str
    score: int | None
    evidence: list[EvidenceOut]
    with_evidence: list[str]
    without_evidence: list[str]
    not_ranked: NotRanked | None


class RankingOut(BaseModel):
    outcome: Literal["ok", "switch_off"]
    mode: Literal["llm", "unranked", "nothing_to_rank"] | None
    candidates: list[CandidateOut]

    @classmethod
    def of(cls, result: CandidateRanking) -> "RankingOut":
        return cls(
            outcome=result.outcome.value,
            mode=result.mode.value if result.mode else None,
            candidates=[
                CandidateOut(
                    application_id=c.application_id,
                    score=c.score,
                    evidence=[
                        EvidenceOut(requirement_id=e.requirement_id, phrase=e.phrase)
                        for e in c.evidence
                    ],
                    with_evidence=c.with_evidence,
                    without_evidence=c.without_evidence,
                    not_ranked=c.not_ranked,
                )
                for c in result.candidates
            ],
        )
