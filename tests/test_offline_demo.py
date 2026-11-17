"""Offline demo rules. These tests must not call a network."""

from pathlib import Path

from coach.interview import Stage, Transition
from coach.offline_demo import OFFLINE_BANNER, build_offline_decision, build_offline_plan, build_offline_report
from coach.feedback import export_markdown
from coach.interview import InterviewController
from coach.text_rules import excerpt, word_count

ROOT = Path(__file__).resolve().parents[1]


def _read(name: str) -> str:
    return (ROOT / "samples" / name).read_text(encoding="utf-8")


def test_banner_does_not_pretend_to_be_live():
    assert "Offline demo" in OFFLINE_BANNER
    assert "not live model" in OFFLINE_BANNER


def test_no_jd_uses_a_labeled_generic_template():
    resume = _read("data_analyst_resume.txt")
    plan = build_offline_plan(resume, "Data Analyst", "")
    assert plan.competency_source == "generic_template"
    assert plan.role_competencies[0] == "Generic competency template"
    assert all(question.text.startswith("Generic competency template:") for question in plan.questions)
    assert all(not question.is_hypothetical for question in plan.questions)


def test_missing_jd_skill_becomes_one_hypothetical_question():
    analyst = build_offline_plan(_read("data_analyst_resume.txt"), "Data Analyst", _read("data_analyst_jd.txt"))
    engineer = build_offline_plan(
        _read("software_engineer_resume.txt"),
        "Software Engineer",
        _read("software_engineer_jd.txt"),
    )
    assert analyst.questions[2].is_hypothetical
    assert analyst.questions[2].text.startswith("Hypothetical:")
    assert "Spark" in analyst.questions[2].text
    assert analyst.questions[2].experience_based is False
    assert "percent" in analyst.questions[0].resume_evidence.lower()
    assert engineer.questions[2].is_hypothetical
    assert "Kubernetes" in engineer.questions[2].text
    assert analyst.competency_source == "job_description"
    custom = build_offline_plan(_read("data_analyst_resume.txt"), "Product Analyst", "")
    assert custom.competency_source == "generic_template"
    assert len(custom.questions) == 3


def test_offline_flow_skips_a_sufficient_answer_and_exports_a_labeled_report():
    resume = _read("data_analyst_resume.txt")
    jd = _read("data_analyst_jd.txt")
    controller = InterviewController()
    controller.set_offline(True)
    controller.confirm_materials(resume, "Data Analyst", jd)
    controller.set_plan(build_offline_plan(resume, "Data Analyst", jd))

    controller.submit_answer("I built it.")
    decision = build_offline_decision(controller)
    assert decision.should_follow_up is True
    assert controller.resolve_answer(decision) == Transition.FOLLOW_UP
    assert controller.state.question_index == 0

    sufficient = (
        "I owned the weekly ticket pull because the team needed a stable number, "
        "so I filtered 90 days and the open backlog moved from 100 tickets to 82 tickets."
    )
    assert word_count(sufficient) >= 28
    controller.submit_answer(sufficient)
    decision = build_offline_decision(controller)
    assert decision.should_follow_up is False
    assert controller.resolve_answer(decision) == Transition.NEXT_QUESTION

    controller.submit_answer(sufficient)
    decision = build_offline_decision(controller)
    assert decision.should_follow_up is False
    controller.resolve_answer(decision)

    controller.submit_answer("I do not have experience with Spark.")
    decision = build_offline_decision(controller)
    assert decision.user_lacks_experience is True
    assert decision.should_follow_up is False
    assert controller.resolve_answer(decision) == Transition.REPORT

    controller.set_report(build_offline_report(controller))
    state = controller.state
    assert state.stage == Stage.DONE
    assert state.report is not None
    assert state.report.generation_mode == "offline_demo"
    assert "[add the actual metric]" in state.report.model_improved_answer
    by_id = {item.question_id: item for item in state.report.question_feedback}
    assert by_id["Q1"].star is not None
    assert by_id["Q3"].star is None
    markdown = export_markdown(
        role=state.role,
        job_description=state.job_description,
        plan=state.plan,
        answers=state.answers,
        report=state.report,
    )
    assert "not by a live model" in markdown
    assert 3 <= len(state.answers) <= 6


def test_followup_quotes_answer_and_feedback_cites_exact_saved_text():
    controller = InterviewController()
    resume = _read("data_analyst_resume.txt")
    controller.confirm_materials(resume, "Data Analyst", "")
    controller.set_plan(build_offline_plan(resume, "Data Analyst", ""))
    assert controller.state.plan.questions[2].resume_evidence in controller.state.plan.questions[2].text
    controller.submit_answer("I used a cohort query.")
    decision = build_offline_decision(controller)
    assert "I used a cohort query." in decision.follow_up_question
    controller.resolve_answer(decision)
    controller.submit_answer("I checked 25 records.")
    controller.resolve_answer(build_offline_decision(controller))
    for _ in range(2):
        controller.submit_answer("I do not have experience with this.")
        controller.resolve_answer(build_offline_decision(controller))
        if controller.state.pending_followup:
            controller.submit_answer("I would inspect a small sample first.")
            controller.resolve_answer(build_offline_decision(controller))
    report = build_offline_report(controller)
    for item in report.question_feedback:
        for row in item.dimensions:
            answer = next(a for a in controller.state.answers if a.id == row.answer_id)
            assert "Excerpt: " + excerpt(answer.answer_text, 160) in row.evidence
    assert "cohort query" not in report.question_feedback[0].dimensions[0].evidence


def test_sample_pdf_plan_quotes_complete_experience_bullets():
    from coach.resume_parser import parse_pdf

    resume = parse_pdf((ROOT / 'samples/data_analyst_resume.pdf').read_bytes()).text
    plan = build_offline_plan(resume, 'Data Analyst', '')
    expected = {
        'Built a weekly SQL dashboard for support tickets and cut the open backlog by 18 percent over two quarters.',
        'Defined an activation metric with product partners and ran an A/B test on the welcome email, lifting 14-day activation from 22 percent to 27 percent.',
        'Used Python pandas to reconcile invoice exports when the warehouse table and the billing file disagreed.',
    }
    assert set(plan.resume_highlights[:3]) == expected
    assert all(question.resume_evidence in expected for question in plan.questions if not question.is_hypothetical)


def test_excerpt_truncates_only_at_sentence_or_word_boundaries():
    assert excerpt('A complete sentence. More words follow here.', 30) == 'A complete sentence.…'
    text = 'Each unusuallylongword stays whole when quoted'
    shortened = excerpt(text, 28)
    assert shortened == 'Each unusuallylongword…'
    assert len(shortened) <= 28
    assert excerpt('short text', 30) == 'short text'
