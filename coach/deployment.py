"""Keep process settings ahead of Streamlit's legacy top-level Secrets."""

import os


SECRET_FIELDS = {
    "OPENAI_API_KEY": "openai_secret_api_key",
    "OPENAI_TEXT_MODEL": "openai_secret_text_model",
    "OPENAI_REVIEW_MODEL": "openai_secret_review_model",
    "OPENAI_REALTIME_MODEL": "openai_secret_realtime_model",
    "OPENAI_REALTIME_VOICE": "openai_secret_voice",
    "FIRECRAWL_API_KEY": "firecrawl_secret_api_key",
}
_launch_environment: dict[str, str] | None = None


def capture_launch_environment() -> None:
    """Take a snapshot before Streamlit can promote Secrets into os.environ."""
    global _launch_environment
    _launch_environment = {name: os.environ.get(name, "") for name in SECRET_FIELDS}


def environment_value(name: str) -> str:
    values = os.environ if _launch_environment is None else _launch_environment
    return values.get(name, "").strip()
