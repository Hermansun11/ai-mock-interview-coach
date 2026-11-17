"""Turn a validated report into Markdown and compute the overall score in code."""

from coach.schemas import (
    DIMENSION_ORDER,
    AnswerRecord,
    DimensionName,
    FeedbackReport,
    InterviewPlan,
    QuestionFeedback,
)

DISCLAIMER = (
    "Scores are practice feedback for interview preparation. "
    "They are not a hiring recommendation and they do not estimate an offer probability. "
    "Fluent wording is not the same as technical correctness."
)

DIMENSION_LABELS = {
    DimensionName.RELEVANCE: "Relevance",
    DimensionName.SPECIFICITY: "Specificity and evidence",
    DimensionName.LOGIC: "Logic and clarity",
    DimensionName.REASONING: "Reasoning and reflection",
}


def dimension_chart_data(report: FeedbackReport) -> dict[str, float | None]:
    """Average each dimension across assessed questions; missing is never zero."""
    result = {}
    for name in DIMENSION_ORDER:
        scores = [
            row.score for item in report.question_feedback for row in item.dimensions
            if row.dimension == name and not row.cannot_fully_assess and row.score is not None
        ]
        result[DIMENSION_LABELS[name]] = round(sum(scores) / len(scores), 2) if scores else None
    return result


def finalize_report(
    report: FeedbackReport,
    *,
    plan: InterviewPlan,
    answers: list[AnswerRecord],
    role: str,
    mode: str,
) -> FeedbackReport:
    """Apply program-owned scoring rules. Raise ValueError when references are invalid."""
    if mode not in {"live", "offline_demo"}:
        raise ValueError("generation mode is invalid")
    by_question = _answers_for_questions(answers)
    ordered: list[QuestionFeedback] = []
    for question_id in ("Q1", "Q2", "Q3"):
        matches = [item for item in report.question_feedback if item.question_id == question_id]
        if len(matches) != 1:
            raise ValueError(f"Feedback for {question_id} is missing or duplicated")
        ordered.append(_clean_question_feedback(matches[0], plan, by_question))

    scores = [
        dimension.score
        for item in ordered
        for dimension in item.dimensions
        if not dimension.cannot_fully_assess and dimension.score is not None
    ]
    total = sum(len(item.dimensions) for item in ordered)
    overall = round(sum(scores) / len(scores), 2) if scores else None
    if mode == "offline_demo":
        note = (
            "Offline demo: questions, follow-ups, and scores were produced by local rules, "
            "not by a live model."
        )
    else:
        note = (
            "Live mode: the configured model wrote the questions and this feedback. "
            "The app checked the format and computed the overall score."
        )
    return report.model_copy(
        update={
            "role": role,
            "generation_mode": mode,
            "competency_source": plan.competency_source,
            "mode_note": note,
            "overall_score": overall,
            "assessed_dimension_count": len(scores),
            "total_dimension_count": total,
            "question_feedback": ordered,
            "disclaimer": DISCLAIMER,
        }
    )


def _answers_for_questions(answers: list[AnswerRecord]) -> dict[str, set[str]]:
    grouped: dict[str, set[str]] = {"Q1": set(), "Q2": set(), "Q3": set()}
    for record in answers:
        if record.question_id not in grouped:
            raise ValueError(f"Unknown question id on answer {record.id}")
        grouped[record.question_id].add(record.id)
    if any(not ids for ids in grouped.values()):
        raise ValueError("Every main question needs a saved answer before a report")
    return grouped


def _clean_question_feedback(
    item: QuestionFeedback,
    plan: InterviewPlan,
    answers_by_question: dict[str, set[str]],
) -> QuestionFeedback:
    question = next(question for question in plan.questions if question.id == item.question_id)
    allowed = answers_by_question[item.question_id]
    dimensions = []
    for dimension in sorted(item.dimensions, key=lambda row: DIMENSION_ORDER.index(row.dimension)):
        if dimension.answer_id not in allowed:
            raise ValueError(
                f"{item.question_id} cites {dimension.answer_id}, which is not an answer to that question"
            )
        if dimension.cannot_fully_assess:
            dimension = dimension.model_copy(update={"score": None})
        dimensions.append(dimension)
    star = item.star
    if (not question.experience_based) or question.is_hypothetical:
        star = None
    return item.model_copy(update={"dimensions": dimensions, "star": star})


def export_markdown(
    *,
    role: str,
    job_description: str,
    plan: InterviewPlan,
    answers: list[AnswerRecord],
    report: FeedbackReport,
) -> str:
    """Render a validated report. The caller passes the current session only."""
    lines: list[str] = [
        "# Mock interview practice report",
        "",
        f"> {report.disclaimer}",
        "",
        report.mode_note,
        "",
        f"**Role:** {role}",
        f"**Competency source:** {_source_label(report.competency_source)}",
    ]
    if job_description.strip():
        lines.append("**Job description:** provided for this session")
    else:
        lines.append("**Job description:** not provided")
    if report.overall_score is None:
        lines.append("**Overall score:** cannot be fully assessed")
    else:
        lines.append(f"**Overall score:** {report.overall_score} / 5")
    lines.append(
        f"**Dimensions included in the overall score:** "
        f"{report.assessed_dimension_count} of {report.total_dimension_count}. "
        "Dimensions marked cannot be fully assessed are excluded."
    )
    lines.extend(["", "## Resume highlights the plan used", ""])
    for highlight in plan.resume_highlights:
        lines.append(f"- {highlight}")
    lines.extend(["", "## Role competencies", ""])
    for competency in plan.role_competencies:
        lines.append(f"- {competency}")
    lines.extend(["", "## Summary", "", "Strengths:"])
    for item in report.summary_strengths:
        lines.append(f"- {item}")
    lines.append("")
    lines.append("Gaps:")
    for item in report.summary_weaknesses:
        lines.append(f"- {item}")

    feedback_by_id = {item.question_id: item for item in report.question_feedback}
    for question in plan.questions:
        feedback = feedback_by_id[question.id]
        lines.extend(["", f"## {question.id}", ""])
        lines.append(f"**Question:** {question.text}")
        lines.append("")
        lines.append(f"**Competency:** {question.target_competency}")
        lines.append("")
        lines.append(f"**Resume evidence:** {question.resume_evidence}")
        if question.is_hypothetical:
            lines.extend(["", "This question is hypothetical. It does not claim you did this work."])
        related = [answer for answer in answers if answer.question_id == question.id]
        for answer in related:
            label = "Follow-up answer" if answer.is_followup else "Answer"
            lines.extend(["", f"**{label} {answer.id}:** {answer.answer_text}"])
            if answer.is_followup:
                lines.extend(["", f"*Follow-up question:* {answer.question_text}"])
        lines.extend(["", "### Scores", "", "| Dimension | Score | Answer | Evidence | Suggestion |", "| --- | --- | --- | --- | --- |"])
        for dimension in feedback.dimensions:
            score = "cannot be fully assessed" if dimension.cannot_fully_assess or dimension.score is None else str(dimension.score)
            lines.append(
                "| {name} | {score} | {answer_id} | {evidence} | {suggestion} |".format(
                    name=DIMENSION_LABELS[dimension.dimension],
                    score=score,
                    answer_id=dimension.answer_id,
                    evidence=_cell(dimension.evidence),
                    suggestion=_cell(dimension.suggestion),
                )
            )
        lines.extend(["", "### Strengths", ""])
        for item in feedback.strengths:
            lines.append(f"- {item}")
        lines.extend(["", "### Gaps", ""])
        for item in feedback.weaknesses:
            lines.append(f"- {item}")
        if feedback.star is not None:
            star = feedback.star
            lines.extend(
                [
                    "",
                    "### STAR analysis",
                    "",
                    "STAR is included because this question asks about past experience.",
                    "",
                    f"- Situation: {star.situation or 'Not stated.'}",
                    f"- Task: {star.task or 'Not stated.'}",
                    f"- Action: {star.action or 'Not stated.'}",
                    f"- Result: {star.result or 'Not stated.'}",
                ]
            )
            if star.gap_notes:
                lines.append(f"- Notes: {star.gap_notes}")
        else:
            lines.extend(
                [
                    "",
                    "### STAR analysis",
                    "",
                    "STAR is not applied. This question is conceptual, technical, or hypothetical, "
                    "so a past-experience story is not required.",
                ]
            )
        lines.extend(["", "### Improvement suggestions", ""])
        for item in feedback.suggestions:
            lines.append(f"- {item}")

    lines.extend(
        [
            "",
            f"## Revised answer for {report.revised_question_id}",
            "",
            "This is the question selected as most in need of revision. "
            "Placeholders such as [add the actual metric] are intentional. "
            "The rewrite must not invent personal facts.",
            "",
            report.model_improved_answer,
            "",
        ]
    )
    return "\n".join(lines)


def _source_label(source: str) -> str:
    if source == "generic_template":
        return "Generic competency template (no job description was used to specialize the questions)"
    return "Job description pasted for this session"


def _cell(text: str) -> str:
    return " ".join(text.replace("|", "/").split())
