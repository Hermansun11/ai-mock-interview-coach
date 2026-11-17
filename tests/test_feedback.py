"""Program-owned scores and Markdown export."""

from coach.feedback import export_markdown
from coach.interview import Stage
from coach.schemas import DimensionName
from tests.support import manual_plan, sample_report, skip_followup, started


def _finished(offline: bool = False):
    controller = started(hypothetical=True, offline=offline, jd="Apache Spark is required.")
    for _ in range(3):
        controller.submit_answer("I built the weekly SQL view and the open backlog fell by 18 percent.")
        controller.resolve_answer(skip_followup())
    return controller


def test_overall_score_ignores_unassessed_dimensions_and_model_overall():
    controller = _finished()
    report = controller.set_report(sample_report(reasoning_abstain=True, fake_overall=5))
    assert report is None
    final = controller.state.report
    assert final is not None
    reasoning = [
        item
        for item in final.question_feedback[2].dimensions
        if item.dimension == DimensionName.REASONING
    ][0]
    assert reasoning.cannot_fully_assess
    assert reasoning.score is None
    # Q1 four scores of 4, Q2 four scores of 2, Q3 three scores of 3. Reasoning on Q3 is excluded.
    assert final.overall_score == round((4 * 4 + 2 * 4 + 3 * 3) / 11, 2)
    assert final.assessed_dimension_count == 11
    assert final.overall_score != 5


def test_star_is_removed_for_hypothetical_questions():
    controller = _finished()
    controller.set_report(sample_report())
    final = controller.state.report
    assert final is not None
    by_id = {item.question_id: item for item in final.question_feedback}
    assert by_id["Q1"].star is not None
    assert by_id["Q3"].star is None
    assert controller.state.plan is not None
    assert controller.state.plan.questions[2].is_hypothetical


def test_markdown_export_labels_limits_and_keeps_answers():
    controller = _finished(offline=True)
    controller.set_report(sample_report(reasoning_abstain=True))
    state = controller.state
    assert state.plan is not None and state.report is not None
    markdown = export_markdown(
        role=state.role,
        job_description=state.job_description,
        plan=state.plan,
        answers=state.answers,
        report=state.report,
    )
    assert "Offline demo" in markdown
    assert "not by a live model" in markdown
    assert "not a hiring recommendation" in markdown
    assert "cannot be fully assessed" in markdown
    assert "[add the actual metric]" in markdown
    assert "A1" in markdown and "A2" in markdown and "A3" in markdown
    assert "STAR is not applied" in markdown
    assert "STAR is included" in markdown
    assert state.stage == Stage.DONE


def test_dimension_chart_averages_only_assessed_scores():
    from coach.feedback import dimension_chart_data

    report = sample_report(reasoning_abstain=True)
    data = dimension_chart_data(report)
    assert list(data) == ["Relevance", "Specificity and evidence", "Logic and clarity", "Reasoning and reflection"]
    assert data["Relevance"] == 3
    assert data["Reasoning and reflection"] == 3
    for item in report.question_feedback:
        for row in item.dimensions:
            row.cannot_fully_assess = True
    assert all(value is None for value in dimension_chart_data(report).values())
