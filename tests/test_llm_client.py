"""Client retries and the single repair pass. The transport is in-memory."""

import json

import pytest

from coach.errors import LLMConfigError, LLMRateLimitError, LLMResponseError, LLMTimeoutError
from coach.llm_client import LLMClient
from tests.support import EVIDENCE, RESUME


class Script:
    def __init__(self, items):
        self.items = list(items)
        self.calls = 0

    def __call__(self, payload):
        self.calls += 1
        item = self.items.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _ok(content: str) -> tuple[int, str]:
    return 200, json.dumps({"choices": [{"message": {"content": content}}]})


def _plan_json(evidence: str) -> str:
    question = {
        "resume_evidence": evidence,
        "is_hypothetical": False,
        "target_competency": "Metrics and evidence",
        "assessment_goal": "Hear a metric and a result.",
        "experience_based": True,
    }
    return json.dumps(
        {
            "resume_highlights": [evidence],
            "role_competencies": ["Metrics and evidence"],
            "competency_source": "generic_template",
            "questions": [
                {"id": "Q1", "text": "What did you measure on the dashboard?", **question},
                {"id": "Q2", "text": "Why did you choose that metric?", **question},
                {"id": "Q3", "text": "How would you explain the result to a partner?", **question},
            ],
        }
    )


def _client(script: Script, retries: int = 2) -> LLMClient:
    return LLMClient(
        api_key="test-key",
        transport=script,
        max_retries=retries,
        sleeper=lambda _seconds: None,
    )


def test_invalid_key_and_quota_do_not_retry():
    invalid = Script([(401, '{"error":{"code":"invalid_api_key"}}')])
    with pytest.raises(LLMConfigError):
        _client(invalid).generate_plan(RESUME, "Data Analyst", "")
    assert invalid.calls == 1

    quota = Script([(429, '{"error":{"code":"insufficient_quota"}}')])
    with pytest.raises(LLMConfigError):
        _client(quota).generate_plan(RESUME, "Data Analyst", "")
    assert quota.calls == 1


def test_rate_limit_and_timeout_retry_then_succeed():
    limited = Script([(429, '{"error":{"code":"rate_limit"}}'), _ok(_plan_json(EVIDENCE))])
    plan = _client(limited).generate_plan(RESUME, "Data Analyst", "")
    assert limited.calls == 2
    assert plan.questions[0].id == "Q1"

    timed = Script([LLMTimeoutError("timed out"), _ok(_plan_json(EVIDENCE))])
    _client(timed).generate_plan(RESUME, "Data Analyst", "")
    assert timed.calls == 2

    once = Script([LLMTimeoutError("timed out"), _ok(_plan_json(EVIDENCE))])
    with pytest.raises(LLMTimeoutError):
        _client(once, retries=0).generate_plan(RESUME, "Data Analyst", "")
    assert once.calls == 1


def test_bad_evidence_is_repaired_once_and_not_twice():
    bad = _plan_json("This sentence is definitely not in the resume.")
    good = _plan_json(EVIDENCE)
    script = Script([_ok(bad), _ok(good)])
    plan = _client(script).generate_plan(RESUME, "Data Analyst", "")
    assert script.calls == 2
    assert plan.questions[0].resume_evidence == EVIDENCE

    again = Script([_ok("not json"), _ok(bad)])
    with pytest.raises(LLMResponseError):
        _client(again).generate_plan(RESUME, "Data Analyst", "")
    assert again.calls == 2


def test_rate_limit_error_is_distinct_from_config_failure():
    script = Script([(429, "slow down"), (429, "slow down"), (429, "slow down")])
    with pytest.raises(LLMRateLimitError):
        _client(script, retries=2).generate_plan(RESUME, "Data Analyst", "")
    assert script.calls == 3


def test_missing_api_key_stops_before_the_network():
    script = Script([_ok(_plan_json(EVIDENCE))])
    client = LLMClient(api_key="", transport=script, sleeper=lambda _seconds: None)
    with pytest.raises(LLMConfigError):
        client.generate_plan(RESUME, "Data Analyst", "")
    assert script.calls == 0
