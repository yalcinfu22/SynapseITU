"""PDF content validation and bounded text extraction (FR-71)."""

from io import BytesIO

import pytest
from pypdf import PdfReader, PdfWriter

from app.profiles.cv_pdf import (
    MAX_CV_BYTES,
    MAX_CV_PAGES,
    MAX_CV_TEXT_CHARS,
    CvPdfError,
    PypdfTextExtractor,
)


def make_stream(content: bytes) -> bytes:
    return f"<< /Length {len(content)} >>\nstream\n".encode("ascii") + content + b"\nendstream"


def make_pdf(*page_texts: str) -> bytes:
    """Build a synthetic PDF with real text and Unicode mappings."""
    characters = sorted(set("".join(page_texts)) | {" "})

    codes = {char: ord(char) for char in characters if ord(char) < 128}

    non_ascii = [char for char in characters if ord(char) >= 128]

    for index, char in enumerate(non_ascii, start=128):
        codes[char] = index

    mappings = "\n".join(
        f"<{code:02X}> <{char.encode('utf-16-be').hex().upper()}>" for char, code in codes.items()
    )

    cmap = (
        "/CIDInit /ProcSet findresource begin\n"
        "12 dict begin\n"
        "begincmap\n"
        "/CIDSystemInfo << /Registry (Adobe) "
        "/Ordering (UCS) /Supplement 0 >> def\n"
        "/CMapName /FixtureUnicode def\n"
        "/CMapType 2 def\n"
        "1 begincodespacerange\n"
        "<00> <FF>\n"
        "endcodespacerange\n"
        f"{len(codes)} beginbfchar\n"
        f"{mappings}\n"
        "endbfchar\n"
        "endcmap\n"
        "CMapName currentdict /CMap defineresource pop\n"
        "end\n"
        "end\n"
    ).encode("ascii")

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"",
        (
            b"<< /Type /Font /Subtype /Type1 "
            b"/BaseFont /Helvetica "
            b"/Encoding /WinAnsiEncoding "
            b"/ToUnicode 4 0 R >>"
        ),
        make_stream(cmap),
    ]

    page_refs = []

    for page_text in page_texts:
        page_id = len(objects) + 1
        stream_id = page_id + 1

        page_refs.append(f"{page_id} 0 R")

        page = (
            "<< /Type /Page /Parent 2 0 R "
            "/MediaBox [0 0 612 792] "
            "/Resources << /Font << /F1 3 0 R >> >> "
            f"/Contents {stream_id} 0 R >>"
        )

        objects.append(page.encode("ascii"))

        encoded_text = bytes(codes[char] for char in page_text).hex().upper()

        content = (f"BT /F1 12 Tf 72 720 Td <{encoded_text}> Tj ET").encode("ascii")

        objects.append(make_stream(content))

    kids = " ".join(page_refs)

    objects[1] = (f"<< /Type /Pages /Count {len(page_refs)} /Kids [{kids}] >>").encode("ascii")

    result = bytearray(b"%PDF-1.4\n")
    offsets = [0]

    for object_id, body in enumerate(objects, start=1):
        offsets.append(len(result))

        result.extend(f"{object_id} 0 obj\n".encode("ascii"))
        result.extend(body)
        result.extend(b"\nendobj\n")

    xref_offset = len(result)

    result.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))

    result.extend(b"0000000000 65535 f \n")

    for offset in offsets[1:]:
        result.extend(f"{offset:010d} 00000 n \n".encode("ascii"))

    result.extend(
        (
            f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n"
        ).encode("ascii")
    )

    return bytes(result)


@pytest.fixture
def extractor():
    return PypdfTextExtractor()


def test_extracts_text_from_valid_pdf(extractor):
    content = make_pdf("Computer Engineering Python SQL")

    result = extractor.extract(content)

    assert "Computer Engineering" in result
    assert "Python" in result
    assert "SQL" in result


def test_extracts_multiple_pages_in_document_order(
    extractor,
):
    content = make_pdf(
        "First page Python",
        "Second page Research",
    )

    result = extractor.extract(content)

    assert "First page Python" in result
    assert "Second page Research" in result

    assert result.index("First page") < result.index("Second page")


@pytest.mark.parametrize("page_text", ["", "   "])
def test_rejects_pdf_without_meaningful_text(
    extractor,
    page_text,
):
    content = make_pdf(page_text)

    with pytest.raises(CvPdfError) as error:
        extractor.extract(content)

    assert error.value.code == "pdf_no_text"


def test_rejects_pdf_without_pages(extractor):
    content = make_pdf()

    with pytest.raises(CvPdfError) as error:
        extractor.extract(content)

    assert error.value.code == "pdf_no_text"


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"This is an ordinary text file.",
        b"\x89PNG\r\n\x1a\nFake image",
        b"%PDF-1.7\nInvalid document\n%%EOF",
    ],
)
def test_rejects_invalid_pdf_content(
    extractor,
    content,
):
    with pytest.raises(CvPdfError) as error:
        extractor.extract(content)

    assert error.value.code == "invalid_pdf"


@pytest.mark.parametrize(
    "password",
    ["fixture-password", ""],
)
def test_rejects_encrypted_pdf(
    extractor,
    password,
):
    original = make_pdf("Python")

    writer = PdfWriter(clone_from=PdfReader(BytesIO(original)))

    writer.encrypt(
        password,
        algorithm="RC4-128",
    )

    buffer = BytesIO()
    writer.write(buffer)

    with pytest.raises(CvPdfError) as error:
        extractor.extract(buffer.getvalue())

    assert error.value.code == "encrypted_pdf"


def test_maximum_cv_size_is_ten_megabytes():
    assert MAX_CV_BYTES == 10_000_000


def test_accepts_file_at_configured_size_limit(
    extractor,
    monkeypatch,
):
    content = make_pdf("Python")

    monkeypatch.setattr(
        "app.profiles.cv_pdf.MAX_CV_BYTES",
        len(content),
    )

    assert "Python" in extractor.extract(content)


def test_rejects_oversized_file_before_parsing(
    extractor,
    monkeypatch,
):
    def unexpected_parser(*args, **kwargs):
        pytest.fail("Oversized file reached PDF parser.")

    monkeypatch.setattr(
        "app.profiles.cv_pdf.PdfReader",
        unexpected_parser,
    )

    content = b"%PDF-1.7\n" + bytes(MAX_CV_BYTES)

    with pytest.raises(CvPdfError) as error:
        extractor.extract(content)

    assert error.value.code == "pdf_too_large"


def test_parser_failure_does_not_expose_private_data(
    extractor,
    monkeypatch,
):
    def failing_parser(*args, **kwargs):
        raise ValueError("Private document text: example@example.test")

    monkeypatch.setattr(
        "app.profiles.cv_pdf.PdfReader",
        failing_parser,
    )

    with pytest.raises(CvPdfError) as error:
        extractor.extract(make_pdf("Python"))

    assert error.value.code == "invalid_pdf"

    assert "example@example.test" not in str(error.value)


def test_default_page_limit():
    assert MAX_CV_PAGES == 20


def test_default_extracted_text_limit():
    assert MAX_CV_TEXT_CHARS == 100_000


def test_accepts_document_at_page_limit(extractor):
    content = make_pdf(*["Python"] * MAX_CV_PAGES)

    result = extractor.extract(content)

    assert result.count("Python") == MAX_CV_PAGES


def test_rejects_document_above_page_limit(extractor):
    content = make_pdf(*["Python"] * (MAX_CV_PAGES + 1))

    with pytest.raises(CvPdfError) as error:
        extractor.extract(content)

    assert error.value.code == "pdf_too_many_pages"


def test_page_limit_checked_before_text_extraction(
    extractor,
    monkeypatch,
):
    class UnexpectedPage:
        def extract_text(self):
            pytest.fail("Extraction started above the page limit.")

    class OversizedReader:
        is_encrypted = False
        pages = [UnexpectedPage() for _ in range(MAX_CV_PAGES + 1)]

    monkeypatch.setattr(
        "app.profiles.cv_pdf.PdfReader",
        lambda *args, **kwargs: OversizedReader(),
    )

    with pytest.raises(CvPdfError) as error:
        extractor.extract(make_pdf("Python"))

    assert error.value.code == "pdf_too_many_pages"


def test_accepts_text_at_character_limit(
    extractor,
    monkeypatch,
):
    monkeypatch.setattr(
        "app.profiles.cv_pdf.MAX_CV_TEXT_CHARS",
        6,
    )

    assert extractor.extract(make_pdf("Python")) == "Python"


def test_rejects_text_above_character_limit(
    extractor,
    monkeypatch,
):
    monkeypatch.setattr(
        "app.profiles.cv_pdf.MAX_CV_TEXT_CHARS",
        5,
    )

    with pytest.raises(CvPdfError) as error:
        extractor.extract(make_pdf("Python"))

    assert error.value.code == "pdf_text_too_large"


def test_text_limit_applies_across_all_pages(
    extractor,
    monkeypatch,
):
    monkeypatch.setattr(
        "app.profiles.cv_pdf.MAX_CV_TEXT_CHARS",
        8,
    )

    with pytest.raises(CvPdfError) as error:
        extractor.extract(make_pdf("Python", "SQL"))

    assert error.value.code == "pdf_text_too_large"


def test_text_limit_includes_page_separators(
    extractor,
    monkeypatch,
):
    monkeypatch.setattr(
        "app.profiles.cv_pdf.MAX_CV_TEXT_CHARS",
        11,
    )

    result = extractor.extract(make_pdf("Python", "SQL"))

    assert result == "Python\n\nSQL"
    assert len(result) == 11


def test_stops_extracting_after_text_limit_exceeded(
    extractor,
    monkeypatch,
):
    monkeypatch.setattr(
        "app.profiles.cv_pdf.MAX_CV_TEXT_CHARS",
        5,
    )

    class FirstPage:
        def extract_text(self):
            return "Python"

    class UnexpectedPage:
        def extract_text(self):
            pytest.fail("Extraction continued above the text limit.")

    class OversizedTextReader:
        is_encrypted = False
        pages = [
            FirstPage(),
            UnexpectedPage(),
        ]

    monkeypatch.setattr(
        "app.profiles.cv_pdf.PdfReader",
        lambda *args, **kwargs: OversizedTextReader(),
    )

    with pytest.raises(CvPdfError) as error:
        extractor.extract(make_pdf("Python"))

    assert error.value.code == "pdf_text_too_large"


def test_preserves_turkish_and_english_text(extractor):
    original = "İstanbul Üniversitesi Bilgisayar Mühendisliği araştırma çalışması Python SQL"

    assert extractor.extract(make_pdf(original)) == original
