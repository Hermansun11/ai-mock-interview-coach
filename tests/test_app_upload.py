"""Regression: same-name, same-size replacement PDFs must refresh the preview."""

from types import SimpleNamespace
from unittest.mock import Mock

import app
from coach.resume_parser import ParseResult


class Session(dict):
    __getattr__ = dict.__getitem__
    __setattr__ = dict.__setitem__


def test_changed_pdf_bytes_refresh_preview_and_unchanged_bytes_keep_edits(monkeypatch):
    session = Session()
    monkeypatch.setattr(app, "st", SimpleNamespace(session_state=session))
    parser = Mock(side_effect=[ParseResult("first resume", []), ParseResult("other resume", [])])
    monkeypatch.setattr(app, "parse_pdf", parser)
    # Filename is deliberately irrelevant; both uploads have equal byte length.
    app._load_uploaded_pdf(b"PDF first")
    assert session.resume_draft == "first resume"
    session.resume_draft = "user edits"
    app._load_uploaded_pdf(b"PDF first")
    assert session.resume_draft == "user edits"
    app._load_uploaded_pdf(b"PDF other")
    assert session.resume_draft == "other resume"
    assert parser.call_count == 2
