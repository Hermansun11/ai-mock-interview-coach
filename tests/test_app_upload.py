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
    session.resume_attachment = None
    monkeypatch.setattr(app, "st", SimpleNamespace(session_state=session))
    parser = Mock(side_effect=[ParseResult("first resume", []), ParseResult("other resume", [])])
    monkeypatch.setattr(app, "parse_resume_upload", parser)
    # The upload identity and filename are unchanged; only the file bytes differ.
    app._load_resume_upload(b"PDF first", "same.pdf", "fixture")
    assert session.resume_draft == "first resume"
    session.resume_draft = "user edits"
    app._load_resume_upload(b"PDF first", "same.pdf", "fixture")
    assert session.resume_draft == "user edits"
    app._load_resume_upload(b"PDF other", "same.pdf", "fixture")
    assert session.resume_draft == "other resume"
    assert parser.call_count == 2


def test_progress_tracks_main_questions_followup_and_report():
    from app import interview_progress
    from coach.interview import InterviewController, Stage
    from tests.support import started

    assert interview_progress(InterviewController())[0] == 0
    controller = started()
    assert "question 1 of 3" in interview_progress(controller)[1]
    controller.state.question_index = 1
    controller.state.pending_followup = object()
    fraction, label = interview_progress(controller)
    assert fraction == 1 / 3
    assert "question 2 of 3 · follow-up" in label
    controller.state.stage = Stage.REPORT_GENERATION
    assert interview_progress(controller)[0] == 1
    controller.state.stage = Stage.DONE
    assert "Report ready" in interview_progress(controller)[1]
