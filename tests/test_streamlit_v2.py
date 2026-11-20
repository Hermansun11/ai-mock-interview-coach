"""Streamlit-level smoke tests for the redesigned product shell."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parents[1] / "app.py"


def test_setup_page_has_required_product_inputs():
    app = AppTest.from_file(APP, default_timeout=10).run()

    assert not app.exception
    assert len(app.get("file_uploader")) == 1
    assert {widget.key for widget in app.text_input} >= {"company_name", "role_name"}
    assert {widget.key for widget in app.text_area} >= {"resume_text", "job_description"}
    mode = next(widget for widget in app.radio if widget.key == "interview_mode_label")
    assert len(mode.options) == 2


def test_navigation_has_no_settings_page_or_api_key_fields():
    app = AppTest.from_file(APP, default_timeout=10).run()
    navigation = next(widget for widget in app.radio if widget.key == "page")

    assert len(navigation.options) == 2
    keys = {widget.key for widget in app.text_input}
    assert "settings_api_key" not in keys
    assert "firecrawl_api_key" not in keys
