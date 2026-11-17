"""Settings loading. No live provider is contacted."""

import os
from pathlib import Path

from coach.config import load_dotenv_file, settings_from_env


def test_environment_overrides_secrets(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "from-env")
    settings = settings_from_env(os.environ, {"LLM_API_KEY": "from-secrets"})
    assert settings.api_key == "from-env"


def test_openai_key_and_secrets_are_accepted(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    settings = settings_from_env({}, {"OPENAI_API_KEY": "secret-key", "LLM_MODEL": "demo-model"})
    assert settings.api_key == "secret-key"
    assert settings.model == "demo-model"


def test_invalid_numbers_fall_back():
    settings = settings_from_env({"LLM_TIMEOUT_SECONDS": "-1", "LLM_MAX_RETRIES": "many"})
    assert settings.timeout_seconds == 60
    assert settings.max_retries == 2


def test_dotenv_does_not_override_existing_variables(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "already-set")
    path = tmp_path / ".env"
    path.write_text('LLM_MODEL=from-file\nLLM_BASE_URL="http://example.test/v1"\n', encoding="utf-8")
    previous = os.environ.get("LLM_BASE_URL")
    try:
        load_dotenv_file(path)
        assert os.environ["LLM_MODEL"] == "already-set"
        assert os.environ["LLM_BASE_URL"] == "http://example.test/v1"
    finally:
        if previous is None:
            os.environ.pop("LLM_BASE_URL", None)
        else:
            os.environ["LLM_BASE_URL"] = previous


def test_coach_package_does_not_import_streamlit():
    root = Path(__file__).resolve().parents[1] / "coach"
    for path in root.rglob("*.py"):
        source = path.read_text(encoding="utf-8").lower()
        assert "import streamlit" not in source
        assert "from streamlit" not in source
