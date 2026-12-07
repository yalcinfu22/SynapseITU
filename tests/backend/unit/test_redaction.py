"""Contact data is removed from a free text before it goes to an AI provider (NFR-07).

The function is best effort: it knows e-mail addresses and phone numbers, not names. The
data in these tests is synthetic.
"""

from app.redaction import REMOVED, remove_contacts


def test_e_mail_addresses_and_phone_numbers_are_removed_and_other_numbers_stay():
    removed = [
        "ayse.yilmaz@mail.example",
        "a_b+lab@cs.uni.example",
        "+90 212 555 01 01",
        "+90 (212) 555-01-01",
        "+905325550102",
        "+1-202-555-0100",
        "0212 555 01 01",
        "(0212) 555 01 01",
        "0532 555 01 02",
        "05325550102",
    ]
    for value in removed:
        text = remove_contacts(f"Ask the lab: {value}. Python is needed.")
        assert text == f"Ask the lab: {REMOVED}. Python is needed.", value

    kept = [
        "Deadline 2026-12-31, start 01.02.2027 at 14:00.",
        "Interviews 01.12.2026 - 15.12.2026, room 5204.",
        "Years 2019, 2020, 2021 and 2026-2027.",
        "Grade 3.00 of 4.00, 240 ECTS, 10 000 TL, C++ and C#.",
        "Course BLG 411E, Python 3.12.1, 0.75 to 0.85 FTE.",
        "Record 550e8400-e29b-41d4-a716-446655440000.",
        "Görüntü işleme için 2+2 yıl, %50 burs.",
    ]
    for text in kept:
        assert remove_contacts(text) == text
