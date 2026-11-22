"""Product-level models for preparation, research, and voice interview records."""

from datetime import datetime, timezone
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator
from typing_extensions import TypedDict


class InterviewMode(str, Enum):
    SIMULATION = "simulation"
    TRAINING = "training"


class InterviewSection(str, Enum):
    INTRODUCTION = "Self-introduction"
    RESUME = "Resume deep dive"
    BEHAVIORAL = "Behavioral questions"
    PROFESSIONAL = "Professional questions"
    CLOSING = "Candidate questions and closing"


class CandidateProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resume_text: str = Field(min_length=80, max_length=50_000)
    resume_filename: str = ""
    company_name: str = Field(min_length=1, max_length=120)
    role_name: str = Field(min_length=1, max_length=160)
    job_description: str = Field(default="", max_length=30_000)
    mode: InterviewMode
    language: Literal["zh", "en"] = "zh"

    @field_validator("resume_text", "company_name", "role_name", "job_description", mode="before")
    @classmethod
    def strip_text(cls, value: object) -> str:
        return "" if value is None else str(value).strip()


class ResearchSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    url: HttpUrl
    domain: str = ""
    snippet: str = ""


class ResearchBrief(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company: str
    role: str
    summary: str
    likely_topics: list[str] = Field(default_factory=list)
    reported_process: list[str] = Field(default_factory=list)
    preparation_tips: list[str] = Field(default_factory=list)
    reference_questions: list[str] = Field(default_factory=list)
    sources: list[ResearchSource] = Field(default_factory=list)
    caveat: str = (
        "Public interview reports are anecdotal and may be outdated. They are preparation references, "
        "not claims about the employer's current process."
    )


class TranscriptTurn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    speaker: str
    text: str
    timestamp: str = ""
    section: str = ""
    feedback: str = ""

    @field_validator("speaker", "text", mode="before")
    @classmethod
    def required_text(cls, value: object) -> str:
        text = "" if value is None else str(value).strip()
        if not text:
            raise ValueError("must not be empty")
        return text


class VoiceInterviewRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    company: str
    role: str
    mode: InterviewMode
    started_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    ended_at: str = ""
    turns: list[TranscriptTurn] = Field(default_factory=list)
    status: str = "ready"


ReviewDimensionName = Literal["relevance", "specificity", "logic", "reasoning"]
REVIEW_DIMENSIONS = ("relevance", "specificity", "logic", "reasoning")


class ReviewDimension(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dimension: ReviewDimensionName
    score: int | None = Field(ge=1, le=5, strict=True)
    evidence_quote: str
    explanation: str = Field(min_length=1)
    suggestion: str = Field(min_length=1)

    @model_validator(mode="after")
    def require_quote_for_score(self):
        if self.score is not None and not self.evidence_quote.strip():
            raise ValueError("评分必须引用候选人的原话")
        return self


class ReviewStar(BaseModel):
    model_config = ConfigDict(extra="forbid")

    situation: str
    task: str
    action: str
    result: str
    missing: str


class AnswerReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer_id: str
    question_type: Literal["experience", "technical", "hypothetical", "other"]
    dimensions: list[ReviewDimension] = Field(min_length=4, max_length=4)
    strengths: list[str] = Field(min_length=1, max_length=3)
    improvements: list[str] = Field(min_length=1, max_length=3)
    star: ReviewStar | None

    @model_validator(mode="after")
    def validate_dimensions_and_star(self):
        if {item.dimension for item in self.dimensions} != set(REVIEW_DIMENSIONS):
            raise ValueError("每个回答必须包含四个不同的评分维度")
        if self.question_type != "experience" and self.star is not None:
            raise ValueError("STAR 只用于过去经历题")
        return self


class ImprovedAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer_id: str
    text: str = Field(min_length=1)


class ReviewCoverage(TypedDict):
    total_answers: int
    assessed_answers: int
    total_turns: int
    covered_turns: int
    complete: bool
    failed_batches: int
    synthesis_complete: bool
    unassessed_answer_ids: list[str]


class InterviewReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1)
    strengths: list[str] = Field(min_length=1, max_length=3)
    improvements: list[str] = Field(min_length=1, max_length=3)
    action_plan: list[str] = Field(min_length=1, max_length=3)
    answer_reviews: list[AnswerReview]
    improved_answer: ImprovedAnswer | None
    coverage: ReviewCoverage | None = None


class OpenAIProductSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    api_key: str = ""
    text_model: str = "gpt-6-luna"
    review_model: str = "gpt-6.2-sol"
    realtime_model: str = "gpt-realtime-2.1-mini"
    voice: str = "marin"
    base_url: str = "https://api.openai.com/v1"
    timeout_seconds: float = Field(default=90.0, gt=0, le=300)
