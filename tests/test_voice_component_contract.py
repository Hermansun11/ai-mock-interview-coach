"""The component persists its transcript only after the session closes."""

from pathlib import Path

SOURCE = (Path(__file__).resolve().parents[1] / "voice_component.py").read_text(encoding="utf-8")


def test_live_transcript_does_not_trigger_streamlit_rerun_per_turn():
    event_handler = SOURCE.split("function onEvent", 1)[1].split("async function connect", 1)[0]
    assert "input_audio_transcription.completed" in event_handler
    assert "setStateValue" not in event_handler


def test_transcript_is_submitted_once_after_connection_closes():
    submit = SOURCE.split("function submit(", 1)[1].split("function fail", 1)[0]
    assert SOURCE.count("setStateValue('result'") == 1
    assert submit.index("outbox.set") < submit.index("cleanup()") < submit.index("deliver()")


def test_voice_component_handles_microphone_and_network_loss():
    assert "inputTrack.onended = () => {" in SOURCE and "context === audioContext" in SOURCE
    assert "connection.onclose" in SOURCE and "connection.onerror" in SOURCE
    assert "stream?.getTracks()" in SOURCE and "track.stop()" in SOURCE
