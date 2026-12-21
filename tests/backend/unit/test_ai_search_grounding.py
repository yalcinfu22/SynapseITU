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
from ai_search_fakes import SUMMARY, descending, numbered_pool
from app.ai_search.grounding import checked_reason, named_entries

from app.ai.testing import FakeLLM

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
            "CV özetinizle ortak: Python, Robotics.",
            True,
        ),
        # an entry that is in neither text
        ("Docker deneyiminiz uyuyor.", "", "CV özetinizle ortak: Python, Robotics.", True),
        # a number that the summary does not have
        ("3 yıllık Python deneyiminiz uyuyor.", "", "CV özetinizle ortak: Python, Robotics.", True),
        # gap: an entry that the summary has, or that the opportunity does not ask, is left out
        ("Python biliyorsunuz.", "CV özeti Python'ı göstermiyor.", "Python biliyorsunuz.", False),
        ("Python biliyorsunuz.", "CV özeti Docker'ı göstermiyor.", "Python biliyorsunuz.", False),
    ],
)
def test_fit_and_gap_are_checked_against_the_two_texts(fit, gap, reason, replaced):
    assert checked_reason(fit, gap, RUN_SUMMARY, RUN_OPPORTUNITY, "tr") == (reason, replaced)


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
