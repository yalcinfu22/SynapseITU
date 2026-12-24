"""What the AI search needs from other modules (WBS-8.2, D-8.2-00 to D-8.2-02).

Only interfaces. The modules that own the data implement them:
CV summaries (WBS-4.2), feature switches (WBS-2.2) and the monthly AI limit (WBS-11.1).
"""

from typing import Protocol


class CvSummaries(Protocol):
    async def text(self, student_id: str) -> str | None:
        """The skills and interests of the ready CV summary, or None."""
        ...

    async def local_text(self, student_id: str) -> str | None:
        """The whole ready CV summary, with the paragraph: only for a model on this machine."""
        ...


class FeatureSwitch(Protocol):
    async def is_on(self, feature: str) -> bool: ...


class ReservationAlreadyClaimed(Exception):
    """Another execution owns this request key, or has already settled it."""


class Allowance(Protocol):
    """Reserve a run before the work, settle it once on success, release it otherwise.

    The 14.7 data contract (data-contract.md, lines 51 and 86) gives these rules.
    """

    async def reserve(self, student_id: str, feature: str, key: str) -> str | None:
        """Claim a reservation, or return None when the limit is reached.

        Raise ReservationAlreadyClaimed for a reserved or settled request key.
        A released reservation permits a new claim with a different reservation ID.
        """
        ...

    async def settle(self, reservation: str) -> None: ...

    async def release(self, reservation: str) -> None: ...
