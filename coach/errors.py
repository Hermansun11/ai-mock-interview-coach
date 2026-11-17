"""Errors that are safe to show in the interface."""

from pydantic import ValidationError


class CoachError(Exception):
    """Base class for expected coach failures."""


class InterviewStateError(CoachError):
    """The requested transition is not legal in the current stage."""


class LLMConfigError(CoachError):
    """Missing key, rejected key, or an account with no quota. Do not retry automatically."""


class LLMTimeoutError(CoachError):
    """The provider did not answer before the timeout."""


class LLMRateLimitError(CoachError):
    """The provider asked us to slow down. Limited retries are allowed."""


class LLMTemporaryError(CoachError):
    """A network or server failure that may succeed on a later attempt."""


class LLMResponseError(CoachError):
    """The provider answered, but the payload cannot be used."""


def explain_error(exc: Exception) -> str:
    """Turn an exception into a short message for the current session."""
    if isinstance(exc, CoachError):
        return str(exc)
    if isinstance(exc, ValidationError):
        first = exc.errors()[0]
        loc = ".".join(str(part) for part in first.get("loc", ())) or "output"
        return (
            f"The model output failed validation ({loc}: {first.get('msg')}). "
            "Your submitted answers are saved. Retry this step."
        )
    if isinstance(exc, ValueError):
        return (
            f"The model output failed a check: {exc}. "
            "Your submitted answers are saved. Retry this step."
        )
    return (
        "This step did not finish. Your submitted answers are saved. Retry this step."
    )
