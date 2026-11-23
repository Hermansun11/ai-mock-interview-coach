"""User-facing errors must explain recovery without exposing submitted data."""

import pytest
from tests.support import streamlit_app, RESUME


@pytest.mark.parametrize("language", ["zh", "en"])
@pytest.mark.parametrize("field,value,expected_zh,expected_en", [
    ("role_name", "  ", "请填写准备面试的岗位", "Enter your target role"),
    ("company_name", "", "请填写目标公司名称", "Enter the name of your target company"),
    ("resume_text", "", "请先上传简历", "Upload your resume"),
    ("resume_text", "简历", "简历内容较少", "Your resume needs more detail"),
    ("role_name", "x" * 161, "160 个字符以内", "160 characters or fewer"),
    ("company_name", "x" * 121, "120 个字符以内", "120 characters or fewer"),
    ("job_description", "x" * 30001, "30000 个字符以内", "30000 characters or fewer"),
])
def test_profile_errors_are_localized_and_recoverable(language, field, value, expected_zh, expected_en):
    page = streamlit_app()
    page.run()
    page.radio(key="ui_language").set_value(language).run()
    page.text_area(key="resume_text").set_value(RESUME)
    page.text_input(key="company_name").set_value("Example")
    page.text_input(key="role_name").set_value("Analyst")
    controls = page.text_area if field in {"resume_text", "job_description"} else page.text_input
    controls(key=field).set_value(value)
    label = "确认面试资料" if language == "zh" else "Confirm interview details"
    next(b for b in page.button if b.label == label).click().run()
    assert not page.exception
    assert len(page.error) == 1
    message = page.error[0].value
    assert (expected_zh if language == "zh" else expected_en) in message
    assert "CandidateProfile" not in message and "errors.pydantic.dev" not in message
    assert "input_value" not in message and "string_too_" not in message
    controls = page.text_area if field in {"resume_text", "job_description"} else page.text_input
    assert controls(key=field).value == value
    controls(key=field).set_value(RESUME if field == "resume_text" else "Updated")
    next(b for b in page.button if b.label == label).click().run()
    assert not page.exception and not page.error
    assert page.session_state["profile"] is not None


def test_all_missing_fields_are_reported_together():
    page = streamlit_app().run()
    next(b for b in page.button if b.label == "确认面试资料").click().run()
    assert len(page.error) == 3
    assert not page.exception


@pytest.mark.parametrize("language", ["zh", "en"])
def test_service_errors_are_safe_and_specific(monkeypatch, language):
    import app
    monkeypatch.setattr(app.st, "session_state", {"ui_language": language})
    for status, code, expected_zh, expected_en in [
        (401, None, "验证访问权限", "verify access"),
        (403, None, "服务权限", "check access"),
        (429, "insufficient_quota", "额度不足", "insufficient quota"),
        (429, "rate_limit_exceeded", "请求较多", "too many requests"),
        (503, None, "暂时不可用", "temporarily unavailable"),
    ]:
        error = RuntimeError("private resume and key must not appear")
        error.status_code, error.code = status, code
        message = app._provider_error(error, "操作未完成，请重试。", "Please try again.")
        assert (expected_zh if language == "zh" else expected_en) in message
        assert "private resume" not in message
    assert ("超时" if language == "zh" else "too long") in app._provider_error(TimeoutError(), "", "")
    assert ("检查网络" if language == "zh" else "Check your connection") in app._provider_error(ConnectionError(), "", "")


@pytest.mark.parametrize("reason,fragment", [
    ("quota", "额度不足"), ("rate_limit", "请求较多"),
    ("access", "服务权限"), ("service", "暂时不可用"),
    ("expired", "已失效"), ("handshake", "检查网络"),
])
def test_voice_failure_screen_keeps_a_way_to_exit(monkeypatch, reason, fragment):
    import app
    from tests.test_research_workflow import prepared
    from tests.test_resume_lifecycle import button
    page, _, _, sign = prepared(monkeypatch)
    button(page, "跳过面经").click().run()
    button(page, "初始化安全语音连接").click().run()
    interview = page.session_state["interview_session_id"]
    attempt = page.session_state["voice_attempt_id"]
    page.session_state[f"realtime_interview_{interview}"] = {"connection_failure": {
        "interview_id": interview, "attempt_id": attempt, "reason": reason,
    }}
    page.run()
    assert not page.exception
    assert any(fragment in warning.value for warning in page.warning)
    assert sign.call_count == 1, "rendering an error must not make a new service request"
    expected = "问题解决后重新连接" if reason in {"quota", "access"} else "重新连接语音服务"
    assert any(b.label == expected for b in page.button)
    # A late callback from an old attempt must not replace this attempt's status.
    page.session_state[f"realtime_interview_{interview}"] = {"connection_failure": {
        "interview_id": interview, "attempt_id": "old-attempt", "reason": reason,
    }}
    page.run()
    assert not any(fragment in warning.value for warning in page.warning)


@pytest.mark.parametrize("name,data", [("broken.png", b"not an image"), ("empty.jpg", b"")])
def test_broken_image_is_rejected_before_sending_to_ai(monkeypatch, name, data):
    from unittest.mock import Mock
    import app
    from tests.test_resume_lifecycle import setup_page, upload
    ocr = Mock()
    monkeypatch.setattr(app, "parse_resume_image", ocr)
    page = setup_page(monkeypatch)
    upload(page, name, data, "image/png")
    assert not page.exception
    assert page.error
    assert not any(b.label == "使用 OpenAI 识别图片简历" for b in page.button)
    assert not ocr.called


def test_image_resolution_and_disguised_formats_are_rejected(monkeypatch):
    from io import BytesIO
    from PIL import Image
    from coach.resume_parser import parse_resume_upload
    from tests.support import resume_image_bytes
    disguised = BytesIO()
    Image.new("RGB", (4, 4)).save(disguised, format="GIF")
    result = parse_resume_upload(disguised.getvalue(), "resume.png")
    assert result.error and not result.needs_vision
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 5)
    result = parse_resume_upload(resume_image_bytes(), "large.png")
    assert "resolution" in result.error and not result.needs_vision
