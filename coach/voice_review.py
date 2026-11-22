"""Evidence-backed practice rubric for dynamically generated voice interviews."""

import hashlib
import json
import re
from typing import Any

from coach.product_models import InterviewReview, REVIEW_DIMENSIONS

REVIEW_RULES_VERSION = 1
MAX_ANSWERS = 10
MAX_TURNS = 120
MAX_ANSWER_CHARS = 8000
LABELS = {
    "relevance": "相关性",
    "specificity": "具体性与证据",
    "logic": "逻辑与清晰度",
    "reasoning": "推理与反思",
}
LABELS_EN = {
    "relevance": "Relevance",
    "specificity": "Specificity and evidence",
    "logic": "Logic and clarity",
    "reasoning": "Reasoning and reflection",
}
RUBRIC = """\
四个维度采用 1–5 分行为锚点；先看实际内容，不能因篇幅、口音、自信或流畅而自动加分。
1=根据回答内容可见明显偏题或该维度存在重大缺陷；2=部分相关但存在重大缺口；
3=基本回答且有一定依据，但关键细节、结构或解释不充分；
4=相关、清楚且有具体支持，仅有少量重要缺口；
5=针对该题完整、具体、有依据，并清楚解释选择或权衡。
相关性 relevance：1 明显偏题；3 回应了一部分；5 覆盖核心问题及岗位能力。
具体性与证据 specificity：1 有回答但内容空泛；3 有行动或方法但缺关键细节；5 有相关的行动、方法及适当结果。不是所有题都要求数字。
逻辑与清晰度 logic：1 有明显混乱或矛盾；3 主旨可理解但结构不完整；5 要点清楚且有连贯结构。不评价声音、口音、语速或口吃。
推理与反思 reasoning：1 给出明显缺陷或矛盾但未解释；3 提及原因但权衡不足；5 清楚解释选择、权衡、局限或下一步。
维度无足够文字证据时 score=null，不是零分。不能从表达流畅推断技术正确。
"""
RUBRIC_EN = """\
Assess the actual answer on four dimensions using 1–5 behavioral anchors. Do not reward length, accent, confidence, or fluency alone.
1 = clearly off-topic or a major observable flaw; 2 = partly relevant with major gaps;
3 = basically answers with some support, but key details, structure, or explanations are missing;
4 = relevant, clear, and specific with only minor important gaps;
5 = complete, specific, supported, and explains choices or trade-offs clearly.
Relevance: 1 off-topic; 3 addresses part of the question; 5 covers the core question and job competency.
Specificity and evidence: 1 vague; 3 names an action or method but lacks key details; 5 gives relevant actions, methods, and appropriate outcomes. Numbers are not required for every question.
Logic and clarity: 1 substantially disorganized or contradictory; 3 understandable but incomplete; 5 clear and coherent. Do not assess voice, accent, speed, or stutter.
Reasoning and reflection: 1 an observable flaw or contradiction without explanation; 3 gives a reason but little trade-off; 5 explains choices, trade-offs, limitations, or next steps.
If textual evidence is insufficient, use score=null, not zero. Fluent language does not prove technical correctness.
"""


def review_fingerprint(record: dict[str, Any]) -> str:
    """Identify the ordered transcript and job context a review is bound to."""
    context = {key: record[key] for key in ("company", "role", "mode")}
    context["job_description"] = record.get("job_description", "")
    context["language"] = record.get("language", "zh")
    context["rules_version"] = REVIEW_RULES_VERSION
    context["turns"] = [
        [turn.get("speaker"), turn.get("text"), turn.get("final") is not False]
        for turn in record.get("turns", [])
    ]
    return hashlib.sha256(json.dumps(context, sort_keys=True).encode()).hexdigest()


def prepare_transcript(turns: list[dict[str, Any]]) -> tuple[list[dict[str, str]], dict[str, str], int]:
    """Assign stable IDs, bound model input, and report full candidate-answer count."""
    transcript: list[dict[str, str]] = []
    answers: dict[str, str] = {}
    total_answers = 0
    interviewer_count = 0
    for index, turn in enumerate(turn for turn in turns if turn.get("final") is not False):
        speaker = str(turn.get("speaker", ""))
        text = str(turn.get("text", "")).strip()
        if not text or speaker not in {"candidate", "interviewer"}:
            continue
        if speaker == "candidate":
            total_answers += 1
            item_id = f"A{total_answers}"
            if index < MAX_TURNS and len(answers) < MAX_ANSWERS:
                answers[item_id] = text[:MAX_ANSWER_CHARS]
        else:
            interviewer_count += 1
            item_id = f"I{interviewer_count}"
        if index < MAX_TURNS:
            transcript.append({"id": item_id, "speaker": speaker, "text": text[:MAX_ANSWER_CHARS]})
    return transcript, answers, total_answers


def validate_review(review: InterviewReview, answers: dict[str, str]) -> None:
    """Scores must cite verbatim text from their own candidate answer."""
    ids = [item.answer_id for item in review.answer_reviews]
    if len(ids) != len(set(ids)) or set(ids) != set(answers):
        raise ValueError("复盘未覆盖所有要求评分的回答，或回答编号重复。")
    if review.improved_answer and review.improved_answer.answer_id not in answers:
        raise ValueError("参考回答引用了不存在的回答编号。")
    for item in review.answer_reviews:
        answer = _normalize(answers[item.answer_id])
        for dimension in item.dimensions:
            quote = _normalize(dimension.evidence_quote)
            if dimension.score is not None and len(quote) < 2:
                raise ValueError(f"{item.answer_id} 的评分原话过短，无法构成依据。")
            if quote and quote not in answer:
                raise ValueError(f"{item.answer_id} 的评分依据不是该回答中的原文。")


def _normalize(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip().casefold()


def score_summary(review: InterviewReview) -> tuple[dict[str, float | None], float | None]:
    """Equal-weight each assessed dimension, excluding null scores."""
    averages: dict[str, float | None] = {}
    for name in REVIEW_DIMENSIONS:
        values = [d.score for answer in review.answer_reviews for d in answer.dimensions
                  if d.dimension == name and d.score is not None]
        averages[name] = round(sum(values) / len(values), 2) if values else None
    available = [value for value in averages.values() if value is not None]
    # Use unrounded dimension averages to avoid rounding the final score twice.
    raw = []
    for name in REVIEW_DIMENSIONS:
        values = [d.score for a in review.answer_reviews for d in a.dimensions if d.dimension == name and d.score is not None]
        if values:
            raw.append(sum(values) / len(values))
    return averages, round(sum(raw) / len(raw), 2) if available else None


def export_review_markdown(review: InterviewReview, answers: dict[str, str], total_answers: int, role: str, language: str = "zh") -> str:
    """Create a downloadable report from validated results and local calculations."""
    averages, overall = score_summary(review)
    t = lambda zh, en: en if language == "en" else zh
    labels = LABELS_EN if language == "en" else LABELS
    not_assessed = t("证据不足", "Insufficient evidence")
    lines = [t("# 语音模拟面试复盘", "# Voice interview practice review"), "", f"{t('岗位', 'Role')}: {role}", "",
             t("本报告基于文字转写，仅供练习；个性化面试的分数不适用于候选人之间的比较。", "This transcript-based report is for practice, not comparison between candidates."),
             "", t(f"覆盖回答：{len(review.answer_reviews)} / {total_answers}（最多前 10 条回答、前 120 条对话）。", f"Answers assessed: {len(review.answer_reviews)} / {total_answers} (up to 10 answers in the first 120 turns)."),
             f"{t('综合分', 'Overall score')}: {f'{overall:.2f} / 5' if overall is not None else not_assessed}",
             t("各维度先对有效分数取平均，再对可评分维度等权平均；无证据的项目不计零分。", "Dimension averages use assessed answers; assessed dimensions are equally weighted. Missing evidence is not scored zero."), ""]
    for name, label in labels.items():
        value = averages[name]
        lines.append(f"- {label}: {f'{value:.2f} / 5' if value is not None else not_assessed}")
    lines.extend(["", t("## 总结", "## Summary"), "", review.summary, ""])
    by_id = {item.answer_id: item for item in review.answer_reviews}
    for answer_id, original in answers.items():
        item = by_id[answer_id]
        lines.extend([f"## {answer_id} {t('回答', 'Answer')}", "", original, ""])
        for dimension in item.dimensions:
            value = f"{dimension.score} / 5" if dimension.score is not None else not_assessed
            lines.extend([f"### {labels[dimension.dimension]}: {value}", ""])
            if dimension.evidence_quote:
                lines.append(f"{t('原话依据', 'Evidence quote')}: {dimension.evidence_quote}")
            lines.extend([f"{t('说明', 'Explanation')}: {dimension.explanation}", f"{t('改进', 'Suggestion')}: {dimension.suggestion}", ""])
        for heading, values in ((t("优点", "Strengths"), item.strengths), (t("可改进", "Improvements"), item.improvements)):
            lines.extend([f"### {heading}", "", *[f"- {value}" for value in values], ""])
        if item.star is not None:
            lines.extend([t("### STAR 经历题分析", "### STAR analysis"), ""])
            for label, value in ((t("情境","Situation"), item.star.situation), (t("任务","Task"), item.star.task),
                                 (t("行动","Action"), item.star.action), (t("结果","Result"), item.star.result), (t("缺口","Gaps"), item.star.missing)):
                lines.append(f"- {label}: {value or t('未提及','Not mentioned')}")
            lines.append("")
    if review.improved_answer is not None:
        lines.extend([f"## {t('参考回答','Suggested answer')} ({review.improved_answer.answer_id})", "", review.improved_answer.text,
                      "", t("请将占位内容替换为自己的真实经历。", "Replace placeholders with your actual experience."), ""])
    for heading, values in ((t("总体优点","Overall strengths"), review.strengths), (t("总体改进","Overall improvements"), review.improvements), (t("下一步训练计划","Action plan"), review.action_plan)):
        lines.extend([f"## {heading}", "", *[f"- {value}" for value in values], ""])
    lines.extend([t("## 评分标准", "## Scoring rubric"), "", RUBRIC_EN if language == "en" else RUBRIC, ""])
    return "\n".join(lines)


def review_schema() -> dict[str, Any]:
    """Provider-compatible strict JSON schema; business constraints are checked locally."""
    text = {"type": "string"}
    texts = {"type": "array", "items": text}
    def obj(properties: dict[str, Any]) -> dict[str, Any]:
        return {"type": "object", "additionalProperties": False, "properties": properties, "required": list(properties)}
    dimension = obj({
        "dimension": {"type": "string", "enum": list(REVIEW_DIMENSIONS)},
        "score": {"type": ["integer", "null"]}, "evidence_quote": text,
        "explanation": text, "suggestion": text,
    })
    star = obj({"situation": text, "task": text, "action": text, "result": text, "missing": text})
    answer = obj({
        "answer_id": text,
        "question_type": {"type": "string", "enum": ["experience", "technical", "hypothetical", "other"]},
        "dimensions": {"type": "array", "items": dimension},
        "strengths": texts, "improvements": texts, "star": {"anyOf": [star, {"type": "null"}]},
    })
    revised = obj({"answer_id": text, "text": text})
    return obj({
        "summary": text, "strengths": texts, "improvements": texts, "action_plan": texts,
        "answer_reviews": {"type": "array", "items": answer},
        "improved_answer": {"anyOf": [revised, {"type": "null"}]},
    })
