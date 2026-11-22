"""Voice configuration is checked at the credential request boundary."""

import pytest

from tests.test_research_workflow import prepared
from tests.test_resume_lifecycle import button


@pytest.mark.parametrize(("env_voice", "secret_voice", "expected"), [
    ("  echo ", "sage", "echo"),
    (" ", " cedar ", "cedar"),
    (None, "", "verse"),
])
def test_configured_voice_beats_random_and_secrets_follow_environment(monkeypatch, env_voice, secret_voice, expected):
    monkeypatch.delenv("OPENAI_REALTIME_VOICE", raising=False)
    if env_voice is not None:
        monkeypatch.setenv("OPENAI_REALTIME_VOICE", env_voice)
    choices = []
    import app

    def choose(voices):
        choices.append(voices)
        return "verse"

    monkeypatch.setattr(app.random, "choice", choose)
    page, _, _, sign = prepared(monkeypatch)
    page.session_state["openai_secret_voice"] = secret_voice
    button(page, "跳过面经").click().run()
    button(page, "初始化安全语音连接").click().run()
    assert sign.call_args.kwargs["session"]["audio"]["output"]["voice"] == expected
    assert len(choices) == int(not (env_voice or "").strip() and not secret_voice.strip())


def test_invalid_voice_is_rejected_before_signing(monkeypatch):
    monkeypatch.setenv("OPENAI_REALTIME_VOICE", "not-a-preset")
    page, _, _, sign = prepared(monkeypatch)
    button(page, "跳过面经").click().run()
    button(page, "初始化安全语音连接").click().run()
    assert not sign.called
    assert any("OPENAI_REALTIME_VOICE" in alert.value for alert in page.error)


def test_nested_and_legacy_secrets_are_read_and_endpoint_stays_fixed(monkeypatch):
    from types import SimpleNamespace
    import app

    class Session(dict):
        __setattr__ = dict.__setitem__

    state = Session()
    monkeypatch.setattr(app, "st", SimpleNamespace(
        secrets={
            "mockmate": {"OPENAI_REALTIME_VOICE": "marin", "OPENAI_TEXT_MODEL": " nested-model "},
            "OPENAI_REALTIME_VOICE": "cedar",
            "OPENAI_REALTIME_MODEL": "legacy-realtime",
            "OPENAI_BASE_URL": "https://secret.invalid",
        },
        session_state=state,
    ))
    monkeypatch.setenv("OPENAI_BASE_URL", "https://environment.invalid")
    for name in app.SECRET_FIELDS:
        monkeypatch.delenv(name, raising=False)
    app._load_secret_defaults()
    settings = app._settings()
    assert settings.voice == "marin"
    assert settings.text_model == "nested-model"
    assert settings.realtime_model == "legacy-realtime"
    assert settings.base_url == "https://api.openai.com/v1"
