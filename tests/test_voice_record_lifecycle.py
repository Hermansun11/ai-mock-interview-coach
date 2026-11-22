from copy import deepcopy

import app
from coach.product_models import CandidateProfile, InterviewReview
from coach.voice_review import legacy_review_fingerprint, prepare_transcript, review_fingerprint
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


def test_training_completion_keeps_only_temporary_turns_and_ignores_replays(monkeypatch):
    class State(dict):
        __getattr__ = dict.__getitem__
        __setattr__ = dict.__setitem__

    state = State(interview_session_id="interview", voice_attempt_id="attempt", session_records=[])
    monkeypatch.setattr(app.st, "session_state", state)
    profile = PROFILE.model_copy(update={"mode": "training"})
    turns = [*TURNS, {"speaker": "feedback", "text": "Add a metric."}]
    app._sync_component_record(profile, terminal(turns=turns, reason="ended"))
    app._sync_component_record(profile, terminal(turns=TURNS, reason="ended", delivery=2))
    assert state.session_records == []
    assert state.training_turns == turns
    assert state.voice_acknowledgement == {"status": "completed", "snapshot_id": "attempt"}


def test_timed_record_waits_for_storage_receipt_and_can_retry(monkeypatch):
    class State(dict):
        __getattr__ = dict.__getitem__
        __setattr__ = dict.__setitem__

    state = State(
        profile=PROFILE, interview_session_id="interview", voice_attempt_id="attempt",
        locked_simulation_minutes=40, browser_workspace_ready=True, session_records=[],
    )
    monkeypatch.setattr(app.st, "session_state", state)
    turns = [*TURNS, {"speaker": "candidate", "text": "What would I own?", "phase": "candidate_questions"}]
    result = terminal(turns=turns, reason="ended", target_minutes=40, duration_seconds=2415)
    app._sync_component_record(PROFILE, result)
    assert app._visible_voice_ack() is None
    assert state.session_records[0]["target_minutes"] == 40
    assert state.session_records[0]["duration_seconds"] == 2415
    assert state.session_records[0]["turns"][-1]["phase"] == "candidate_questions"

    state.browser_workspace = {"receipt": {"id": "interview", "attempt": 1, "saved": False}}
    app._receive_browser_receipt()
    assert app._visible_voice_ack()["status"] == "memory_saved"
    app._request_record_save("interview")
    app._receive_browser_receipt()  # Previous receipt still visible during rerun.
    assert app._visible_voice_ack() is None
    app._sync_component_record(PROFILE, {**result, "delivery": 2})
    state.browser_workspace = {"receipt": {"id": "interview", "attempt": 2, "saved": True}}
    app._receive_browser_receipt()
    assert app._visible_voice_ack()["status"] == "saved"
    assert len(state.session_records) == 1


def test_simulation_duration_is_optional_for_legacy_browser_records():
    from workspace_component import StoredSimulation

    record = dict(id="old", company="Example", role="Analyst", mode="simulation",
                  turns=TURNS, snapshot_fingerprint="fixture")
    legacy = StoredSimulation.model_validate(record)
    assert legacy.target_minutes is None and legacy.duration_seconds is None
    timed = StoredSimulation.model_validate({**record, "target_minutes": 10, "duration_seconds": 625})
    assert (timed.target_minutes, timed.duration_seconds) == (10, 625)


def test_restored_reviews_require_the_matching_transcript_and_original_evidence(monkeypatch):
    class State(dict):
        __getattr__ = dict.__getitem__
        __setattr__ = dict.__setitem__

    record = dict(id="one", company="Example", role="Analyst", mode="simulation",
                  turns=TURNS, snapshot_fingerprint="stable")
    invalid = {**record, "id": "two"}
    bad_evidence = fake_review()
    bad_evidence["answer_reviews"][0]["dimensions"][0]["evidence_quote"] = "Not spoken"
    stored = dict(record_id="one", transcript_version=review_fingerprint(record),
                  snapshot_fingerprint="stable", report=fake_review())
    state = State(session_records=[record, invalid], interview_reviews={}, browser_review_saves={})
    monkeypatch.setattr(app.st, "session_state", state)
    app._restore_browser_reviews([
        {**stored, "transcript_version": "old-version"},
        {**stored, "snapshot_fingerprint": "stale-snapshot"},
        {**stored, "record_id": "two", "report": bad_evidence},
        stored,
    ])
    key = ("one", review_fingerprint(record))
    assert list(state.interview_reviews) == [key]
    assert state.interview_reviews[key].summary == fake_review()["summary"]
    assert app._review_save_status(key) == "saved"


def test_report_retry_accepts_only_a_receipt_for_this_version_and_attempt(monkeypatch):
    class State(dict):
        __getattr__ = dict.__getitem__
        __setattr__ = dict.__setitem__

    key = ("interview", "version")
    state = State(browser_review_saves={})
    monkeypatch.setattr(app.st, "session_state", state)
    app._request_review_save(key)
    state.browser_workspace = {"review_receipt": {
        "id": key[0], "version": key[1], "attempt": 1, "saved": False,
    }}
    app._receive_browser_receipt()
    assert app._review_save_status(key) == "failed"
    app._request_review_save(key)
    app._receive_browser_receipt()
    assert app._review_save_status(key) == "pending"
    state.browser_workspace["review_receipt"].update(attempt=2, version="other")
    app._receive_browser_receipt()
    assert app._review_save_status(key) == "pending"
    state.browser_workspace["review_receipt"].update(version=key[1], saved=True)
    app._receive_browser_receipt()
    assert app._review_save_status(key) == "saved"


def test_partial_turn_stays_in_record_but_is_excluded_from_review():
    turns = [*TURNS, {"speaker": "candidate", "text": "Unfinished answer", "final": False}]
    assert prepare_transcript(turns) == prepare_transcript(TURNS)


def test_legacy_review_keeps_its_original_coverage_for_the_original_transcript():
    record = dict(id="old", company="Example", role="Analyst", mode="simulation", turns=deepcopy(TURNS))
    legacy_key = ("old", legacy_review_fingerprint(record))
    review = InterviewReview.model_validate(fake_review())
    page = AppTest.from_string("import app\napp._records_page()")
    page.session_state["ui_language"] = "zh"
    page.session_state["session_records"] = [record]
    page.session_state["interview_reviews"] = {legacy_key: review}
    page.session_state["review_view_key"] = legacy_key
    page.run()
    assert not page.exception
    assert len(page.get("download_button")) == 2
    assert page.session_state["review_view_key"] == ("old", review_fingerprint(record))

    # A phase marker changes scoring eligibility even with identical words.
    changed_turns = [*record["turns"][:-1], {**record["turns"][-1], "phase": "candidate_questions"}]
    page.session_state["session_records"] = [{**record, "turns": changed_turns}]
    page.run()
    assert any("转写版本已变更" in warning.value for warning in page.warning)
    assert [button.label for button in page.button] == ["生成复盘"]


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
    assert [button.label for button in page.button] == ["生成复盘"]
    assert len(page.get("download_button")) == 1

    page.session_state["session_records"] = [initial]
    page.run()
    assert not page.exception
    assert [button.label for button in page.button] == ["查看 AI 复盘"]
    assert len(page.get("download_button")) == 1
    page.button(key="open-review-interview").click().run()
    assert not page.exception
    assert page.session_state["review_view_key"] == old_key
    assert len(page.get("download_button")) == 2
    page.session_state["session_records"] = [current]
    page.run()
    assert not page.exception
    assert any("转写版本已变更" in warning.value for warning in page.warning)
    assert [button.label for button in page.button] == ["生成复盘"]
    assert len(page.get("download_button")) == 1
