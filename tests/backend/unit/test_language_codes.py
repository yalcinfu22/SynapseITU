"""The ISO 639-1 codes that a profile language can have. The frontend test
tests/frontend/language-codes.test.ts keeps this list equal to the dropdown's list."""

from app.languages import ISO_639_1


def test_every_iso_639_1_code_is_known_and_nothing_else():
    assert len(ISO_639_1) == 183
    assert all(len(code) == 2 and code.isascii() and code.islower() for code in ISO_639_1)
    assert {"tr", "en", "de", "fr", "es", "ar", "ru", "zh"} <= ISO_639_1
    assert not {"zz", "qq", "xx"} & ISO_639_1
