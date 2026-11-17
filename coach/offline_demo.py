"""Rule-based interview steps for the labeled offline demo.

Nothing in this module calls a model. Callers must show ``OFFLINE_BANNER`` and must
not describe the result as live generation.
"""

import re

from coach.competencies import template_for_role
from coach.interview import InterviewController
from coach.schemas import (
    DimensionName,
    DimensionScore,
    FeedbackReport,
    FollowUpDecision,
    InterviewPlan,
    MainQuestion,
    QuestionFeedback,
    StarAnalysis,
)
from coach.text_rules import excerpt, lacks_experience, word_count

OFFLINE_BANNER = (
    "Offline demo mode. Questions, follow-ups, and scores on this screen are "
    "prerendered local rules for testing the flow. They are not live model output."
)

_SKILLS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Apache Spark", re.compile(r"\bSpark\b", re.I)),
    ("Kubernetes", re.compile(r"\bKubernetes\b|\bK8s\b", re.I)),
    ("Docker", re.compile(r"\bDocker\b", re.I)),
    ("SQL", re.compile(r"\bSQL\b", re.I)),
    ("Python", re.compile(r"\bPython\b")),
    ("Tableau", re.compile(r"\bTableau\b", re.I)),
    ("Power BI", re.compile(r"\bPower\s*BI\b", re.I)),
    ("dbt", re.compile(r"\bdbt\b", re.I)),
    ("Airflow", re.compile(r"\bAirflow\b", re.I)),
    ("AWS", re.compile(r"\bAWS\b")),
    ("GCP", re.compile(r"\bGCP\b|Google Cloud", re.I)),
    ("Azure", re.compile(r"\bAzure\b", re.I)),
    ("React", re.compile(r"\bReact\b")),
    ("TypeScript", re.compile(r"\bTypeScript\b", re.I)),
    ("Java", re.compile(r"\bJava\b(?!Script)", re.I)),
    ("Kafka", re.compile(r"\bKafka\b", re.I)),
    ("Terraform", re.compile(r"\bTerraform\b", re.I)),
    ("A/B testing", re.compile(r"\bA/B\b", re.I)),
    ("machine learning", re.compile(r"\bmachine learning\b|\bXGBoost\b", re.I)),
    ("CI/CD", re.compile(r"\bCI/CD\b", re.I)),
)


def build_offline_plan(resume: str, role: str, job_description: str) -> InterviewPlan:
    spans = _evidence_spans(resume)
    if not spans:
        raise ValueError(
            "Resume text does not contain a sentence long enough to quote. Add more of the resume and retry."
        )
    template = template_for_role(role)
    first, second = spans[0], spans[1] if len(spans) > 1 else spans[0]
    missing = _first_missing_skill(resume, job_description)
    has_jd = bool(job_description.strip())
    source = "job_description" if has_jd else "generic_template"
    if has_jd:
        competencies = _jd_lines(job_description)
    else:
        competencies = ["Generic competency template", *[item.name for item in template]]

    generic = not has_jd
    questions = [
        MainQuestion(
            id="Q1",
            text=_shown(
                f'Your resume says: "{first}" '
                "What did you personally do, and what result did you measure?",
                generic=generic,
            ),
            resume_evidence=first,
            is_hypothetical=False,
            target_competency=template[0].name,
            assessment_goal=template[0].goal,
            experience_based=True,
        ),
        MainQuestion(
            id="Q2",
            text=_shown(
                f'Looking at this resume line: "{second}" '
                "What choice did you make, and why was it better than the alternative you considered?",
                generic=generic,
            ),
            resume_evidence=second,
            is_hypothetical=False,
            target_competency=template[1].name,
            assessment_goal=template[1].goal,
            experience_based=True,
        ),
    ]
    if missing:
        questions.append(
            MainQuestion(
                id="Q3",
                text=(
                    f"Hypothetical: The job description asks for {missing}, which the resume does not show. "
                    f"How would you approach a first task that required {missing}, and what would you measure?"
                ),
                resume_evidence=(
                    f"No resume evidence for {missing}. The resume does not show this skill, "
                    "so the question is hypothetical."
                ),
                is_hypothetical=True,
                target_competency=missing,
                assessment_goal=f"See how the candidate would start with {missing} without pretending they already used it.",
                experience_based=False,
            )
        )
    else:
        third = template[2]
        questions.append(
            MainQuestion(
                id="Q3",
                text=_shown(
                    f'Your resume says: "{first}". {third.name}: '
                    "how would you explain the result to someone who does not know the project?",
                    generic=generic,
                ),
                resume_evidence=first,
                is_hypothetical=False,
                target_competency=third.name,
                assessment_goal=third.goal,
                experience_based=False,
            )
        )
    highlights = spans[:3]
    return InterviewPlan(
        resume_highlights=highlights,
        role_competencies=competencies,
        competency_source=source,
        questions=questions,
    )


def build_offline_decision(controller: InterviewController) -> FollowUpDecision:
    answer = controller.latest_answer().answer_text
    quota = controller.remaining_followup_quota()
    denied = lacks_experience(answer)
    question = controller.current_question()
    if quota <= 0:
        return FollowUpDecision(
            should_follow_up=False,
            missing_information="No follow-up quota remains for this main question.",
            follow_up_question="",
            rationale="The follow-up quota is already used, so the offline demo does not ask another question.",
            user_lacks_experience=denied,
            hypothetical=False,
        )
    if denied:
        if question.is_hypothetical:
            return FollowUpDecision(
                should_follow_up=False,
                missing_information="You already said this experience is missing, and the question was hypothetical.",
                follow_up_question="",
                rationale="The offline demo will not press after a hypothetical question is declined.",
                user_lacks_experience=True,
                hypothetical=False,
            )
        return FollowUpDecision(
            should_follow_up=True,
            missing_information="You indicated that you do not have this experience.",
            follow_up_question=(
                f"Hypothetical: Imagine a first task involving {question.target_competency}. "
                "What would you do first, and what result would you measure?"
            ),
            rationale="Ask one hypothetical instead of pressing for experience you do not have.",
            user_lacks_experience=True,
            hypothetical=True,
        )
    if word_count(answer) >= 28 and re.search(r"\d", answer):
        return FollowUpDecision(
            should_follow_up=False,
            missing_information="The answer includes a concrete detail and a number.",
            follow_up_question="",
            rationale="The offline sufficiency rule is met, so no follow-up is asked.",
            user_lacks_experience=False,
            hypothetical=False,
        )
    return FollowUpDecision(
        should_follow_up=True,
        missing_information="The answer does not yet include both the method and a measured result.",
        follow_up_question=(
            f'You said "{excerpt(answer, 120)}" about {question.target_competency}. '
            "Which step did you own, and how would you check its result? "
            "If you do not have the number, say what you would measure."
        ),
        rationale="Offline demo rule: a short answer without a number gets one specificity follow-up.",
        user_lacks_experience=False,
        hypothetical=False,
    )


def build_offline_report(controller: InterviewController) -> FeedbackReport:
    state = controller.state
    if state.plan is None:
        raise ValueError("Cannot build an offline report without a plan.")
    feedback: list[QuestionFeedback] = []
    averages: list[tuple[float, str]] = []
    for question in state.plan.questions:
        related = [item for item in state.answers if item.question_id == question.id]
        if not related:
            raise ValueError(f"Missing answer for {question.id}")
        combined = " ".join(item.answer_text for item in related)
        cited = related[-1]
        denied = lacks_experience(combined)
        dimensions = _score_dimensions(cited.answer_text, cited.id, lacks_experience(cited.answer_text))
        numeric = [item.score for item in dimensions if item.score is not None]
        averages.append((sum(numeric) / len(numeric) if numeric else 0.0, question.id))
        star = None
        if question.experience_based and not question.is_hypothetical and not denied:
            star = _star_from_answer(combined)
        strengths, weaknesses = _notes(dimensions, denied, question.is_hypothetical)
        strengths.append(f'Saved evidence from {cited.id}: "{excerpt(cited.answer_text, 160)}".')
        feedback.append(
            QuestionFeedback(
                question_id=question.id,
                strengths=strengths,
                weaknesses=weaknesses,
                star=star,
                dimensions=dimensions,
                suggestions=[_suggestion_for(dimensions, question.is_hypothetical)],
            )
        )
    weakest = sorted(averages, key=lambda item: (item[0], item[1]))[0][1]
    weakest_question = next(question for question in state.plan.questions if question.id == weakest)
    return FeedbackReport(
        role=state.role,
        generation_mode="offline_demo",
        competency_source=state.plan.competency_source,
        question_feedback=feedback,
        revised_question_id=weakest,
        model_improved_answer=_improved_answer(weakest_question.is_hypothetical),
        summary_strengths=[
            "You completed a full three-question practice round in offline demo mode.",
            "Answers that named a number were treated as more specific by the local rubric.",
        ],
        summary_weaknesses=[
            "Offline demo scores use length, numbers, and a few cue words. They are not a model's judgment of technical correctness.",
        ],
    )


def _shown(text: str, *, generic: bool) -> str:
    if generic:
        return f"Generic competency template: {text}"
    return text


_HEADING = re.compile(
    r"^(summary|experience|education|skills|projects?|work experience|candidate sample\b.*)$",
    re.IGNORECASE,
)


def _evidence_spans(resume: str) -> list[str]:
    """Prefer substantial resume lines over titles when choosing quotes."""
    substantial: list[str] = []
    fallback: list[str] = []
    experience: set[str] = set()
    in_experience = False
    for line in resume.splitlines():
        collapsed = " ".join(line.split())
        if _HEADING.match(collapsed):
            in_experience = collapsed.lower() in {"experience", "work experience"}
            continue
        if len(collapsed) < 20:
            continue
        bucket = substantial if len(collapsed) >= 40 else fallback
        span = excerpt(collapsed, 300)
        bucket.append(span)
        if in_experience:
            experience.add(span)
    if len(substantial) >= 2:
        substantial.sort(key=lambda line: (line in experience, bool(re.search(r"\d", line)), len(line)), reverse=True)
        return substantial
    if substantial or fallback:
        return substantial + fallback
    blob = " ".join(resume.split())
    sentences = [part.strip() for part in re.split(r"(?<=[.])\s+", blob) if len(part.strip()) >= 20]
    return [excerpt(part, 300) for part in sentences]


def _first_missing_skill(resume: str, job_description: str) -> str | None:
    if not job_description.strip():
        return None
    for name, pattern in _SKILLS:
        if pattern.search(job_description) and not pattern.search(resume):
            return name
    return None


def _jd_lines(job_description: str) -> list[str]:
    lines = []
    for raw in job_description.splitlines():
        cleaned = raw.strip(" -\t•")
        if len(cleaned) > 8:
            lines.append(cleaned)
    if lines:
        return lines[:6]
    blob = " ".join(job_description.split())
    return [blob[:240]]


def _score_dimensions(answer: str, answer_id: str, denied: bool) -> list[DimensionScore]:
    count = word_count(answer)
    has_number = bool(re.search(r"\d", answer))
    has_reason = bool(re.search(r"\b(because|so that|trade-?off|instead|in order to)\b", answer, re.I))
    snippet = excerpt(answer, 160) or "(empty answer)"

    def row(dimension: DimensionName, score: int | None, abstain: bool, evidence: str, suggestion: str) -> DimensionScore:
        return DimensionScore(
            dimension=dimension,
            score=None if abstain else score,
            cannot_fully_assess=abstain,
            answer_id=answer_id,
            evidence=f"From {answer_id}: {evidence} Excerpt: {snippet}",
            suggestion=suggestion,
        )

    if denied:
        return [
            row(DimensionName.RELEVANCE, 3, False, "The answer says the experience is missing.", "Offer a short hypothetical, and label it as hypothetical."),
            row(DimensionName.SPECIFICITY, None, True, "There is no personal example to score.", "If you take the hypothetical, name the first step and [add the actual metric] you would watch."),
            row(DimensionName.LOGIC, 3, False, "The decline itself is clear.", "Add one sentence on what related work you would draw from."),
            row(DimensionName.REASONING, None, True, "A tradeoff cannot be judged without an example.", "State one risk of the approach you would try."),
        ]
    if count < 8:
        return [
            row(DimensionName.RELEVANCE, 2, False, "The answer is too short to show that the question was covered.", "Restate the question, then answer it in two or three sentences."),
            row(DimensionName.SPECIFICITY, 1, False, "Method, action, and result are missing.", "Add what you did and [add the actual metric]."),
            row(DimensionName.LOGIC, 2, False, "There is not enough text to show a structure.", "Use one sentence each for context, action, and result."),
            row(DimensionName.REASONING, None, True, "Reasoning cannot be fully assessed from so little text.", "Add why you chose the approach, including one limitation."),
        ]
    specificity = 3
    if has_number and count >= 25:
        specificity = 4
    if has_number and count >= 40:
        specificity = 5
    relevance = 4 if count >= 20 else 3
    logic = 3
    if has_reason and count >= 25:
        logic = 4
    if has_reason and count >= 45:
        logic = 5
    if count < 15:
        reasoning: tuple[int | None, bool] = (None, True)
        reason_evidence = "The answer is still too thin to judge a tradeoff."
    elif has_reason:
        reasoning = (4, False)
        reason_evidence = "The answer gives a reason with because, so that, or a tradeoff."
    else:
        reasoning = (3, False)
        reason_evidence = "The answer describes events but says little about why."
    return [
        row(DimensionName.RELEVANCE, relevance, False, "The length rule gives a provisional relevance score; topic alignment is not verified.", "Open with the decision the work supported."),
        row(DimensionName.SPECIFICITY, specificity, False, "Specificity follows the offline length and number rule.", "Keep the baseline and the result next to each other."),
        row(DimensionName.LOGIC, logic, False, "Structure follows the offline cue-word rule.", "Separate context, action, and result into their own sentences."),
        row(
            DimensionName.REASONING,
            reasoning[0],
            reasoning[1],
            reason_evidence,
            "Name one limitation and what you would change, using [add the actual metric] if the number is unknown.",
        ),
    ]


def _notes(dimensions: list[DimensionScore], denied: bool, hypothetical: bool) -> tuple[list[str], list[str]]:
    strengths: list[str] = []
    weaknesses: list[str] = []
    if denied:
        strengths.append("You were direct that this experience is not in your background.")
    if hypothetical:
        strengths.append("The question was labeled hypothetical, so a real past project was not required.")
    for dimension in dimensions:
        label = dimension.dimension.value
        if dimension.cannot_fully_assess:
            weaknesses.append(f"{label} cannot be fully assessed from the saved answer.")
        elif dimension.score is not None and dimension.score >= 4:
            strengths.append(f"{label} met the offline demo bar for a concrete answer.")
        elif dimension.score is not None and dimension.score <= 2:
            weaknesses.append(f"{label} is thin under the offline demo rubric.")
    if not strengths:
        strengths.append("You submitted an answer the rest of the practice report can respond to.")
    if not weaknesses:
        weaknesses.append("The answer could still name a limitation or an alternative you considered.")
    return strengths, weaknesses


def _suggestion_for(dimensions: list[DimensionScore], hypothetical: bool) -> str:
    weak = [
        item.dimension.value
        for item in dimensions
        if item.cannot_fully_assess or (item.score is not None and item.score <= 3)
    ]
    focus = weak[0] if weak else "specificity"
    if hypothetical:
        return (
            f"Rewrite the hypothetical around {focus}. Keep the hypothetical label, "
            "and use [add the actual metric] instead of inventing a number."
        )
    return (
        f"Rewrite this answer with more attention to {focus}: one sentence of context, "
        "the step you owned, and [add the actual metric]."
    )


def _star_from_answer(answer: str) -> StarAnalysis:
    sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+", answer.strip()) if part.strip()]
    situation = sentences[0] if sentences else ""
    action = next((sentence for sentence in sentences if re.search(r"\b(I|we)\b", sentence)), "")
    result = next((sentence for sentence in sentences if re.search(r"\d", sentence)), "")
    missing = []
    if not action:
        missing.append("action")
    if not result:
        missing.append("result")
    if missing:
        notes = (
            "STAR cannot be fully assessed; "
            + " and ".join(missing)
            + " were not found by the offline split. Empty parts are not facts."
        )
    else:
        notes = "Situation, action, and result were split from the answer by offline rules, not by a model."
    return StarAnalysis(
        situation=situation,
        task="The task was not separated from the situation by the offline split.",
        action=action,
        result=result,
        gap_notes=notes,
    )


def _improved_answer(hypothetical: bool) -> str:
    if hypothetical:
        return (
            "Hypothetical answer, not a claim that I have done this work. "
            "I would start by [add the first step], practice on [add the real data or service], "
            "and watch [add the actual metric]. One risk is [add the real risk], "
            "so I would check that before calling the task done."
        )
    return (
        "In [add the actual project or setting], the goal was [add the real goal]. "
        "I personally [add the step you owned] because [add the real reason]. "
        "The result moved from [add the baseline] to [add the actual metric]. "
        "One limitation was [add the real limitation], so next time I would [add the change you would make]."
    )

