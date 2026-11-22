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
    assert transcription["model"] == "gpt-transcribe"
    assert transcription["languages"] == ["zh"]
    # Transcription prompts can be echoed as candidate speech. The language
    # hint is sufficient; interviewer language rules stay in session instructions.
    assert "prompt" not in transcription
    vad = session["audio"]["input"]["turn_detection"]
    assert vad["type"] == "semantic_vad"
    assert vad["eagerness"] == "low"
    assert vad["create_response"] is False
    assert vad["interrupt_response"] is False
    assert session["audio"]["output"]["voice"] == "coral"
    assert result.value == "temporary"


def test_push_to_talk_disables_automatic_turn_detection(monkeypatch):
    resource = SecretResource()
    client = SimpleNamespace(realtime=SimpleNamespace(client_secrets=resource))
    monkeypatch.setattr("coach.openai_service._client", lambda settings: client)
    create_realtime_credential(
        OpenAIProductSettings(api_key="secret"),
        instructions="Interview safely.",
        push_to_talk=True,
    )
    audio_input = resource.payload["session"]["audio"]["input"]
    assert audio_input["turn_detection"] is None
    assert audio_input["transcription"]["languages"] == ["zh"]
    assert "prompt" not in audio_input["transcription"]


def test_english_session_uses_english_speech_and_transcription(monkeypatch):
    resource = SecretResource()
    client = SimpleNamespace(realtime=SimpleNamespace(client_secrets=resource))
    monkeypatch.setattr("coach.openai_service._client", lambda settings: client)
    create_realtime_credential(OpenAIProductSettings(api_key="test"), instructions="Interview", language="en", push_to_talk=True)
    session = resource.payload["session"]
    assert "speak and write in English" in session["instructions"]
    assert session["audio"]["input"]["transcription"]["languages"] == ["en"]
    assert session["audio"]["input"]["turn_detection"] is None
    assert "prompt" not in session["audio"]["input"]["transcription"]
