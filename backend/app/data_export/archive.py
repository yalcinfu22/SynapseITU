"""The zip file of a data export (#140): readable files and a README in Turkish and English.

Readable means: field names in words, dates in ISO 8601, titles in place of internal ids.
JSON keeps the nested values (for example the status history of an application); CSV gives
the same list as a table for a spreadsheet, with nested values as JSON text.
"""

import csv
import io
import json
import zipfile
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID


@dataclass(frozen=True)
class Description:
    tr: str
    en: str


@dataclass(frozen=True)
class ExportFile:
    name: str
    content: bytes
    description: Description


# Areas whose module has no exporter yet. The README names them as "not exported yet".
PENDING_AREAS: tuple[Description, ...] = (
    Description(
        "CV dosyanız ve CV özetiniz (WBS-3.1, WBS-4.2)",
        "Your CV file and CV summary (WBS-3.1, WBS-4.2)",
    ),
    Description(
        "Kredi hareketleriniz ve aylık yapay zekâ hakkınız (WBS-11.1)",
        "Your credit transactions and monthly AI allowance (WBS-11.1)",
    ),
    Description(
        "Bildirimleriniz ve bildirim tercihleriniz (WBS-12.1)",
        "Your notifications and notification preferences (WBS-12.1)",
    ),
    Description(
        "Yapay zekâ çalıştırmalarınız: özellik, tarih ve durum (WBS-8.2, WBS-15.3)",
        "Your AI runs: feature, date and state (WBS-8.2, WBS-15.3)",
    ),
    Description(
        "Sohbet asistanı konuşmalarınız: sistem bunları kalıcı olarak saklamıyor (WBS-10.3)",
        "Your chatbot conversations: the system does not store them permanently (WBS-10.3)",
    ),
    Description(
        "Gizlediğiniz fırsatlar (#139)",
        "Opportunities you hid (#139)",
    ),
)

_NEVER = Description(
    "Parola özetleri, oturum ve doğrulama anahtarları, diğer gizli değerler; başka kullanıcıların "
    "kişisel verileri; vektör gömmeleri (embeddings); yönetici denetim kayıtları ve sizi "
    "şikâyet edenlerin kimliği.",
    "Password hashes, session and verification tokens, other secrets; personal data of other "
    "users; vector embeddings; admin audit entries and the identity of anyone who reported you.",
)


def readable(value: Any) -> Any:
    """A JSON value: dates in ISO 8601, ids as text."""
    if isinstance(value, datetime | date):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, Mapping):
        return {str(k): readable(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [readable(v) for v in value]
    return value


def json_file(name: str, data: Any, description: Description) -> ExportFile:
    text = json.dumps(readable(data), ensure_ascii=False, indent=2)
    return ExportFile(name, (text + "\n").encode(), description)


def csv_file(name: str, rows: Sequence[Mapping[str, Any]], description: Description) -> ExportFile:
    """One row per item; the columns are the keys of the first row."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    columns = list(rows[0]) if rows else []
    writer.writerow(columns)
    for row in rows:
        writer.writerow(_cell(row.get(column)) for column in columns)
    # The byte order mark lets spreadsheet programs read Turkish letters correctly.
    return ExportFile(name, out.getvalue().encode("utf-8-sig"), description)


# A spreadsheet reads a cell that starts with one of these as a formula (CSV injection, OWASP).
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r", "\n")


def _cell(value: Any) -> str:
    value = readable(value)
    if value is None:
        return ""
    if isinstance(value, dict | list):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, str):
        return _as_text(value)
    return str(value)


def _as_text(text: str) -> str:
    """A text that a spreadsheet shows as text, never runs as a formula.

    A leading apostrophe makes the cell text. Leading spaces are skipped first, because some
    programs trim them before they read the cell. Only CSV changes: JSON keeps the original.
    """
    return "'" + text if text.lstrip(" ").startswith(_FORMULA_START) else text


def list_files(
    stem: str, rows: Sequence[Mapping[str, Any]], description: Description
) -> list[ExportFile]:
    """A list as JSON and CSV, or no file when the list is empty."""
    if not rows:
        return []
    return [
        json_file(f"{stem}.json", rows, description),
        csv_file(f"{stem}.csv", rows, description),
    ]


def readme(files: Iterable[ExportFile], created_at: datetime) -> str:
    files = list(files)
    stamp = created_at.isoformat(timespec="seconds")

    def section(
        title: str, intro: str, list_title: str, pending_title: str, never_title: str, lang: str
    ) -> list[str]:
        lines = [title, "=" * len(title), "", intro, "", list_title]
        lines += [f"- {f.name}: {getattr(f.description, lang)}" for f in files] or ["-"]
        lines += ["", pending_title]
        lines += [f"- {getattr(area, lang)}" for area in PENDING_AREAS]
        lines += ["", never_title, getattr(_NEVER, lang), ""]
        return lines

    lines = [f"SynapseITU · {stamp}", ""]
    lines += section(
        "TÜRKÇE",
        "Bu dosya, SynapseITU'nun sizin hakkınızda tuttuğu verilerin bir kopyasıdır. "
        "JSON dosyaları tüm ayrıntıları, CSV dosyaları aynı listeleri tablo olarak içerir. "
        "Tarihler ISO 8601 biçimindedir (UTC). CSV dosyalarında =, +, -, @ veya bir sekme ile "
        "başlayan metinlerin önünde bir kesme işareti (') vardır: tablo programı bunları formül "
        "olarak çalıştırmaz. JSON dosyalarında metinler değişmeden yer alır.",
        "Dosyalar:",
        "Henüz dışa aktarılmayan alanlar:",
        "Bu dosyada asla yer almayanlar:",
        "tr",
    )
    lines += section(
        "ENGLISH",
        "This file is a copy of the data that SynapseITU holds about you. The JSON files have "
        "every detail; the CSV files have the same lists as tables. Dates are in ISO 8601 (UTC). "
        "In the CSV files, a text that starts with =, +, -, @ or a tab has an apostrophe (') in "
        "front, so a spreadsheet does not run it as a formula. The JSON files keep the texts "
        "unchanged.",
        "Files:",
        "Not exported yet:",
        "Never in this file:",
        "en",
    )
    return "\n".join(lines)


def build_archive(files: Sequence[ExportFile], created_at: datetime) -> bytes:
    buffer = io.BytesIO()
    stamp = created_at.timetuple()[:6]
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        entries = [("README.txt", readme(files, created_at).encode())]
        entries += [(f.name, f.content) for f in files]
        for name, content in entries:
            info = zipfile.ZipInfo(name, date_time=stamp)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, content)
    return buffer.getvalue()
