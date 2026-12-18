"""Shared acceptance fixtures for merged services."""

from datetime import date

import pytest

from app.eligibility.models import Education, Opportunity, Profile, Requirement
from app.eligibility.service import EligibilityService, InMemoryStore

TODAY = date(2026, 11, 27)


def must(rid, rule_type, **threshold):
    return Requirement(id=rid, rule_type=rule_type, threshold=threshold)


@pytest.fixture
def eligibility_service() -> EligibilityService:
    store = InMemoryStore(
        opportunities=[
            Opportunity(
                id="vision",
                title="Medical image segmentation assistant",
                description="PyTorch models for MRI segmentation.",
                institution="ITU",
                requirements=[must("r1", "skill", skill="PyTorch")],
            ),
            Opportunity(
                id="nlp",
                title="Türkçe doğal dil işleme stajyeri",
                description="Türkçe dil modelleri için veri seti.",
                institution="ITU",
                requirements=[must("r1", "language", code="tr", min="C1")],
            ),
            Opportunity(
                id="msc",
                title="MSc position in power systems",
                description="Grid stability research.",
                institution="Other University",
                requirements=[must("r1", "degree_level", min="bachelor")],
            ),
            Opportunity(
                id="robotics",
                title="Robotics lab assistant",
                description="Python tooling for a robotics lab.",
                institution="Other University",
                requirements=[must("r1", "skill", skill="Python")],
            ),
            Opportunity(
                id="closed", title="Closed vision position", description="PyTorch.", status="closed"
            ),
        ],
        profiles=[
            Profile(
                student_id="ayse",
                education=[
                    Education(degree_level="bachelor_student", field="Computer Engineering")
                ],
                skills=["Python", "PyTorch"],
            )
        ],
    )
    return EligibilityService(store, today=lambda: TODAY)
