"""The check of a Most Fitting reason (WBS-8.2): the code decides what a reason may name.

The model writes ``fit`` (what of the CV summary fits) and ``gap`` (what the opportunity asks
that the summary does not show). ``fit`` may name only entries of the catalogue that are in the
summary, and a number only when the summary has it. ``gap`` may name only entries of the
opportunity's text that the summary does not have. A ``fit`` that fails is replaced by a sentence
of the code; a ``gap`` that fails is left out. No new call to the model.
"""

import json
import logging

import pytest
from ai_search_fakes import SUMMARY, descending, numbered_pool, requirement

from app.ai.testing import FakeLLM
from app.ai_search.grounding import checked_reason, named_entries
from app.eligibility.models import Opportunity

# The interests of the CV summary of the run where a reason named a thing of the opportunity.
RUN_SUMMARY = "Interests: Data science, Robotics, Computer vision. Skills: Python, SQL."
RUN_OPPORTUNITY = "Araştırma asistanı. Makine öğrenmesi ve robotik projelerinde Python ile çalışma."


@pytest.mark.parametrize(
    "text, names",
    [
        ("Python'daki projeler", {"Python"}),  # a Turkish ending after an apostrophe
        ("robotiğe ve veri bilimine ilgi", {"Robotics", "Data science"}),  # endings, k to ğ
        ("Makine öğrenmesi", {"Machine learning"}),  # the Turkish name
        ("SQLite ile bir uygulama", {"SQLite"}),  # the longest spelling: not SQL
        ("Go, R ve C ile", set()),  # a spelling of one or two letters is not used
        ("3D printing in the lab", {"3D printing"}),
    ],
)
def test_the_entries_that_a_text_names(text, names):
    assert named_entries(text) == names


@pytest.mark.parametrize(
    "fit, gap, reason, replaced",
    [
        # fit names only entries of the summary: it stays, with a gap of the opportunity
        (
            "Robotik ve Python ilginiz bu projeye uyuyor.",
            "CV özeti makine öğrenmesini göstermiyor.",
            "Robotik ve Python ilginiz bu projeye uyuyor. CV özeti makine öğrenmesini göstermiyor.",
            False,
        ),
        # the case of the run: fit gives the student a thing of the opportunity
        (
            "Makine öğrenmesi ve robotik ilgi alanlarınız uyuyor.",
            "",
            "CV özetinizle ortak: Python, Robotik.",
            True,
        ),
        # an entry that is in neither text
        ("Docker deneyiminiz uyuyor.", "", "CV özetinizle ortak: Python, Robotik.", True),
        # a number that the summary does not have
        ("3 yıllık Python deneyiminiz uyuyor.", "", "CV özetinizle ortak: Python, Robotik.", True),
        # gap: an entry that the summary has, or that the opportunity does not ask, is left out
        ("Python biliyorsunuz.", "CV özeti Python'ı göstermiyor.", "Python biliyorsunuz.", False),
        ("Python biliyorsunuz.", "CV özeti Docker'ı göstermiyor.", "Python biliyorsunuz.", False),
    ],
)
def test_fit_and_gap_are_checked_against_the_two_texts(fit, gap, reason, replaced):
    assert checked_reason(fit, gap, RUN_SUMMARY, RUN_OPPORTUNITY, "tr") == (reason, replaced)


GO_SUMMARY = '{"skills":["Python","C++"],"interests":["Machine learning"]}'
GO_OPPORTUNITY = "Backend assistant. Python, Go and Docker. 2 years of Docker is a plus."
GO_SHARED = "Shared with your CV summary: Python."


@pytest.mark.parametrize(
    "fit, gap, reason",
    [
        # a short name in the fit must be an item of the summary, in the exact case
        ("Your Go skill fits this opportunity.", "", GO_SHARED),
        ("Python and C fit.", "", GO_SHARED),
        ("You know JS.", "", GO_SHARED),
        ("Go'da deneyiminiz var.", "", GO_SHARED),
        # not a short name: "C++", "R&D", a small letter; "ML" is another spelling of an item
        ("Your C++ fits R&D work.", "", "Your C++ fits R&D work."),
        ("Your Python can go into this.", "", "Your Python can go into this."),
        ("Your ML interest fits.", "", "Your ML interest fits."),
        # a gap: a short name and a number of the opportunity only
        (
            "Python fits.",
            "The summary does not show Go.",
            "Python fits. The summary does not show Go.",
        ),
        ("Python fits.", "The summary does not show R.", "Python fits."),
        ("Python fits.", "It does not show 10 years of Docker.", "Python fits."),
        (
            "Python fits.",
            "It does not show 2 years of Docker.",
            "Python fits. It does not show 2 years of Docker.",
        ),
    ],
)
def test_short_names_and_numbers_need_their_text(fit, gap, reason):
    found = checked_reason(fit, gap, GO_SUMMARY, GO_OPPORTUNITY, "en")
    assert found == (reason, reason == GO_SHARED)


@pytest.mark.parametrize(
    "language, sentence",
    [
        ("tr", "Bu sonuç için doğrulanmış bir gerekçe yok."),
        ("en", "No verified reason for this result."),
    ],
)
def test_with_no_shared_entry_the_reason_is_a_fixed_sentence(language, sentence):
    found = checked_reason("Docker fits.", "", "Interests: Chess.", "A text on welding.", language)
    assert found == (sentence, True)
    shared = checked_reason("Docker fits.", "", RUN_SUMMARY, RUN_OPPORTUNITY, "en")
    assert shared == ("Shared with your CV summary: Python, Robotics.", True)


async def test_the_ranker_replaces_a_reason_with_no_new_call_and_logs_counts_only(
    make_ranker, caplog
):
    pool = numbered_pool(2)
    llm = FakeLLM(
        [
            json.dumps(
                {
                    "rankings": [
                        {"opportunity_id": "o00", "score": 40, "fit": "Fits o00.", "gap": ""},
                        {"opportunity_id": "o01", "score": 90, "fit": "Kubernetes.", "gap": ""},
                    ]
                }
            )
        ]
    )
    parts = make_ranker(similarity=descending(pool), llm=llm)
    with caplog.at_level(logging.INFO, logger="app.ai_search.ranking"):
        ranking = await parts.ranker.rank(SUMMARY, pool)

    # The scores and the order stay; one call for the batch, no retry.
    assert [item.opportunity.id for item in ranking.items] == ["o01", "o00"]
    assert [item.reason for item in ranking.items][1] == "Fits o00."
    assert ranking.items[0].reason != "Kubernetes."
    assert len(llm.calls) == 1
    lines = [r.getMessage() for r in caplog.records if "reason_replaced" in r.getMessage()]
    assert lines == ["ai_search reasons reason_replaced=1 of 2"]


@pytest.mark.parametrize(
    "fit, gap, reason",
    [
        # The code writes the sentence from the required skills that the summary has, also the
        # ones with a short name (C), and never one that it does not have (Docker).
        ("Kubernetes deneyiminiz uyuyor.", "", "CV özetinizle ortak: C, React."),
        # A gap may name a required skill that the summary does not have ...
        (
            "React beceriniz uyuyor.",
            "CV özeti Docker'ı göstermiyor.",
            "React beceriniz uyuyor. CV özeti Docker'ı göstermiyor.",
        ),
        # ... and no other skill.
        ("React beceriniz uyuyor.", "CV özeti Rust'ı göstermiyor.", "React beceriniz uyuyor."),
    ],
)
async def test_the_required_skills_of_an_opportunity_count_and_the_prompt_stays(
    make_ranker, fit, gap, reason
):
    opportunity = Opportunity(
        id="web",
        title="Web asistanı",
        description="Arayüz işi.",
        requirements=[
            requirement("r1", "skill", skill="React.js"),
            requirement("r2", "skill", must_have=False, skill="C"),
            requirement("r3", "skill", must_have=False, skill="Docker"),
            requirement("r4", "skill", skill="Welding"),  # no entry of the catalogue
            requirement("r5", "grade", min=3.0),
        ],
    )
    ranking = [{"opportunity_id": "web", "score": 80, "fit": fit, "gap": gap}]
    llm = FakeLLM([json.dumps({"rankings": ranking})])
    parts = make_ranker(similarity={"Web asistanı": 0.9}, llm=llm)
    summary = '{"skills":["React","C"],"interests":[]}'

    result = await parts.ranker.rank(summary, [opportunity], language="tr")

    assert [item.reason for item in result.items] == [reason]
    # The model does not see the requirements: only the check knows them.
    [call] = llm.calls
    sent = call["messages"][-1]["content"]
    assert "Docker" not in sent and "Welding" not in sent
