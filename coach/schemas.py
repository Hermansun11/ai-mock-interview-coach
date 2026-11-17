"""Structured inputs and outputs shared by the coach modules."""

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class DimensionName(str, Enum):
    RELEVANCE = "relevance"
    SPECIFICITY = "specificity"
    LOGIC = "logic"
    REASONING = "reasoning"


DIMENSION_ORDER: tuple[DimensionName, ...] = (
    DimensionName.RELEVANCE,
    DimensionName.SPECIFICITY,
    DimensionName.LOGIC,
    DimensionName.REASONING,
)


class MainQuestion(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    text: str
    resume_evidence: str
    is_hypothetical: bool
    target_competency: str
    assessment_goal: str
    experience_based: bool

    @field_validator(
        "id",
        "text",
        "resume_evidence",
        "target_competency",
        "assessment_goal",
        mode="before",
    )
    @classmethod
    def _strip(cls, value: object) -> str:
        text = "" if value is None else str(value).strip()
        if not text:
            raise ValueError("must not be empty")
        return text

    @field_validator("id")
    @classmethod
    def _question_id(cls, value: str) -> str:
        if value not in {"Q1", "Q2", "Q3"}:
            raise ValueError("id must be Q1, Q2, or Q3")
        return value


class InterviewPlan(BaseModel):
    model_config = ConfigDict(extra="ignore")

    resume_highlights: list[str] = Field(min_length=1)
    role_competencies: list[str] = Field(min_length=1)
    competency_source: Literal["job_description", "generic_template"]
    questions: list[MainQuestion]

    @field_validator("resume_highlights", "role_competencies")
    @classmethod
    def _nonempty_items(cls, values: list[str]) -> list[str]:
        cleaned = [item.strip() for item in values if str(item).strip()]
        if not cleaned:
            raise ValueError("must not be empty")
        return cleaned

    @model_validator(mode="after")
    def _three_questions(self) -> "InterviewPlan":
        if [question.id for question in self.questions] != ["Q1", "Q2", "Q3"]:
            raise ValueError("Exactly three main questions are required, ordered Q1, Q2, Q3")
        return self


class FollowUpDecision(BaseModel):
    model_config = ConfigDict(extra="ignore")

    should_follow_up: bool
    missing_information: str
    follow_up_question: str = ""
    rationale: str
    user_lacks_experience: bool = False
    hypothetical: bool = False

    @field_validator("missing_information", "rationale", "follow_up_question", mode="before")
    @classmethod
    def _as_text(cls, value: object) -> str:
        return "" if value is None else str(value).strip()

    @model_validator(mode="after")
    def _follow_up_text(self) -> "FollowUpDecision":
        if not self.missing_information or not self.rationale:
            raise ValueError("missing_information and rationale are required")
        if self.should_follow_up and not self.follow_up_question:
            raise ValueError("follow_up_question is required when should_follow_up is true")
        return self


class AnswerRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str
    question_id: str
    question_text: str
    answer_text: str
    is_followup: bool = False
    prompt_note: str = ""


class DimensionScore(BaseModel):
    model_config = ConfigDict(extra="ignore")

    dimension: DimensionName
    score: int | None = Field(default=None, ge=1, le=5)
    cannot_fully_assess: bool = False
    answer_id: str
    evidence: str
    suggestion: str

    @field_validator("answer_id", "evidence", "suggestion", mode="before")
    @classmethod
    def _required_text(cls, value: object) -> str:
        text = "" if value is None else str(value).strip()
        if not text:
            raise ValueError("must not be empty")
        return text

    @model_validator(mode="after")
    def _score_or_abstain(self) -> "DimensionScore":
        if not self.cannot_fully_assess and self.score is None:
            raise ValueError("score is required unless cannot_fully_assess is true")
        return self


class StarAnalysis(BaseModel):
    model_config = ConfigDict(extra="ignore")

    situation: str = ""
    task: str = ""
    action: str = ""
    result: str = ""
    gap_notes: str = ""


class QuestionFeedback(BaseModel):
    model_config = ConfigDict(extra="ignore")

    question_id: str
    strengths: list[str] = Field(min_length=1)
    weaknesses: list[str] = Field(min_length=1)
    star: StarAnalysis | None = None
    dimensions: list[DimensionScore]
    suggestions: list[str] = Field(min_length=1)

    @field_validator("question_id")
    @classmethod
    def _qid(cls, value: str) -> str:
        value = value.strip()
        if value not in {"Q1", "Q2", "Q3"}:
            raise ValueError("question_id must be Q1, Q2, or Q3")
        return value

    @field_validator("strengths", "weaknesses", "suggestions")
    @classmethod
    def _items(cls, values: list[str]) -> list[str]:
        cleaned = [item.strip() for item in values if str(item).strip()]
        if not cleaned:
            raise ValueError("must not be empty")
        return cleaned

    @model_validator(mode="after")
    def _four_dimensions(self) -> "QuestionFeedback":
        names = [item.dimension for item in self.dimensions]
        if len(names) != 4 or set(names) != set(DIMENSION_ORDER):
            raise ValueError("Each question needs relevance, specificity, logic, and reasoning exactly once")
        return self


class FeedbackReport(BaseModel):
    model_config = ConfigDict(extra="ignore")

    role: str = ""
    generation_mode: Literal["live", "offline_demo"] = "live"
    competency_source: Literal["job_description", "generic_template"] = "generic_template"
    mode_note: str = ""
    overall_score: float | None = None
    assessed_dimension_count: int = 0
    total_dimension_count: int = 0
    question_feedback: list[QuestionFeedback]
    revised_question_id: str
    model_improved_answer: str
    summary_strengths: list[str] = Field(min_length=1)
    summary_weaknesses: list[str] = Field(min_length=1)
    disclaimer: str = ""

    @field_validator("revised_question_id", "model_improved_answer", mode="before")
    @classmethod
    def _required(cls, value: object) -> str:
        text = "" if value is None else str(value).strip()
        if not text:
            raise ValueError("must not be empty")
        return text

    @field_validator("summary_strengths", "summary_weaknesses")
    @classmethod
    def _summary_items(cls, values: list[str]) -> list[str]:
        cleaned = [item.strip() for item in values if str(item).strip()]
        if not cleaned:
            raise ValueError("must not be empty")
        return cleaned

    @model_validator(mode="after")
    def _question_set(self) -> "FeedbackReport":
        ids = [item.question_id for item in self.question_feedback]
        if len(ids) != 3 or set(ids) != {"Q1", "Q2", "Q3"}:
            raise ValueError("Feedback must cover Q1, Q2, and Q3")
        return self
