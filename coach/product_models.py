"""Product-level models for preparation, research, and voice interview records."""

from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator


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
    job_description: str = Field(min_length=20, max_length=30_000)
    mode: InterviewMode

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


class InterviewReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str
    strengths: list[str] = Field(default_factory=list)
    improvements: list[str] = Field(default_factory=list)
    action_plan: list[str] = Field(default_factory=list)
    disclaimer: str = "AI feedback is for interview practice and is not a hiring decision."


class OpenAIProductSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    api_key: str = ""
    text_model: str = "gpt-5.6-sol"
    realtime_model: str = "gpt-realtime"
    voice: str = "marin"
    base_url: str = "https://api.openai.com/v1"
    timeout_seconds: float = Field(default=90.0, gt=0, le=300)
