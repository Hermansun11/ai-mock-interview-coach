"""Interview controller. The program, not the model, owns order, quota, and retries."""

from dataclasses import dataclass, field
from enum import Enum

from coach.errors import InterviewStateError
from coach.feedback import finalize_report
from coach.schemas import AnswerRecord, FeedbackReport, FollowUpDecision, InterviewPlan
from coach.text_rules import lacks_experience, normalize_question
from coach.validation import validate_plan_content


class Stage(str, Enum):
    MATERIALS = "materials"
    PLAN_GENERATION = "plan_generation"
    WAITING_FOR_ANSWER = "waiting_for_answer"
    ANSWER_ANALYSIS = "answer_analysis"
    REPORT_GENERATION = "report_generation"
    DONE = "done"


class Transition(str, Enum):
    FOLLOW_UP = "follow_up"
    NEXT_QUESTION = "next_question"
    REPORT = "report"


@dataclass
class PendingFollowUp:
    question_id: str
    text: str
    rationale: str
    missing_information: str
    is_hypothetical: bool


@dataclass
class InterviewState:
    stage: Stage = Stage.MATERIALS
    offline: bool = False
    resume_text: str = ""
    role: str = ""
    job_description: str = ""
    plan: InterviewPlan | None = None
    question_index: int = 0
    followups_used: dict[str, int] = field(default_factory=dict)
    answers: list[AnswerRecord] = field(default_factory=list)
    pending_followup: PendingFollowUp | None = None
    error: str | None = None
    report: FeedbackReport | None = None


class InterviewController:
    """Current-session state machine. It is not persistent storage."""

    MAX_FOLLOWUPS = 1

    def __init__(self) -> None:
        self.state = InterviewState()

    def set_offline(self, enabled: bool) -> None:
        if enabled == self.state.offline:
            return
        if self.state.plan is not None or self.state.stage not in {Stage.MATERIALS, Stage.PLAN_GENERATION}:
            raise InterviewStateError("Reset the interview before changing generation mode.")
        self.state.offline = enabled

    def confirm_materials(self, resume_text: str, role: str, job_description: str) -> None:
        if self.state.stage not in {Stage.MATERIALS, Stage.PLAN_GENERATION}:
            raise InterviewStateError(
                "Materials are locked for this interview. Reset if you want to change the resume or role."
            )
        resume = (resume_text or "").strip()
        chosen_role = (role or "").strip()
        jd = (job_description or "").strip()
        if not resume:
            raise InterviewStateError("Resume text is empty. Upload a text-based PDF or paste the resume.")
        if len(resume) < 80:
            raise InterviewStateError(
                "Resume text is too short to ground interview questions. Paste a fuller resume and try again."
            )
        if not chosen_role:
            raise InterviewStateError("Enter a target role.")
        self.state.resume_text = resume
        self.state.role = chosen_role
        self.state.job_description = jd
        self.state.plan = None
        self.state.question_index = 0
        self.state.followups_used = {}
        self.state.answers = []
        self.state.pending_followup = None
        self.state.report = None
        self.state.error = None
        self.state.stage = Stage.PLAN_GENERATION

    def set_plan(self, plan: InterviewPlan) -> None:
        self._require(Stage.PLAN_GENERATION)
        source = "generic_template" if not self.state.job_description.strip() else "job_description"
        questions = []
        for question in plan.questions:
            if question.is_hypothetical:
                question = question.model_copy(update={"experience_based": False})
            questions.append(question)
        prepared = plan.model_copy(update={"competency_source": source, "questions": questions})
        validate_plan_content(prepared, self.state.resume_text)
        self.state.plan = prepared
        self.state.question_index = 0
        self.state.followups_used = {question.id: 0 for question in prepared.questions}
        self.state.pending_followup = None
        self.state.error = None
        self.state.stage = Stage.WAITING_FOR_ANSWER

    def current_question(self):
        if self.state.plan is None:
            raise InterviewStateError("No interview plan is available yet.")
        index = self.state.question_index
        if index < 0 or index >= len(self.state.plan.questions):
            raise InterviewStateError("There is no current main question.")
        return self.state.plan.questions[index]

    def remaining_followup_quota(self) -> int:
        question = self.current_question()
        if self.state.pending_followup is not None:
            return 0
        used = self.state.followups_used.get(question.id, 0)
        return max(0, self.MAX_FOLLOWUPS - used)

    def latest_answer(self) -> AnswerRecord:
        if not self.state.answers:
            raise InterviewStateError("No answer has been saved.")
        return self.state.answers[-1]

    def submit_answer(self, text: str) -> AnswerRecord:
        """Save the answer first. The question index does not move here."""
        self._require(Stage.WAITING_FOR_ANSWER)
        cleaned = (text or "").strip()
        if not cleaned:
            raise InterviewStateError(
                "The answer is empty. Write an answer, or say explicitly that you have no such experience."
            )
        question = self.current_question()
        number = self.state.question_index + 1
        if self.state.pending_followup is not None:
            record = AnswerRecord(
                id=f"A{number}.1",
                question_id=question.id,
                question_text=self.state.pending_followup.text,
                answer_text=cleaned,
                is_followup=True,
                prompt_note=self.state.pending_followup.missing_information,
            )
        else:
            record = AnswerRecord(
                id=f"A{number}",
                question_id=question.id,
                question_text=question.text,
                answer_text=cleaned,
                is_followup=False,
            )
        if any(existing.id == record.id for existing in self.state.answers):
            raise InterviewStateError(
                "This answer was already saved. Retry the current step instead of submitting it again."
            )
        self.state.answers.append(record)
        self.state.error = None
        self.state.stage = Stage.ANSWER_ANALYSIS
        return record

    def resolve_answer(self, decision: FollowUpDecision) -> Transition:
        """Apply a validated follow-up decision. Quota and repeats are enforced here."""
        self._require(Stage.ANSWER_ANALYSIS)
        issue, text, hypothetical = self._follow_up_allowed(decision)
        self.state.error = None
        if issue:
            question = self.current_question()
            self.state.pending_followup = PendingFollowUp(
                question_id=question.id,
                text=text,
                rationale=decision.rationale,
                missing_information=decision.missing_information,
                is_hypothetical=hypothetical,
            )
            self.state.followups_used[question.id] = self.state.followups_used.get(question.id, 0) + 1
            self.state.stage = Stage.WAITING_FOR_ANSWER
            return Transition.FOLLOW_UP
        return self._advance()

    def set_report(self, report: FeedbackReport) -> None:
        self._require(Stage.REPORT_GENERATION)
        if self.state.plan is None:
            raise InterviewStateError("Cannot write a report without an interview plan.")
        mode = "offline_demo" if self.state.offline else "live"
        final = finalize_report(
            report,
            plan=self.state.plan,
            answers=self.state.answers,
            role=self.state.role,
            mode=mode,
        )
        self.state.report = final
        self.state.error = None
        self.state.stage = Stage.DONE

    def mark_error(self, message: str) -> None:
        """Record a failure without dropping answers or moving the question index."""
        self.state.error = message

    def reset(self) -> None:
        offline = self.state.offline
        self.state = InterviewState(offline=offline)

    def _follow_up_allowed(self, decision: FollowUpDecision) -> tuple[bool, str, bool]:
        if self.remaining_followup_quota() <= 0:
            return False, "", False
        if not decision.should_follow_up:
            return False, "", False
        text = (decision.follow_up_question or "").strip()
        if not text:
            return False, "", False
        hypothetical = bool(decision.hypothetical or text.lower().startswith("hypothetical"))
        if hypothetical and not text.lower().startswith("hypothetical"):
            text = f"Hypothetical: {text}"
        if self._is_duplicate_question(text):
            return False, "", False
        denied = decision.user_lacks_experience or lacks_experience(self.latest_answer().answer_text)
        if denied and not hypothetical:
            return False, "", False
        return True, text, hypothetical

    def _is_duplicate_question(self, text: str) -> bool:
        target = normalize_question(text)
        if not target or self.state.plan is None:
            return True
        known = [question.text for question in self.state.plan.questions]
        known.extend(answer.question_text for answer in self.state.answers)
        if self.state.pending_followup is not None:
            known.append(self.state.pending_followup.text)
        return any(normalize_question(item) == target for item in known)

    def _advance(self) -> Transition:
        self.state.pending_followup = None
        if self.state.plan is None:
            raise InterviewStateError("Cannot advance without an interview plan.")
        if self.state.question_index >= len(self.state.plan.questions) - 1:
            self.state.stage = Stage.REPORT_GENERATION
            return Transition.REPORT
        self.state.question_index += 1
        self.state.stage = Stage.WAITING_FOR_ANSWER
        return Transition.NEXT_QUESTION

    def _require(self, stage: Stage) -> None:
        if self.state.stage != stage:
            raise InterviewStateError(
                f"This action is only available during {stage.value.replace('_', ' ')}."
            )
