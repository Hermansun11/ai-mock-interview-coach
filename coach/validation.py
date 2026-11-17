"""Checks that go beyond field types: quotes, labels, and score references."""

import re

from coach.schemas import InterviewPlan, MainQuestion


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().lower()


def quote_in_resume(quote: str, resume: str) -> bool:
    """True when ``quote`` is a meaningful verbatim span of the resume."""
    span = normalize_ws(quote)
    source = normalize_ws(resume)
    if len(span) < 12:
        return False
    return span in source


def validate_plan_content(plan: InterviewPlan, resume: str) -> None:
    """Raise ValueError when a plan breaks evidence or labeling rules."""
    texts = [normalize_ws(question.text) for question in plan.questions]
    if len(set(texts)) != len(texts):
        raise ValueError("Main questions must not repeat each other")
    for question in plan.questions:
        _validate_question(question, resume)


def _validate_question(question: MainQuestion, resume: str) -> None:
    if question.is_hypothetical:
        if not question.text.lower().startswith("hypothetical:"):
            raise ValueError(f"{question.id} is hypothetical but the question text does not start with 'Hypothetical:'")
        blob = f"{question.text} {question.resume_evidence}".lower()
        markers = (
            "not in the resume",
            "does not appear",
            "does not show",
            "no resume evidence",
            "resume does not",
        )
        if not any(marker in blob for marker in markers):
            raise ValueError(
                f"{question.id} must state that the resume does not show this experience"
            )
        if question.experience_based:
            raise ValueError(f"{question.id} is hypothetical and cannot be marked as past experience")
        return
    if not quote_in_resume(question.resume_evidence, resume):
        raise ValueError(
            f"{question.id} resume_evidence must be a verbatim span of at least 12 characters from the resume"
        )
