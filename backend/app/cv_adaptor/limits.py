"""Resource limits for standalone CV adaptation (WBS-4.1, NFR-23)."""

import json
import math
from collections.abc import Sequence

from app.eligibility.models import Requirement

# Keep aligned with the private PDF extraction contract in PR #114.
MAX_CV_TEXT_CHARS = 100_000
MAX_REQUIREMENTS = 100
MAX_CANDIDATES = 256
MAX_EVIDENCE_ITEMS = 128
MAX_EVIDENCE_ASSOCIATIONS = 512
MAX_REQUIREMENT_ID_CHARS = 128
MAX_REQUIREMENT_LABEL_CHARS = 1_024
MAX_THRESHOLD_STRING_CHARS = 256
MAX_THRESHOLD_ITEMS = 64
MAX_THRESHOLD_DEPTH = 8
MAX_THRESHOLD_NODES = 256
MAX_REQUIREMENT_SNAPSHOT_BYTES = 64_000
MAX_PROMPT_BYTES = 24_000


def _validate_threshold(value: object) -> None:
    """Bound nested JSON values before serialization or digest creation."""

    pending = [(value, 0)]
    nodes = 0

    while pending:
        item, depth = pending.pop()
        nodes += 1

        if nodes > MAX_THRESHOLD_NODES or depth > MAX_THRESHOLD_DEPTH:
            raise ValueError("Requirement threshold exceeds processing limit.")

        if isinstance(item, str):
            if len(item) > MAX_THRESHOLD_STRING_CHARS:
                raise ValueError("Requirement threshold exceeds string limit.")

        elif isinstance(item, dict):
            if len(item) > MAX_THRESHOLD_ITEMS:
                raise ValueError("Requirement threshold exceeds collection limit.")

            for key, child in item.items():
                if not isinstance(key, str):
                    raise ValueError("Unsupported requirement threshold value.")
                pending.append((key, depth + 1))
                pending.append((child, depth + 1))

        elif isinstance(item, list):
            if len(item) > MAX_THRESHOLD_ITEMS:
                raise ValueError("Requirement threshold exceeds collection limit.")
            pending.extend((child, depth + 1) for child in item)

        elif type(item) is int:
            if item.bit_length() > 64:
                raise ValueError("Requirement threshold exceeds numeric limit.")

        elif type(item) is float:
            if not math.isfinite(item):
                raise ValueError("Unsupported requirement threshold value.")

        elif item is not None and type(item) is not bool:
            raise ValueError("Unsupported requirement threshold value.")


def validate_input_limits(
    cv_text: str,
    requirements: Sequence[Requirement],
) -> None:
    """Reject oversized inputs before local evidence preparation."""

    if len(cv_text) > MAX_CV_TEXT_CHARS:
        raise ValueError("CV text exceeds processing limit.")

    if len(requirements) > MAX_REQUIREMENTS:
        raise ValueError("Too many requirements for one adaptation.")

    # Include list brackets and commas in the complete snapshot budget.
    snapshot_bytes = 2

    for index, requirement in enumerate(requirements):
        if len(requirement.id) > MAX_REQUIREMENT_ID_CHARS:
            raise ValueError("Requirement identifier exceeds processing limit.")

        if len(requirement.label) > MAX_REQUIREMENT_LABEL_CHARS:
            raise ValueError("Requirement label exceeds processing limit.")

        _validate_threshold(requirement.threshold)

        if not math.isfinite(requirement.weight):
            raise ValueError("Unsupported requirement weight.")

        # Each item is structurally bounded before serialization. Use the
        # same representation as requirements_digest, including local fields.
        serialized = json.dumps(
            requirement.model_dump(mode="json"),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )

        snapshot_bytes += len(serialized.encode("utf-8")) + (index > 0)

        if snapshot_bytes > MAX_REQUIREMENT_SNAPSHOT_BYTES:
            raise ValueError("Requirement snapshot exceeds processing limit.")


def validate_prompt_size(prompt: str) -> None:
    """Bound the serialized user payload before AI dispatch."""

    if len(prompt.encode("utf-8")) > MAX_PROMPT_BYTES:
        raise ValueError("CV Adaptor prompt exceeds processing limit.")
