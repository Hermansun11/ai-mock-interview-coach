"""Shared fixtures for controller and report tests."""

from coach.interview import InterviewController
from coach.schemas import (
    DIMENSION_ORDER,
    DimensionName,
    DimensionScore,
    FeedbackReport,
    FollowUpDecision,
    InterviewPlan,
    MainQuestion,
    QuestionFeedback,
    StarAnalysis,
)

EVIDENCE = "Built a weekly SQL dashboard for support tickets and cut the open backlog by 18 percent."

RESUME = (
    "Candidate sample, Data Analyst.\n"
    f"{EVIDENCE}\n"
    "Defined an activation metric with product partners and ran an A/B test on the welcome email.\n"
)


def resume_image_bytes(color="white"):
    from io import BytesIO
    from PIL import Image
    output = BytesIO()
    Image.new("RGB", (4, 4), color).save(output, format="PNG")
    return output.getvalue()


def streamlit_app():
    from streamlit.testing.v1 import AppTest

    page = AppTest.from_string("import app\napp.main()", default_timeout=20)
    # AppTest has no JavaScript runtime. Supply the same receipt as an empty browser.
    page.session_state["browser_workspace"] = {"restored": {"available": True}}
    return page


def manual_plan(*, hypothetical: bool = False) -> InterviewPlan:
    third = (
        MainQuestion(
            id="Q3",
            text=(
                "Hypothetical: The job description asks for Apache Spark, which the resume does not show. "
                "How would you start?"
            ),
            resume_evidence="No resume evidence for Apache Spark. The resume does not show this skill.",
            is_hypothetical=True,
            target_competency="Apache Spark",
            assessment_goal="See a first approach without claiming the work was done.",
            experience_based=False,
        )
        if hypothetical
        else MainQuestion(
            id="Q3",
            text="How would you explain the backlog result to a partner who does not know SQL?",
            resume_evidence=EVIDENCE,
            is_hypothetical=False,
            target_competency="Explaining findings",
            assessment_goal="See a clear explanation of a past result.",
            experience_based=False,
        )
    )
    return InterviewPlan(
        resume_highlights=[EVIDENCE],
        role_competencies=["Metrics and evidence"],
        competency_source="job_description" if hypothetical else "generic_template",
        questions=[
            MainQuestion(
                id="Q1",
                text=f'Your resume says: "{EVIDENCE}" What did you measure?',
                resume_evidence=EVIDENCE,
                is_hypothetical=False,
                target_competency="Metrics and evidence",
                assessment_goal="Hear the metric and the result.",
                experience_based=True,
            ),
            MainQuestion(
                id="Q2",
                text="What choice did you make in the activation test, and why?",
                resume_evidence="Defined an activation metric with product partners and ran an A/B test on the welcome email.",
                is_hypothetical=False,
                target_competency="Framing an analytical question",
                assessment_goal="Hear the choice and the reason.",
                experience_based=True,
            ),
            third,
        ],
    )


def started(*, hypothetical: bool = False, offline: bool = False, jd: str = "") -> InterviewController:
    controller = InterviewController()
    controller.set_offline(offline)
    controller.confirm_materials(RESUME, "Data Analyst", jd)
    controller.set_plan(manual_plan(hypothetical=hypothetical))
    return controller


def skip_followup() -> FollowUpDecision:
    return FollowUpDecision(
        should_follow_up=False,
        missing_information="The answer is enough for this practice round.",
        follow_up_question="",
        rationale="No follow-up is needed.",
        user_lacks_experience=False,
        hypothetical=False,
    )


def ask_followup(text: str = "Which metric changed, and from what baseline to what result?") -> FollowUpDecision:
    return FollowUpDecision(
        should_follow_up=True,
        missing_information="The result number is missing.",
        follow_up_question=text,
        rationale="Ask for the metric once.",
        user_lacks_experience=False,
        hypothetical=False,
    )


def dimension(
    name: DimensionName,
    *,
    answer_id: str,
    score: int | None = 3,
    abstain: bool = False,
) -> DimensionScore:
    return DimensionScore(
        dimension=name,
        score=None if abstain else score,
        cannot_fully_assess=abstain,
        answer_id=answer_id,
        evidence=f"The answer {answer_id} speaks to {name.value}.",
        suggestion=f"Add one concrete detail for {name.value}, or write [add the actual metric].",
    )


def question_feedback(
    question_id: str,
    answer_id: str,
    *,
    score: int = 3,
    abstain_reasoning: bool = False,
    with_star: bool = False,
) -> QuestionFeedback:
    dimensions = [
        dimension(name, answer_id=answer_id, score=score, abstain=name == DimensionName.REASONING and abstain_reasoning)
        for name in DIMENSION_ORDER
    ]
    star = None
    if with_star:
        star = StarAnalysis(
            situation="The backlog was visible only in a spreadsheet.",
            task="Make a weekly view the team would trust.",
            action="I built the SQL dashboard.",
            result="The open backlog fell by 18 percent.",
            gap_notes="",
        )
    return QuestionFeedback(
        question_id=question_id,
        strengths=["The answer stays on the question."],
        weaknesses=["The answer is still light on tradeoffs."],
        star=star,
        dimensions=dimensions,
        suggestions=["Add the baseline and the result in one sentence."],
    )


def sample_report(*, reasoning_abstain: bool = False, fake_overall: float | None = None) -> FeedbackReport:
    return FeedbackReport(
        question_feedback=[
            question_feedback("Q1", "A1", score=4, with_star=True),
            question_feedback("Q2", "A2", score=2, with_star=True),
            question_feedback("Q3", "A3", score=3, abstain_reasoning=reasoning_abstain, with_star=True),
        ],
        revised_question_id="Q2",
        model_improved_answer=(
            "I would restate the decision, the step I owned, and [add the actual metric] "
            "instead of inventing a number."
        ),
        summary_strengths=["Answers stayed on the asked projects."],
        summary_weaknesses=["Results were not always quantified."],
        overall_score=fake_overall,
    )
