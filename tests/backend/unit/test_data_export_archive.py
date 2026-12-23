"""Regression for the bilingual data-export README when chat history is persisted."""

import io
import zipfile
from datetime import UTC, datetime

from app.data_export.archive import build_archive


def test_chat_conversations_are_listed_as_pending_without_claiming_non_storage():
    content = build_archive([], datetime(2026, 12, 23, tzinfo=UTC))
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        assert archive.namelist() == ["README.txt"]
        readme = archive.read("README.txt").decode()

    assert "- Sohbet asistanı konuşmalarınız (WBS-10.3)" in readme.splitlines()
    assert "- Your chatbot conversations (WBS-10.3)" in readme.splitlines()
    assert "kalıcı olarak saklamıyor" not in readme
    assert "does not store them permanently" not in readme
