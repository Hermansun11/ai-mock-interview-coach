"""Language settings must not rewrite an ongoing or completed interview."""

from types import SimpleNamespace
import app
from coach.product_models import CandidateProfile


class State(dict):
    __getattr__ = dict.__getitem__
    __setattr__ = dict.__setitem__


def test_language_change_updates_only_unstarted_profile(monkeypatch):
    profile = CandidateProfile(resume_text="Example candidate experience " * 5, company_name="Example", role_name="Analyst", mode="simulation")
    state = State(ui_language="en", profile=profile, research="old brief", realtime_secret="", interview_session_id="one")
    monkeypatch.setattr(app.st, "session_state", state)
    app._language_changed()
    assert state.profile.language == "en"
    assert state.research is None
    state.realtime_secret = "temporary"
    state.ui_language = "zh"
    state.research = "retained"
    app._language_changed()
    assert state.profile.language == "en"
    assert state.research == "retained"


def test_language_locked_until_interview_result(monkeypatch):
    state = State(realtime_secret="temporary", interview_session_id="one")
    monkeypatch.setattr(app.st, "session_state", state)
    assert app._language_locked()
    state["realtime_interview_one"] = {"result": {"turns": []}}
    assert not app._language_locked()
    state.realtime_secret = ""
    assert not app._language_locked()
