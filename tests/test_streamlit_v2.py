"""Streamlit-level smoke tests for the redesigned product shell."""

from streamlit.testing.v1 import AppTest
from tests.support import streamlit_app


def test_draft_controls_wait_for_browser_restore():
    app = AppTest.from_string("import app\napp.main()").run()
    assert not app.text_input
    assert not app.get("file_uploader")
    app.session_state["browser_workspace"] = {"restored": {
        "available": True, "workspace": {"resume_text": "Restored draft", "company_name": "Saved company"},
    }}
    app.run()
    assert app.text_area(key="resume_text").value == "Restored draft"
    assert app.text_input(key="company_name").value == "Saved company"


def test_setup_page_has_required_product_inputs():
    app = streamlit_app().run()

    assert not app.exception
    assert len(app.get("file_uploader")) == 1
    assert {widget.key for widget in app.text_input} >= {"company_name", "role_name"}
    assert {widget.key for widget in app.text_area} >= {"resume_text", "job_description"}
    assert not any(widget.key == "interview_mode_label" for widget in app.radio)

    app.text_area(key="resume_text").set_value("Sample analytics and SQL experience. " * 5)
    app.text_input(key="company_name").set_value("Example")
    app.text_input(key="role_name").set_value("Analyst")
    next(button for button in app.button if button.label == "确认面试资料").click().run()
    assert not any(widget.key == "interview_mode_label" for widget in app.radio)

    next(button for button in app.button if button.label == "跳过面经").click().run()
    mode = next(widget for widget in app.radio if widget.key == "interview_mode_label")
    assert mode.options == ["模拟模式", "训练模式"]


def test_navigation_has_no_settings_page_or_api_key_fields():
    app = streamlit_app().run()
    navigation = next(widget for widget in app.radio if widget.key == "page")

    assert len(navigation.options) == 2
    keys = {widget.key for widget in app.text_input}
    assert "settings_api_key" not in keys
    assert "firecrawl_api_key" not in keys
