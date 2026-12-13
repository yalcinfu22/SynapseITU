"""Try the candidate ranking (WBS-8.4) with the real model.

Runs the real ``CandidateRankingService`` with the real gateway; only the opportunity, the
applications, the CV summaries and the switch are samples. Start Ollama first (``ollama serve``).

    cd backend
    PYTHONPATH=. LLM_TIMEOUT_SECONDS=180 uv run --locked python spikes/ranking_demo.py
"""

import asyncio
import time

from app.ai import build_llm_gateway
from app.ai.usage import Usage
from app.candidate_ranking.ports import Applicant, OpportunityForRanking
from app.candidate_ranking.service import CandidateRankingService
from app.eligibility.models import Requirement

OWNER = "owner-1"
OPPORTUNITY = OpportunityForRanking(
    id="opp-1",
    owner_id=OWNER,
    title="Computer vision research intern",
    description="Build image segmentation models for medical images in our lab.",
    requirements=[
        Requirement(id="req-python", rule_type="skill", threshold={"skill": "Python"}),
        Requirement(id="req-vision", rule_type="skill", threshold={"skill": "computer vision"}),
        Requirement(
            id="req-english",
            rule_type="language",
            threshold={"code": "en", "min": "B2"},
            must_have=False,
        ),
    ],
)
SUMMARIES = {
    "s1": "Skills: Python, PyTorch, image segmentation, OpenCV. Interests: medical imaging. "
    "Languages: English C1.",
    "s2": "Beceriler: Python, görüntü işleme, derin öğrenme. İlgi alanları: bilgisayarlı görü. "
    "Diller: İngilizce B2.",
    "s3": "Skills: Java, Spring, SQL. Interests: web services. Contact: can@example.com",
    "s4": "Skills: Verilog, CPU design, FPGA. Interests: computer architecture.",
    "s5": None,  # no CV summary yet
}


class Samples:
    async def opportunity(self, opportunity_id: str):
        return OPPORTUNITY if opportunity_id == OPPORTUNITY.id else None

    async def open_applications(self, opportunity_id: str):
        return [Applicant(f"app-{s}", s) for s in SUMMARIES]

    async def text(self, student_id: str):
        return SUMMARIES[student_id]

    async def is_on(self, feature: str) -> bool:
        return True


def show(usage: Usage) -> None:
    print(f"   [llm] {usage.seconds:.0f} s, {usage.attempts} attempt(s), ok={usage.ok}")


async def main() -> None:
    gateway = build_llm_gateway()
    gateway.on_usage = show
    samples = Samples()
    service = CandidateRankingService(
        gateway=gateway,
        opportunities=samples,
        applications=samples,
        summaries=samples,
        switch=samples,
    )
    start = time.perf_counter()
    result = await service.rank(OWNER, OPPORTUNITY.id)
    print(f"\nmode={result.mode} in {time.perf_counter() - start:.0f} s\n")
    for c in result.candidates:
        if c.not_ranked:
            print(f"{c.application_id}: not ranked ({c.not_ranked})")
            continue
        print(
            f"{c.application_id}: {c.score} - evidence for {c.with_evidence}, none for {c.without_evidence}"
        )
        for e in c.evidence:
            print(f"     {e.requirement_id}: {e.phrase!r}")


if __name__ == "__main__":
    asyncio.run(main())
