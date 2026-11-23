"""Exercise the actual preparation page and stale OCR callbacks."""

from pathlib import Path

import pytest

import app
from tests.support import streamlit_app


SAMPLES = Path(__file__).resolve().parents[1] / "samples"
EDITED = "My edited resume describes analytics projects and several years of SQL experience. " * 2


def setup_page(monkeypatch):
    monkeypatch.setattr(app, "_load_secret_defaults", lambda: None)
    return streamlit_app().run()


def upload(page, name, content, mime="application/pdf"):
    return page.get("file_uploader")[0].upload(name, content, mime).run()


def button(page, label):
    return next(widget for widget in page.button if widget.label == label)


def confirm(page):
    page.text_input(key="company_name").set_value("Sample Company")
    page.text_input(key="role_name").set_value("Analyst")
    return button(page, "确认面试资料").click().run()


@pytest.mark.parametrize("name", ["data_analyst_resume.pdf", "software_engineer_resume.pdf"])
def test_remove_reupload_and_new_interview_use_fresh_attachment(monkeypatch, name):
    page = setup_page(monkeypatch)
    content = (SAMPLES / name).read_bytes()
    upload(page, name, content)
    original = page.text_area(key="resume_text").value
    assert len(original) > 80
    page.text_area(key="resume_text").set_value(EDITED).run()
    assert page.text_area(key="resume_text").value == EDITED
    page.get("file_uploader")[0].clear().run()
    assert page.session_state["resume_attachment"] is None
    assert page.text_area(key="resume_text").value == ""
    confirm(page)
    assert page.session_state["profile"] is None
    upload(page, name, content)
    assert page.text_area(key="resume_text").value == original
    confirm(page)
    assert page.session_state["profile"].resume_filename == name

    page.session_state["session_records"] = [{"id": "finished", "turns": []}]
    button(page, "重新填写面试资料").click().run()
    assert page.session_state["resume_attachment"] is None
    assert page.session_state["profile"] is None
    assert page.text_area(key="resume_text").value == ""
    assert page.session_state["session_records"] == [{"id": "finished", "turns": []}]
    upload(page, name, content)
    assert page.text_area(key="resume_text").value == original
    assert not page.exception


def test_keep_as_plain_text_detaches_file_and_preserves_edits(monkeypatch):
    page = setup_page(monkeypatch)
    name = "data_analyst_resume.pdf"
    upload(page, name, (SAMPLES / name).read_bytes())
    page.text_area(key="resume_text").set_value(EDITED)
    button(page, "保留为纯文本并移除附件").click().run()
    assert page.session_state["resume_attachment"] is None
    assert page.get("file_uploader")[0].value is None
    assert page.text_area(key="resume_text").value == EDITED
    confirm(page)
    assert page.session_state["profile"].resume_text == EDITED.strip()
    assert page.session_state["profile"].resume_filename == ""


@pytest.mark.parametrize("change", ["remove", "same-file", "replacement", "edit"])
def test_ocr_completion_does_not_overwrite_new_attachment_or_draft(monkeypatch, change):
    from tests.support import resume_image_bytes
    old_image, new_image = resume_image_bytes(), resume_image_bytes("blue")
    page = setup_page(monkeypatch)
    upload(page, "old.png", old_image, "image/png")

    def delayed_ocr(settings, *, data, filename):
        assert (data, filename) == (old_image, "old.png")
        if change == "edit":
            app.st.session_state.resume_draft = EDITED
            app.st.session_state.resume_text = EDITED
        else:
            app._detach_resume()
            if change == "same-file":
                app._load_resume_upload(old_image, "old.png", "fresh-upload")
            if change == "replacement":
                app._load_resume_upload(new_image, "new.png", "fresh-upload")
        return "STALE OCR RESULT"

    monkeypatch.setattr(app, "parse_resume_image", delayed_ocr)
    button(page, "使用 OpenAI 识别图片简历").click().run()
    assert not page.exception
    assert page.text_area(key="resume_text").value == (EDITED if change == "edit" else "")
    assert "STALE OCR RESULT" not in page.session_state["resume_draft"]


def test_leaving_preparation_page_does_not_remove_attachment_or_draft(monkeypatch):
    page = setup_page(monkeypatch)
    name = "data_analyst_resume.pdf"
    upload(page, name, (SAMPLES / name).read_bytes())
    page.text_area(key="resume_text").set_value(EDITED).run()
    page.radio(key="page").set_value("记录").run()
    page.radio(key="page").set_value("AI 面试").run()
    assert page.session_state["resume_attachment"].filename == name
    assert page.text_area(key="resume_text").value == EDITED
    assert page.get("file_uploader")[0].value is None
    button(page, "移除附件").click().run()
    assert page.session_state["resume_attachment"] is None
    assert page.text_area(key="resume_text").value == ""



@pytest.mark.parametrize("had_attachment", [False, True])
def test_legacy_draft_migration_releases_unverified_old_attachments(monkeypatch, had_attachment):
    monkeypatch.setattr(app, "_load_secret_defaults", lambda: None)
    page = streamlit_app()
    page.session_state["resume_text"] = EDITED
    page.session_state["session_records"] = [{"id": "finished", "turns": []}]
    if had_attachment:
        page.session_state["resume_bytes"] = b"old bytes"
        page.session_state["resume_filename"] = "old.pdf"
        page.session_state["resume_signature"] = "old signature"
    page.run()
    assert not page.exception
    assert page.text_area(key="resume_text").value == ("" if had_attachment else EDITED)
    assert page.session_state["resume_attachment"] is None
    assert page.session_state["session_records"] == [{"id": "finished", "turns": []}]
    assert all(key not in page.session_state for key in ("resume_bytes", "resume_filename", "resume_signature", "resume_result"))
