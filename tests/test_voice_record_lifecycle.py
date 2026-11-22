from copy import deepcopy

import app
from coach.product_models import CandidateProfile, InterviewReview
from coach.voice_review import prepare_transcript, review_fingerprint
from streamlit.testing.v1 import AppTest
from tests.test_voice_review import TURNS, fake_review


PROFILE = CandidateProfile(
    resume_text="Sample analytical experience. " * 5,
    company_name="Example",
    role_name="Analyst",
    mode="simulation",
)


def terminal(**changes):
    return {
        "interview_id": "interview",
        "attempt_id": "attempt",
        "snapshot_id": "attempt",
        "reason": "interrupted",
        "turns": deepcopy(TURNS),
        "incomplete": True,
        **changes,
    }


def test_terminal_delivery_is_idempotent_and_conflict_preserves_first_record(monkeypatch):
    class State(dict):
        __getattr__ = dict.__getitem__
        __setattr__ = dict.__setitem__

    state = State(interview_session_id="interview", voice_attempt_id="attempt", session_records=[])
    monkeypatch.setattr(app.st, "session_state", state)
    app._sync_component_record(PROFILE, terminal(attempt_id="stale"))
    assert state.session_records == []
    app._sync_component_record(PROFILE, terminal(delivery=1))
    app._sync_component_record(PROFILE, terminal(delivery=2))
    assert len(state.session_records) == 1
    assert state.voice_acknowledgement == {"status": "saved", "snapshot_id": "attempt"}
    app._sync_component_record(PROFILE, terminal(turns=[*TURNS, {"speaker": "candidate", "text": "Extra"}]))
    assert state.voice_acknowledgement["status"] == "conflict"
    assert state.session_records[0]["turns"] == TURNS

    state.session_records.clear()
    state.voice_acknowledgement = None
    app._sync_component_record(PROFILE, terminal(reason="cancelled", turns=[]))
    assert state.session_records == []
    assert state.voice_acknowledgement == {"status": "cancelled", "snapshot_id": "attempt"}
    app._sync_component_record(PROFILE, terminal())
    assert state.session_records == []


def test_review_fingerprint_tracks_order_content_and_job_context():
    base = dict(company="Example", role="Analyst", mode="simulation", language="zh", job_description="SQL", turns=TURNS)
    fingerprint = review_fingerprint(base)
    assert fingerprint == review_fingerprint(dict(reversed(list(base.items()))))
    for changes in (
        {"turns": list(reversed(TURNS))},
        {"turns": [*TURNS, {"speaker": "candidate", "text": "New answer"}]},
        {"language": "en"}, {"mode": "training"}, {"role": "Engineer"},
        {"company": "New employer"}, {"job_description": "Python"},
    ):
        assert fingerprint != review_fingerprint({**base, **changes})


def test_partial_turn_stays_in_record_but_is_excluded_from_review():
    turns = [*TURNS, {"speaker": "candidate", "text": "Unfinished answer", "final": False}]
    assert prepare_transcript(turns) == prepare_transcript(TURNS)


def test_records_page_never_uses_legacy_or_stale_review_for_render_or_export():
    review = InterviewReview.model_validate(fake_review())
    initial = dict(id="interview", company="Example", role="Analyst", mode="simulation", turns=TURNS)
    old_key = ("interview", review_fingerprint(initial))
    current = {**initial, "turns": [*TURNS, {"speaker": "candidate", "text": "Third answer"}]}
    page = AppTest.from_string("import app\napp._records_page()")
    page.session_state["ui_language"] = "zh"
    page.session_state["session_records"] = [current]
    page.session_state["interview_reviews"] = {"interview": review, old_key: review}
    page.run()
    assert not page.exception
    assert [button.label for button in page.button] == ["生成改善建议"]
    assert len(page.get("download_button")) == 1

    page.session_state["session_records"] = [initial]
    page.run()
    assert not page.exception
    assert not page.button
    assert len(page.get("download_button")) == 2
