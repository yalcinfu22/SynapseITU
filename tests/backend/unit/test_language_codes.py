"""The ISO 639-1 codes of the backend and of the frontend dropdown are the same list."""

import re
from pathlib import Path

from app.languages import ISO_639_1

FRONTEND = Path(__file__).resolve().parents[3] / "frontend" / "src" / "lib" / "languages.ts"


def test_the_backend_and_the_frontend_know_the_same_language_codes():
    source = FRONTEND.read_text(encoding="utf-8")
    listed = source.split("export const LANGUAGE_CODES = [")[1].split("] as const")[0]
    frontend = re.findall(r'"([a-z]{2})"', listed)
    assert len(frontend) == len(set(frontend)) == 183
    assert set(frontend) == ISO_639_1


def test_common_languages_are_known():
    assert {"tr", "en", "de", "fr", "es", "ar", "ru", "zh"} <= ISO_639_1
    assert "zz" not in ISO_639_1
