"""HTTP bodies of the candidate ranking (WBS-8.4; ADR-0004)."""

from typing import Literal

from pydantic import BaseModel

from app.candidate_ranking.service import CandidateRanking, NotRanked


class EvidenceOut(BaseModel):
    requirement_id: str  # an id of the opportunity's requirements, or "general"
    phrase: str  # a phrase of the applicant's CV summary


class CandidateOut(BaseModel):
    application_id: str
    score: int | None
    reason: str | None
    evidence: list[EvidenceOut]
    not_ranked: NotRanked | None


class RankingOut(BaseModel):
    outcome: Literal["ok", "switch_off"]
    mode: Literal["llm", "unranked"] | None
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
                    reason=c.reason,
                    evidence=[
                        EvidenceOut(requirement_id=e.requirement_id, phrase=e.phrase)
                        for e in c.evidence
                    ],
                    not_ranked=c.not_ranked,
                )
                for c in result.candidates
            ],
        )
