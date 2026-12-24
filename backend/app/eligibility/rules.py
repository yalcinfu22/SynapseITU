"""One rule for each requirement type, and the verdict for one opportunity (FR-36)."""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from enum import StrEnum

from app.catalogue import find
from app.eligibility.models import CEFR_LEVELS, DEGREE_LEVELS, Opportunity, Profile, Requirement
from app.text import fold, tokenize

logger = logging.getLogger(__name__)


class Status(StrEnum):
    MET = "met"
    NOT_MET = "not_met"
    CANNOT_CHECK = "cannot_check"


class Verdict(StrEnum):
    ELIGIBLE = "eligible"
    NOT_ELIGIBLE = "not_eligible"
    CANNOT_CHECK = "cannot_check"


@dataclass(frozen=True)
class RuleResult:
    requirement_id: str
    must_have: bool
    status: Status
    reason: str | None = None  # a code; the web app shows the text in Turkish or English


MISSING = (Status.CANNOT_CHECK, "missing_profile_data")
MET = (Status.MET, None)


def _terms(text: str) -> set[str]:
    return set(tokenize(text))


def _covers(have: str, need: str) -> bool:
    """All words of `need` are in `have`, in any order (skills, review of #47)."""
    need_terms = _terms(need)
    if not need_terms:  # only stop words: compare the whole text
        return fold(have).strip() == fold(need).strip()
    return need_terms <= _terms(have)


def _same_name(a: str, b: str) -> bool:
    """The same words, in any order (fields of study: an allow-list, so no partial match)."""
    a_terms, b_terms = _terms(a), _terms(b)
    if not a_terms or not b_terms:
        return fold(a).strip() == fold(b).strip()
    return a_terms == b_terms


def _text(value: object) -> str:
    if not isinstance(value, str):
        raise TypeError("a text threshold is not a string")
    return value


def _degree_level(t: dict, p: Profile):
    minimum = DEGREE_LEVELS.index(_text(t["min"]).strip().lower())
    levels = [
        DEGREE_LEVELS.index(level)
        for e in p.education
        if (level := (e.degree_level or "").strip().lower()) in DEGREE_LEVELS
    ]
    if not levels:
        return MISSING
    return MET if max(levels) >= minimum else (Status.NOT_MET, "degree_too_low")


def _field_of_study(t: dict, p: Profile):
    allowed = t["fields"]
    if not isinstance(allowed, list) or not allowed:
        raise TypeError("fields is not a list of names")
    allowed = [_text(a) for a in allowed]
    fields = [e.field for e in p.education if e.field]
    if not fields:
        return MISSING
    ok = any(_same_name(f, a) for f in fields for a in allowed)
    return MET if ok else (Status.NOT_MET, "field_not_accepted")


def _same_skill(have: str, need: str) -> bool:
    """Two spellings of one catalogue entry are one skill ("React.js" and "React", "JS" and
    "JavaScript", "Makine öğrenmesi" and "Machine learning"). An alias is a whole spelling: it
    is never looked for as a word in a longer text.

    The word rule stays until each skill text of the database is an entry
    (``python -m app.catalogue.unmapped`` lists the ones that are not). It is here only so that
    no pair that was met becomes not met. Then the rule is the entry alone.
    """
    if _covers(have, need):
        return True
    entry = find("skill", need)
    return entry is not None and find("skill", have) is entry


def _skill(t: dict, p: Profile):
    skill = _text(t["skill"])
    if not p.skills:
        return MISSING
    met = any(_same_skill(s, skill) for s in p.skills)
    return MET if met else (Status.NOT_MET, "skill_missing")


def _language(t: dict, p: Profile):
    code = _text(t["code"]).strip().lower()
    minimum = CEFR_LEVELS.index(_text(t["min"]).strip().upper())
    if not p.languages:
        return MISSING
    entries = [lang for lang in p.languages if lang.code.strip().lower() == code]
    if not entries:
        return (Status.NOT_MET, "language_missing")
    # An entry with an unknown level ("native", a typo) is not usable data.
    levels = [
        CEFR_LEVELS.index(level)
        for lang in entries
        if (level := lang.level.strip().upper()) in CEFR_LEVELS
    ]
    if not levels:
        return MISSING
    return MET if max(levels) >= minimum else (Status.NOT_MET, "language_too_low")


def _grade(t: dict, p: Profile):
    minimum, scale = float(t["min"]), float(t["scale"])
    graded = [e for e in p.education if e.grade is not None and e.grade_scale is not None]
    if not graded:
        return MISSING
    same_scale = [e.grade for e in graded if e.grade_scale == scale]
    if not same_scale:
        # The data contract compares grades only on the same scale.
        return (Status.CANNOT_CHECK, "grade_scale_differs")
    return MET if max(same_scale) >= minimum else (Status.NOT_MET, "grade_too_low")


RULES: dict[str, Callable[[dict, Profile], tuple[Status, str | None]]] = {
    "degree_level": _degree_level,
    "field_of_study": _field_of_study,
    "skill": _skill,
    "language": _language,
    "grade": _grade,
}


def check(requirement: Requirement, profile: Profile) -> RuleResult:
    try:
        status, reason = RULES[requirement.rule_type](requirement.threshold, profile)
    except (KeyError, ValueError, TypeError):
        # A bad threshold must not break the search (NFR-19), and the student cannot repair it.
        # The log has no profile data and no threshold value.
        logger.warning(
            "Requirement %s (%s) has an invalid threshold.", requirement.id, requirement.rule_type
        )
        status, reason = Status.CANNOT_CHECK, "invalid_requirement"
    return RuleResult(requirement.id, requirement.must_have, status, reason)


@dataclass(frozen=True)
class Evaluation:
    opportunity: Opportunity
    verdict: Verdict
    results: list[RuleResult]
    blockers: list[str] = field(default_factory=list)  # "not_open", "deadline_passed"

    @property
    def unmet(self) -> list[RuleResult]:
        return [r for r in self.results if r.must_have and r.status is Status.NOT_MET]

    @property
    def cannot_check(self) -> list[RuleResult]:
        return [r for r in self.results if r.must_have and r.status is Status.CANNOT_CHECK]

    @property
    def missing_plus(self) -> list[RuleResult]:
        return [r for r in self.results if not r.must_have and r.status is not Status.MET]


def clocks(
    today: Callable[[], date] | None, now: Callable[[], datetime] | None
) -> tuple[Callable[[], datetime] | None, Callable[[], date]]:
    """The clocks of a caller of the rules, as ``(now, today)``, from what the caller got.

    With ``today`` the caller keeps it, and it has an instant only when ``now`` was given too:
    a clock that gives only the day makes the rules compare days. Without ``today`` the day
    is the day of the instant, and the instant is ``now`` or the real time in UTC.
    """
    if today is not None:
        return now, today
    instant = now or (lambda: datetime.now(UTC))
    return instant, lambda: instant().date()


def _deadline_passed(opportunity: Opportunity, today: date, now: datetime | None) -> bool:
    """With the instant of the deadline and a clock that gives the instant, the rule is the one
    of the opportunity module (WBS-5.1): an application is accepted only while ``now`` is
    before the deadline. Without one of the two, the days are compared, and the deadline day
    still counts."""
    if opportunity.closes_at is not None and now is not None:
        return now >= opportunity.closes_at
    return bool(opportunity.deadline and opportunity.deadline < today)


def _blockers(opportunity: Opportunity, today: date, now: datetime | None = None) -> list[str]:
    blockers = []
    if opportunity.status != "open":
        blockers.append("not_open")
    if _deadline_passed(opportunity, today, now):
        blockers.append("deadline_passed")
    return blockers


def accepts_applications(
    opportunity: Opportunity, today: date, now: datetime | None = None
) -> bool:
    """Open status, and no deadline or a deadline that has not passed (D-10.3-06).

    The one rule for the blockers of the verdict and for the chatbot tools.
    """
    return not _blockers(opportunity, today, now)


def evaluate(
    opportunity: Opportunity, profile: Profile, today: date, now: datetime | None = None
) -> Evaluation:
    """Plus requirements never change the verdict."""
    results = [check(r, profile) for r in opportunity.requirements]
    blockers = _blockers(opportunity, today, now)

    evaluation = Evaluation(opportunity, Verdict.ELIGIBLE, results, blockers)
    if blockers or evaluation.unmet:
        verdict = Verdict.NOT_ELIGIBLE
    elif evaluation.cannot_check:
        verdict = Verdict.CANNOT_CHECK
    else:
        return evaluation
    return Evaluation(opportunity, verdict, results, blockers)
