"""Realtime session safety configuration."""

from types import SimpleNamespace

from coach.openai_service import create_realtime_credential
from coach.product_models import OpenAIProductSettings


class SecretResource:
    def __init__(self):
        self.payload = None

    def create(self, **payload):
        self.payload = payload
        return SimpleNamespace(model_dump=lambda: {"value": "temporary", "expires_at": 123})


def test_realtime_uses_speaker_safe_vad_and_selected_voice(monkeypatch):
    resource = SecretResource()
    client = SimpleNamespace(realtime=SimpleNamespace(client_secrets=resource))
    monkeypatch.setattr("coach.openai_service._client", lambda settings: client)
    settings = OpenAIProductSettings(api_key="secret", realtime_model="gpt-realtime", voice="coral")

    result = create_realtime_credential(settings, instructions="Interview safely.")

    session = resource.payload["session"]
    assert "所有面试官语音和文字输出必须使用简体中文" in session["instructions"]
    assert "不得切换到阿拉伯语、韩语" in session["instructions"]
    transcription = session["audio"]["input"]["transcription"]
    assert transcription["model"] == "gpt-4o-mini-transcribe"
    assert transcription["language"] == "zh"
    assert "简体中文" in transcription["prompt"]
    vad = session["audio"]["input"]["turn_detection"]
    assert vad["type"] == "semantic_vad"
    assert vad["eagerness"] == "low"
    assert vad["interrupt_response"] is False
    assert session["audio"]["output"]["voice"] == "coral"
    assert result.value == "temporary"
