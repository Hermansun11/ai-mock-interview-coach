"""Validate that scores are grounded in the correct recorded answer."""

import json
from types import SimpleNamespace

import pytest

from coach.openai_service import generate_interview_review
from coach.product_models import InterviewReview, OpenAIProductSettings, REVIEW_DIMENSIONS
from coach.voice_review import export_review_markdown, prepare_transcript, score_summary, validate_review


TURNS = [
    {"speaker": "interviewer", "text": "你如何提升报表效率？"},
    {"speaker": "candidate", "text": "我用 SQL 自动整理数据，每周节省两小时。"},
    {"speaker": "interviewer", "text": "你为什么选择 SQL？"},
    {"speaker": "candidate", "text": "因为团队熟悉 SQL，维护成本更低。"},
]


def fake_review():
    answer_reviews = []
    for index, quote in ((1, "我用 SQL 自动整理数据"), (2, "因为团队熟悉 SQL")):
        dimensions = []
        for name in REVIEW_DIMENSIONS:
            score = None if index == 2 and name == "specificity" else (4 if index == 1 else 2)
            dimensions.append({
                "dimension": name, "score": score,
                "evidence_quote": quote if score is not None else "",
                "explanation": "依据回答说明判断。", "suggestion": "补充具体步骤。",
            })
        answer_reviews.append({
            "answer_id": f"A{index}", "question_type": "technical", "dimensions": dimensions,
            "strengths": ["解释了行动。"], "improvements": ["可补充验证方法。"], "star": None,
        })
    return {
        "summary": "有实际案例。", "strengths": ["有实际行动。"],
        "improvements": ["需要补充验证。"], "action_plan": ["练习解释权衡。"],
        "answer_reviews": answer_reviews,
        "improved_answer": {"answer_id": "A1", "text": "我使用 SQL，[补充实际验证方法]。"},
    }


def test_scores_use_correct_quotes_and_exclude_missing_values():
    _, answers, total = prepare_transcript(TURNS)
    review = InterviewReview.model_validate(fake_review())
    validate_review(review, answers)
    averages, overall = score_summary(review)
    assert total == 2
    assert averages == {"relevance": 3, "specificity": 4, "logic": 3, "reasoning": 3}
    assert overall == 3.25
    markdown = export_review_markdown(review, answers, total, "数据分析师")
    assert "3.25 / 5" in markdown
    assert "我用 SQL 自动整理数据" in markdown
    assert "证据不足" in markdown


def test_answer_limit_is_explicit_in_coverage():
    turns = [{"speaker": "candidate", "text": f"回答 {index}"} for index in range(12)]
    _, answers, total = prepare_transcript(turns)
    assert len(answers) == 10
    assert total == 12


def test_rejects_wrong_answer_quote_and_missing_coverage():
    _, answers, _ = prepare_transcript(TURNS)
    data = fake_review()
    data["answer_reviews"][0]["dimensions"][0]["evidence_quote"] = "团队熟悉 SQL"
    with pytest.raises(ValueError, match="不是该回答"):
        validate_review(InterviewReview.model_validate(data), answers)
    data = fake_review()
    data["answer_reviews"].pop()
    with pytest.raises(ValueError, match="覆盖"):
        validate_review(InterviewReview.model_validate(data), answers)


def test_rejects_unsupported_numeric_score_and_star():
    data = fake_review()
    data["answer_reviews"][0]["dimensions"][0]["evidence_quote"] = ""
    with pytest.raises(ValueError, match="原话"):
        InterviewReview.model_validate(data)
    data = fake_review()
    data["answer_reviews"][0]["star"] = {
        "situation": "背景", "task": "任务", "action": "行动", "result": "结果", "missing": "无",
    }
    with pytest.raises(ValueError, match="STAR"):
        InterviewReview.model_validate(data)


def test_live_review_sends_job_context_and_checks_provider_output(monkeypatch):
    requests = []
    def create(**kwargs):
        requests.append(kwargs)
        return SimpleNamespace(output_text=json.dumps(fake_review(), ensure_ascii=False))
    monkeypatch.setattr("coach.openai_service._client", lambda settings: SimpleNamespace(responses=SimpleNamespace(create=create)))
    result = generate_interview_review(
        OpenAIProductSettings(api_key="test"), company="示例公司", role="数据分析师",
        mode="simulation", turns=TURNS, job_description="需要使用 SQL 分析数据",
    )
    assert requests[0]["model"] == "gpt-6.2-sol"
    assert requests[0]["reasoning"] == {"effort": "medium"}
    assert len(result.answer_reviews) == 2
    assert "需要使用 SQL 分析数据" in requests[0]["input"]
    assert requests[0]["text"]["format"]["strict"] is True
    assert len(requests) == 1


def test_live_review_does_not_call_model_when_no_candidate_answers(monkeypatch):
    monkeypatch.setattr("coach.openai_service._client", lambda settings: pytest.fail("unexpected model call"))
    with pytest.raises(ValueError, match="没有可评分"):
        generate_interview_review(OpenAIProductSettings(), company="A", role="B", mode="simulation", turns=TURNS[:1])


def test_english_review_prompt_and_export_preserve_original_quotes(monkeypatch):
    requests = []
    def create(**kwargs):
        requests.append(kwargs)
        return SimpleNamespace(output_text=json.dumps(fake_review(), ensure_ascii=False))
    monkeypatch.setattr("coach.openai_service._client", lambda settings: SimpleNamespace(responses=SimpleNamespace(create=create)))
    review = generate_interview_review(OpenAIProductSettings(api_key="test"), company="A", role="Analyst", mode="simulation", turns=TURNS, language="en")
    assert "all generated narrative fields" in requests[0]["input"]
    _, answers, total = prepare_transcript(TURNS)
    markdown = export_review_markdown(review, answers, total, "Analyst", language="en")
    assert "3.25 / 5" in markdown
    assert "我用 SQL 自动整理数据" in markdown
    assert "Insufficient evidence" in markdown


def test_long_narrative_lists_are_bounded_without_extra_model_call(monkeypatch):
    data = fake_review()
    for field in ("strengths", "improvements", "action_plan"):
        data[field] = [f"item {i}" for i in range(6)]
    for answer in data["answer_reviews"]:
        for field in ("strengths", "improvements"):
            answer[field] = [f"item {i}" for i in range(5)]
    requests = []
    def create(**kwargs):
        requests.append(kwargs)
        return SimpleNamespace(output_text=json.dumps(data, ensure_ascii=False))
    monkeypatch.setattr("coach.openai_service._client", lambda settings: SimpleNamespace(responses=SimpleNamespace(create=create)))
    result = generate_interview_review(OpenAIProductSettings(api_key="test"), company="A", role="Analyst", mode="simulation", turns=TURNS, language="en")
    assert len(requests) == 1
    assert all(len(getattr(result, name)) == 3 for name in ("strengths", "improvements", "action_plan"))
    assert all(len(answer.strengths) == len(answer.improvements) == 3 for answer in result.answer_reviews)
    assert result.answer_reviews[0].dimensions[0].evidence_quote == "我用 SQL 自动整理数据"


def test_long_lists_do_not_bypass_evidence_validation(monkeypatch):
    data = fake_review()
    data["strengths"] = ["item"] * 6
    data["answer_reviews"][0]["dimensions"][0]["evidence_quote"] = "not in answer"
    monkeypatch.setattr("coach.openai_service._client", lambda settings: SimpleNamespace(responses=SimpleNamespace(create=lambda **kwargs: SimpleNamespace(output_text=json.dumps(data)))))
    with pytest.raises(RuntimeError, match="evidence checks"):
        generate_interview_review(OpenAIProductSettings(api_key="test"), company="A", role="Analyst", mode="simulation", turns=TURNS, language="en")
