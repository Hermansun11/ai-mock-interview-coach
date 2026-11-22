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


def test_prepare_transcript_keeps_all_answer_ids_and_original_text():
    turns = [{"speaker": "candidate", "text": f"回答 {index}"} for index in range(12)]
    transcript, answers, total = prepare_transcript(turns)
    assert len(transcript) == len(answers) == total == 12
    assert answers["A12"] == "回答 11"


def test_scoring_uses_stable_ids_across_legacy_flow_and_questions():
    turns = [
        {"speaker": "interviewer", "text": "准备好了吗？"},
        {"speaker": "candidate", "text": "是的，谢谢。"},
        {"speaker": "interviewer", "text": "请解释事务隔离。"},
        {"speaker": "candidate", "text": "不好意思，可以解释一下题意吗？"},
        {"speaker": "interviewer", "text": "如何避免幻读？"},
        {"speaker": "candidate", "text": "我用范围锁保证并发事务的可重复读取。"},
        {"speaker": "interviewer", "text": "还有什么问题吗？"},
        {"speaker": "candidate", "text": "请问团队怎么值班？"},
        {"speaker": "interviewer", "text": "我们每周轮换。"},
        {"speaker": "candidate", "text": "我可以配合每周轮换。"},
        {"speaker": "interviewer", "text": "请解释执行计划里的连接顺序。"},
        {"speaker": "candidate", "text": "我先比较基数估计与实际行数。"},
    ]
    transcript, answers, total = prepare_transcript(turns)
    assert len(transcript) == 12
    assert total == 2
    assert list(answers) == ["A3", "A6"]


def test_rejects_wrong_answer_quote_and_missing_coverage():
    _, answers, _ = prepare_transcript(TURNS)
    data = fake_review()
    data["answer_reviews"][0]["dimensions"][0]["evidence_quote"] = "团队熟悉 SQL"
    with pytest.raises(ValueError, match="不是该回答"):
        validate_review(InterviewReview.model_validate(data), answers)
    data = fake_review()
    data["answer_reviews"][0]["dimensions"][0]["evidence_quote"] = " 我用 SQL 自动整理数据"
    with pytest.raises(ValueError, match="不是该回答"):
        validate_review(InterviewReview.model_validate(data), answers)
    data = fake_review()
    data["answer_reviews"].pop()
    with pytest.raises(ValueError, match="覆盖"):
        validate_review(InterviewReview.model_validate(data), answers)


def test_standalone_courtesies_are_not_scored_and_long_preface_keeps_the_answer():
    turns = [{"speaker": "candidate", "text": word} for word in (
        "没有其他问题了，谢谢。", "我没有更多问题了。", "No further questions, thank you.",
        "嗯" * 1_000 + "，我用 SQL 检查每一批数据。",
    )]
    transcript, answers, _ = prepare_transcript(turns)
    assert len(transcript) == 4
    assert answers == {"A4": turns[-1]["text"]}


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


SESSION_MARKERS = ("Opening marker", "Late-only watermark: exactly-once", "Candidate Q&A marker", "Closing marker")


def fake_session_review_response(**request):
    stage = request["text"]["format"]["name"]
    payload = json.loads(request["input"].rsplit("\n", 1)[1])
    report = fake_review()
    report["improved_answer"] = None
    if stage == "interview_review":
        transcript = {turn["id"]: turn for turn in payload["transcript"]}
        # The batch summary deliberately misses the late fact. The session
        # synthesis can recover it only from the validated evidence.
        facts = [
            marker for marker in SESSION_MARKERS if marker != SESSION_MARKERS[1]
            and any(marker in turn["text"] for turn in transcript.values())
        ]
        report["summary"] = " | ".join(facts) or f"Batch {payload['batch']}"
        report["answer_reviews"] = []
        for answer_id in payload["score_answer_ids"]:
            answer = transcript[answer_id]["text"]
            row = fake_review()["answer_reviews"][0]
            row["answer_id"] = answer_id
            for dimension in row["dimensions"]:
                late_fact = SESSION_MARKERS[1]
                dimension["evidence_quote"] = late_fact if late_fact in answer else answer.strip()[:28]
            report["answer_reviews"].append(row)
    elif stage == "interview_answer_synthesis":
        report["answer_reviews"] = [payload["notes"][-1]["assessment"]]
    else:
        assert stage == "interview_review_synthesis"
        findings = [note["summary"] for note in payload["notes"] if "summary" in note]
        for note in payload["notes"]:
            if any(SESSION_MARKERS[1] in item["quotes"] for item in note.get("validated_evidence", [])):
                findings.append(SESSION_MARKERS[1])
        report["summary"] = " | ".join(findings)
        del report["answer_reviews"]
    return SimpleNamespace(output_text=json.dumps(report, ensure_ascii=False))


def _session_review(monkeypatch, turns, *, fail_batch=None, fail_synthesis=False):
    calls = []

    def create(**kwargs):
        stage = kwargs["text"]["format"]["name"]
        payload = json.loads(kwargs["input"].rsplit("\n", 1)[1])
        calls.append((stage, payload))
        if stage == "interview_review" and payload["batch"] == fail_batch:
            raise RuntimeError("A simulated batch failed")
        if stage == "interview_review_synthesis" and fail_synthesis:
            raise RuntimeError("Simulated synthesis failure")
        return fake_session_review_response(**kwargs)

    monkeypatch.setattr("coach.openai_service._client",
                        lambda settings: SimpleNamespace(responses=SimpleNamespace(create=create)))
    result = generate_interview_review(
        OpenAIProductSettings(api_key="test"), company="A", role="Engineer", mode="simulation", turns=turns, language="en",
    )
    return result, calls


def long_review_turns():
    turns = [
        {"speaker": "interviewer", "text": "Opening marker. Are you ready?"},
        {"speaker": "candidate", "text": "Yes, thank you."},
        {"speaker": "interviewer", "text": "Please introduce yourself."},
        {"speaker": "candidate", "text": "I build data quality tooling."},
        *[{"speaker": "interviewer", "text": f"Interview context {index}."} for index in range(125)],
    ]
    for index in range(12):
        turns.extend([
            {"speaker": "interviewer", "text": f"Explain your method for incident {index}."},
            {"speaker": "candidate", "text": f"I profiled the pipeline for incident {index}."},
        ])
    long_answer = '我通过压测确认"分片边界"。' * 900 + "\nLate-only watermark: exactly-once"
    turns.extend([
        {"speaker": "interviewer", "text": "Why did you choose that design?"},
        {"speaker": "candidate", "text": long_answer},
        {"speaker": "interviewer", "text": "Do you have any questions?", "phase": "candidate_questions"},
        {"speaker": "candidate", "text": "Can you explain the on-call rotation?", "phase": "candidate_questions"},
        {"speaker": "interviewer", "text": "Candidate Q&A marker: rotation is weekly.", "phase": "candidate_questions"},
        {"speaker": "candidate", "text": "Thank you for your time.", "phase": "closing"},
        {"speaker": "interviewer", "text": "Closing marker.", "phase": "closing"},
        {"speaker": "candidate", "text": "An unfinished turn.", "final": False},
    ])
    return turns


def test_full_session_review_keeps_late_answers_long_turns_and_candidate_questions(monkeypatch):
    turns = long_review_turns()
    review, calls = _session_review(monkeypatch, turns)
    transcript, answers, total = prepare_transcript(turns)
    assert len(transcript) > 120 and total == 14
    assert {"A1", "A16", "A17"}.isdisjoint(answers)
    long_answer = next(turn["text"] for turn in turns if SESSION_MARKERS[1] in turn["text"])
    assert answers["A15"] == long_answer and len(long_answer) > 8000
    assert [answer.answer_id for answer in review.answer_reviews] == list(answers)
    validate_review(review, answers)
    assert review.answer_reviews[-1].dimensions[0].evidence_quote == "Late-only watermark: exactly-once"
    assert review.coverage == {
        "total_answers": 14, "assessed_answers": 14, "total_turns": len(transcript),
        "covered_turns": len(transcript), "complete": True, "failed_batches": 0,
        "synthesis_complete": True, "unassessed_answer_ids": [],
    }

    primary_turns = []
    for stage, payload in calls:
        if stage != "interview_review":
            continue
        primary_turns.extend(payload["transcript"])
        prompt_ids = {turn["id"] for turn in [*payload["question_context"], *payload["transcript"]]}
        for turn in payload["transcript"]:
            if turn["id"] in payload["score_answer_ids"]:
                assert turn["question_id"] in prompt_ids
    reconstructed = {}
    for turn in primary_turns:
        reconstructed[turn["id"]] = reconstructed.get(turn["id"], "") + turn["text"]
    assert reconstructed == {turn["id"]: turn["text"] for turn in transcript}
    assert calls[-1][0] == "interview_review_synthesis"
    assert any(
        {"answer_id": "A15", "quotes": [SESSION_MARKERS[1]]} in note.get("validated_evidence", [])
        for note in calls[-1][1]["notes"]
    )
    assert any(stage == "interview_answer_synthesis" for stage, _ in calls)
    for marker in SESSION_MARKERS:
        assert marker in review.summary
    markdown = export_review_markdown(review, answers, total, "Engineer", "en")
    assert "Answers assessed: 14 / 14 substantive candidate answers." in markdown
    assert f"Dialogue coverage: {len(transcript)} / {len(transcript)} completed turns." in markdown
    assert long_answer in markdown


@pytest.mark.parametrize("fail_batch,fail_synthesis", [(2, False), (None, True)])
def test_partial_review_distinguishes_missing_dialogue_from_failed_synthesis(monkeypatch, fail_batch, fail_synthesis):
    turns = [turn for index in range(12) for turn in (
        {"speaker": "interviewer", "text": f"Please explain method {index}."},
        {"speaker": "candidate", "text": f"I explained method {index} using evidence."},
    )]
    review, calls = _session_review(monkeypatch, turns, fail_batch=fail_batch, fail_synthesis=fail_synthesis)
    batches = [payload for stage, payload in calls if stage == "interview_review"]
    failed_dialogue = [turn for batch in batches if batch["batch"] == fail_batch for turn in batch["transcript"]]
    missing_answers = [turn["id"] for turn in failed_dialogue if turn["speaker"] == "candidate"]
    assert len(batches) > 1
    assert review.coverage == {
        "total_answers": 12, "assessed_answers": 12 - len(missing_answers), "total_turns": 24,
        "covered_turns": 24 - len(failed_dialogue), "complete": False, "failed_batches": int(bool(fail_batch)),
        "synthesis_complete": not fail_synthesis, "unassessed_answer_ids": missing_answers,
    }
    _, answers, total = prepare_transcript(turns)
    validate_review(review, {answer_id: value for answer_id, value in answers.items() if answer_id not in missing_answers})
    markdown = export_review_markdown(review, answers, total, "Engineer", "en")
    assert "This report is partial." in markdown
    assert ("Dialogue batches unavailable: 1." in markdown) == bool(fail_batch)
    assert ("The session-wide synthesis failed." in markdown) == fail_synthesis


def test_question_only_legacy_session_can_have_complete_summary_without_scores(monkeypatch):
    turns = [
        {"speaker": "interviewer", "text": "Do you have any questions?"},
        {"speaker": "candidate", "text": "Hello, can you tell me about on-call?"},
        {"speaker": "interviewer", "text": "Candidate Q&A marker: rotation is weekly."},
        {"speaker": "candidate", "text": "I expected a weekly rotation."},
        {"speaker": "candidate", "text": "Thank you for your time."},
    ]
    review, calls = _session_review(monkeypatch, turns)
    assert calls[0][1]["score_answer_ids"] == []
    assert "Candidate Q&A marker" in review.summary
    assert review.answer_reviews == []
    assert review.coverage["complete"] and review.coverage["total_answers"] == 0
