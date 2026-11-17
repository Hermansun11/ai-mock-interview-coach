"""Interview state machine: quota, skip, and retry."""

import pytest

from coach.errors import InterviewStateError
from coach.interview import InterviewController, Stage, Transition
from coach.schemas import FollowUpDecision
from tests.support import RESUME, ask_followup, manual_plan, sample_report, skip_followup, started


def test_three_questions_without_followups_then_report():
    controller = started()
    for expected in (0, 1, 2):
        assert controller.state.question_index == expected
        assert controller.state.stage == Stage.WAITING_FOR_ANSWER
        controller.submit_answer(f"Answer {expected} covers the question with a concrete result.")
        assert controller.state.question_index == expected
        assert controller.state.stage == Stage.ANSWER_ANALYSIS
        move = controller.resolve_answer(skip_followup())
        if expected < 2:
            assert move == Transition.NEXT_QUESTION
        else:
            assert move == Transition.REPORT
    assert [item.id for item in controller.state.answers] == ["A1", "A2", "A3"]
    assert controller.state.stage == Stage.REPORT_GENERATION


def test_one_followup_then_next_question_blocks_a_second():
    controller = started()
    controller.submit_answer("I improved it a lot.")
    move = controller.resolve_answer(ask_followup())
    assert move == Transition.FOLLOW_UP
    assert controller.state.question_index == 0
    assert controller.state.followups_used["Q1"] == 1
    assert controller.state.stage == Stage.WAITING_FOR_ANSWER
    controller.submit_answer("The backlog moved from 100 open tickets to 82.")
    move = controller.resolve_answer(ask_followup("Tell me even more about the same project in new words."))
    assert move == Transition.NEXT_QUESTION
    assert controller.state.question_index == 1
    assert controller.state.followups_used["Q1"] == 1
    assert [item.id for item in controller.state.answers] == ["A1", "A1.1"]


def test_sufficient_answer_skips_followup():
    controller = started()
    controller.submit_answer("I owned the SQL extract and the backlog fell by 18 percent.")
    move = controller.resolve_answer(skip_followup())
    assert move == Transition.NEXT_QUESTION
    assert controller.state.followups_used["Q1"] == 0
    assert controller.state.pending_followup is None


def test_no_experience_is_not_pressed_unless_the_followup_is_hypothetical():
    controller = started()
    controller.submit_answer("I have no experience with that kind of project.")
    pressing = FollowUpDecision(
        should_follow_up=True,
        missing_information="Still wants a story.",
        follow_up_question="Walk me through the project you just said you did not do.",
        rationale="This would press the candidate.",
        user_lacks_experience=False,
        hypothetical=False,
    )
    move = controller.resolve_answer(pressing)
    assert move == Transition.NEXT_QUESTION
    assert controller.state.followups_used["Q1"] == 0

    controller.submit_answer("I do not have experience with the activation test.")
    hypothetical = FollowUpDecision(
        should_follow_up=True,
        missing_information="No past project was described.",
        follow_up_question="How would you design the first test?",
        rationale="Convert the gap into one hypothetical.",
        user_lacks_experience=True,
        hypothetical=True,
    )
    move = controller.resolve_answer(hypothetical)
    assert move == Transition.FOLLOW_UP
    assert controller.state.pending_followup is not None
    assert controller.state.pending_followup.text.startswith("Hypothetical:")
    assert controller.state.question_index == 1


def test_duplicate_followup_does_not_consume_quota():
    controller = started()
    question = controller.current_question().text
    controller.submit_answer("Something short.")
    move = controller.resolve_answer(ask_followup(question))
    assert move == Transition.NEXT_QUESTION
    assert controller.state.followups_used["Q1"] == 0
    assert controller.state.question_index == 1


def test_retry_does_not_duplicate_or_skip_an_answer():
    controller = started()
    controller.submit_answer("First saved answer.")
    controller.mark_error("The model request timed out.")
    assert controller.state.stage == Stage.ANSWER_ANALYSIS
    assert controller.state.question_index == 0
    assert [item.answer_text for item in controller.state.answers] == ["First saved answer."]
    with pytest.raises(InterviewStateError):
        controller.submit_answer("A second copy that must be rejected.")
    assert len(controller.state.answers) == 1
    controller.resolve_answer(skip_followup())
    assert [item.id for item in controller.state.answers] == ["A1"]
    assert controller.state.question_index == 1
    assert controller.state.error is None


def test_failed_plan_keeps_materials_and_does_not_start_questions():
    controller = InterviewController()
    controller.confirm_materials(RESUME, "Data Analyst", "")
    bad = manual_plan().model_copy(
        update={
            "questions": [
                manual_plan().questions[0].model_copy(
                    update={"resume_evidence": "This sentence is not in the resume."}
                ),
                *manual_plan().questions[1:],
            ]
        }
    )
    with pytest.raises(ValueError):
        controller.set_plan(bad)
    assert controller.state.stage == Stage.PLAN_GENERATION
    assert controller.state.plan is None
    assert controller.state.resume_text == RESUME.strip()
    assert controller.state.answers == []
    controller.mark_error("Plan validation failed.")
    assert controller.state.question_index == 0


def test_report_failure_keeps_the_transcript():
    controller = started()
    for _ in range(3):
        controller.submit_answer("A complete enough practice answer with a result of 18 percent.")
        controller.resolve_answer(skip_followup())
    assert controller.state.stage == Stage.REPORT_GENERATION
    saved = list(controller.state.answers)
    controller.mark_error("Report generation failed.")
    assert controller.state.answers == saved
    assert controller.state.stage == Stage.REPORT_GENERATION
    broken = sample_report()
    broken.question_feedback[0].dimensions[0].answer_id = "A9"
    with pytest.raises(ValueError):
        controller.set_report(broken)
    assert controller.state.stage == Stage.REPORT_GENERATION
    assert controller.state.report is None
    controller.set_report(sample_report())
    assert controller.state.stage == Stage.DONE
    assert [item.id for item in controller.state.answers] == [item.id for item in saved]


def test_mode_can_change_until_a_plan_is_saved():
    controller = InterviewController()
    controller.set_offline(False)
    controller.confirm_materials(RESUME, "Data Analyst", "")
    controller.set_offline(True)
    assert controller.state.offline is True
    assert controller.state.stage == Stage.PLAN_GENERATION
    controller.set_plan(manual_plan())
    with pytest.raises(InterviewStateError):
        controller.set_offline(False)


def test_empty_answer_and_short_resume_are_rejected():
    controller = started()
    with pytest.raises(InterviewStateError):
        controller.submit_answer("   ")
    assert controller.state.answers == []
    assert controller.state.stage == Stage.WAITING_FOR_ANSWER
    fresh = InterviewController()
    with pytest.raises(InterviewStateError):
        fresh.confirm_materials("too short", "Data Analyst", "")
    with pytest.raises(InterviewStateError):
        fresh.confirm_materials(RESUME, "  ", "")
    assert fresh.state.stage == Stage.MATERIALS
