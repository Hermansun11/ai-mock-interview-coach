"""Load model settings from the environment. Secrets stay out of source control."""

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class LLMSettings:
    api_key: str = ""
    base_url: str = "https://api.openai.com/v1"
    model: str = "gpt-4o-mini"
    timeout_seconds: float = 60.0
    max_retries: int = 2


def load_dotenv_file(path: Path) -> None:
    """Load KEY=VALUE lines without overriding variables that are already set."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _first(names: tuple[str, ...], environ: dict, secrets: dict, default: str = "") -> str:
    for name in names:
        value = environ.get(name)
        if value is not None and str(value).strip():
            return str(value).strip()
    for name in names:
        value = secrets.get(name)
        if value is not None and str(value).strip():
            return str(value).strip()
    return default


def settings_from_env(environ: dict | None = None, secrets: dict | None = None) -> LLMSettings:
    environ = os.environ if environ is None else environ
    secrets = {} if secrets is None else secrets
    timeout_raw = _first(("LLM_TIMEOUT_SECONDS",), environ, secrets, "60")
    retries_raw = _first(("LLM_MAX_RETRIES",), environ, secrets, "2")
    try:
        timeout = float(timeout_raw)
    except ValueError:
        timeout = 60.0
    try:
        retries = max(0, int(retries_raw))
    except ValueError:
        retries = 2
    base_url = _first(("LLM_BASE_URL",), environ, secrets, "https://api.openai.com/v1")
    model = _first(("LLM_MODEL",), environ, secrets, "gpt-4o-mini")
    return LLMSettings(
        api_key=_first(("LLM_API_KEY", "OPENAI_API_KEY"), environ, secrets, ""),
        base_url=base_url or "https://api.openai.com/v1",
        model=model or "gpt-4o-mini",
        timeout_seconds=timeout if timeout > 0 else 60.0,
        max_retries=retries,
    )
