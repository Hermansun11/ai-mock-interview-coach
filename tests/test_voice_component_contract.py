"""Static contract checks for the stateful WebRTC component."""

from pathlib import Path

SOURCE = (Path(__file__).resolve().parents[1] / "voice_component.py").read_text(encoding="utf-8")


def test_live_transcript_does_not_trigger_streamlit_rerun_per_turn():
    save_turn = SOURCE.split("function saveTurn", 1)[1].split("function microphoneTrack", 1)[0]

    assert "turns.push(turn)" in save_turn
    assert "setStateValue" not in save_turn


def test_transcript_is_submitted_once_when_user_stops():
    stop_handler = SOURCE.split("stop.onclick", 1)[1].split("mute.onclick", 1)[0]

    assert "setStateValue('result'" in stop_handler
    assert "turns:[...turns]" in stop_handler


def test_voice_component_recovers_microphone_and_network():
    assert "response.done" in SOURCE
    assert "disconnectedTimer" in SOURCE
    assert "inputTrack.onended" in SOURCE
