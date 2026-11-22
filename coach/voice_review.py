"""Evidence-backed practice rubric for dynamically generated voice interviews."""

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

from coach.product_models import InterviewReview, REVIEW_DIMENSIONS

REVIEW_RULES_VERSION = 2
# Count UTF-8 bytes conservatively across languages and reserve room for each
# answer's structured output. These size requests, not the interview itself.
REVIEW_BATCH_BUDGET = 52_000
REVIEW_TURN_PART_BYTES = 12_000
REVIEW_ANSWER_OUTPUT_RESERVE = 6_000
REVIEW_CONTEXT_BUDGET = 26_000
_FLOW_REPLY = re.compile(
    r"(?>(?:好(?:的|吧)?|嗯+|啊+|明白(?:了)?|了解(?:了)?|谢谢(?:你|您)?|"
    r"(?:非常)?感谢(?:你|您)?(?:的时间|的提问|给我这个机会)?|"
    r"您好|你好|早上好|下午好|再见|拜拜|可以开始(?:了)?|准备好了|"
    r"(?:我)?没(?:有|什么)?(?:其他|别的|更多|进一步的?)?问题(?:了)?|"
    r"(?:我)?(?:能|可以)?听(?:得见|到了?)|(?:你|您)?能听(?:见|到)我(?:说话)?吗|"
    r"ok(?:ay)?|all right|alright|sure|got it|i understand|hi|hello|good (?:morning|afternoon)|"
    r"thanks?(?: you)?(?: very much)?(?: for (?:having me|your time|asking|the opportunity))?|"
    r"(?:i (?:do not|don't) have any|no)(?: more| other| further)? questions?(?: for now| at the moment)?|"
    r"i(?: am|'m) ready|goodbye|bye)[\s，、。,.!?？！]*)+",
    re.IGNORECASE,
)
_FLOW_PROMPT = re.compile(
    r"准备好了?吗|可以开始了吗|能听(?:见|到)我(?:说话)?吗|"
    r"\bare you ready\b|\bcan you hear me\b|\bshall we (?:start|begin)\b",
    re.IGNORECASE,
)
_SHORT_CONFIRMATION = re.compile(
    r"(?:yes|yeah|yep|no|是的|是|不是|能|不能|可以)"
    r"(?:[，,]\s*(?:thanks?|thank you|谢谢(?:你|您)?))?[。.!！?？]*",
    re.IGNORECASE,
)
_CANDIDATE_QUESTIONS_INVITE = re.compile(
    r"你(?:这边)?(?:还有|有)什么(?:想问|问题(?:想问)?)|有什么(?:想要|想)?问(?:我|我们|的吗)|"
    r"还有什么问题吗|你(?:也)?可以(?:向我|向我们|问我|问我们)提?问|"
    r"(?:do|did) you have any questions|any questions for (?:me|us)|"
    r"(?:would you|anything you'd) like to ask|opportunity to ask (?:me |us )?questions",
    re.IGNORECASE,
)
_INTERVIEW_RESUMES = re.compile(
    r"^(?:下一题|接下来(?:我|我们|谈谈|聊聊)|回到(?:刚才|面试)|"
    r"请(?:你)?(?:解释|描述|介绍|谈谈|说说)|"
    r"(?:the )?next (?:question|topic)|let(?:'s| us) (?:return to|continue with|move on to)|"
    r"(?:please )?(?:tell me|walk me through|explain|describe)\b|(?:how|why) (?:did|would) you\b)",
    re.IGNORECASE,
)
_CANDIDATE_QUESTION = re.compile(
    r"^(?:(?:我(?:还)?想(?:请)?问(?:一下|的是)?[：:，, ]*|"
    r"请问[，, ]*)(?=\S)|"
    r"(?:我能|我可以)问|(?:能否|可不可以|可以|能不能|能)[请让你您]?\s*(?:问|介绍|说明|解释|说一下|讲讲)|"
    r"(?:请)?(?:你们|您|你)(?:能|可以|会|是怎么|如何|们的)|"
    r"(?:贵公司|团队|这个岗位|公司)(?:是否|有没有|有什么|是如何|通常怎么)|"
    r"(?:贵公司|团队|这个岗位|公司).*(?:吗|呢|[?？])$|"
    r"(?:could|can|would|will|do|did|are|is|have|has|may|should) (?:you|your|we|i|the (?:team|role|company))\b|"
    r"(?:what|when|where|why|how|who|which) (?:is|are|was|were|does|do|did|will|would|can|could|should|has|have)\b|"
    r"i(?:'d| would) like to (?:ask|know)\b|i have (?:a|one|another) question\b|my question is\b)",
    re.IGNORECASE,
)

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


def _review_fingerprint(record: dict[str, Any], version: int) -> str:
    context = {key: record[key] for key in ("company", "role", "mode")}
    context["job_description"] = record.get("job_description", "")
    context["language"] = record.get("language", "zh")
    context["rules_version"] = version
    context["turns"] = [
        [turn.get("speaker"), turn.get("text"), turn.get("final") is not False]
        + ([turn.get("phase")] if version >= 2 else [])
        for turn in record.get("turns", [])
    ]
    return hashlib.sha256(json.dumps(context, sort_keys=True).encode()).hexdigest()


def review_fingerprint(record: dict[str, Any]) -> str:
    """Identify the ordered transcript and job context a review is bound to."""
    return _review_fingerprint(record, REVIEW_RULES_VERSION)


def legacy_review_fingerprint(record: dict[str, Any]) -> str:
    return _review_fingerprint(record, 1)


def _is_substantive(text: str) -> bool:
    if _FLOW_REPLY.fullmatch(text):
        return False
    # A candidate can ask for clarification alongside an otherwise valid answer.
    # Exclude only when every sentence is a question, courtesy, or flow control.
    sentences = re.split(r"(?<=[。！？!?])\s*|(?<=\.)\s+|\n+", text)
    # Remove a short greeting before a question without stripping any original
    # text from the transcript or the evidence checked by the rubric.
    statements = (
        re.sub(r"^(?:你好|您好|不好意思|谢谢(?:你|您)?|hi|hello|thanks?|thank you)[，,]\s*", "", sentence.strip(),
               flags=re.IGNORECASE)
        for sentence in sentences
    )
    return any(
        sentence and not _FLOW_REPLY.fullmatch(sentence) and not _CANDIDATE_QUESTION.match(sentence)
        for sentence in statements
    )


def prepare_transcript(turns: list[dict[str, Any]]) -> tuple[list[dict[str, str]], dict[str, str], int]:
    """Return every completed dialogue turn and the separate set of assessable answers."""
    transcript: list[dict[str, str]] = []
    answers: dict[str, str] = {}
    counts = {"candidate": 0, "interviewer": 0}
    in_candidate_questions = False
    last_prompt = ""
    for turn in turns:
        speaker = turn.get("speaker", "")
        value = str(turn.get("text") or "").strip()
        if turn.get("final") is False or not value or speaker not in counts:
            continue
        counts[speaker] += 1
        item_id = f"{'A' if speaker == 'candidate' else 'I'}{counts[speaker]}"
        item = {"id": item_id, "speaker": speaker, "text": value}
        phase = turn.get("phase")
        if phase in ("interview", "candidate_questions", "closing"):
            item["phase"] = phase
            in_candidate_questions = phase != "interview"
        transcript.append(item)
        if speaker == "candidate":
            flow_confirmation = _SHORT_CONFIRMATION.fullmatch(value) and _FLOW_PROMPT.search(last_prompt)
            if not in_candidate_questions and not flow_confirmation and _is_substantive(value):
                answers[item_id] = value
        else:
            last_prompt = value
            if phase is None:
                if _CANDIDATE_QUESTIONS_INVITE.search(value):
                    in_candidate_questions = True
                elif _INTERVIEW_RESUMES.match(value):
                    in_candidate_questions = False
    return transcript, answers, len(answers)


def review_payload_size(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False).encode("utf-8"))


@dataclass
class ReviewBatch:
    transcript: list[dict[str, Any]] = field(default_factory=list)
    question_context: list[dict[str, Any]] = field(default_factory=list)
    answer_ids: list[str] = field(default_factory=list)


def _turn_parts(turn: dict[str, str]) -> list[dict[str, Any]]:
    value = turn["text"]
    if len(json.dumps(value, ensure_ascii=False).encode("utf-8")) <= REVIEW_TURN_PART_BYTES:
        return [dict(turn)]
    # Slice at a character boundary after budgeting for escaped JSON characters.
    chunks: list[str] = []
    start = size = 0
    for index, char in enumerate(value):
        char_size = len(json.dumps(char, ensure_ascii=False).encode("utf-8")) - 2
        if size + char_size > REVIEW_TURN_PART_BYTES - 2:
            chunks.append(value[start:index])
            start, size = index, 0
        size += char_size
    chunks.append(value[start:])
    return [
        {**turn, "text": chunk, "part": index, "parts": len(chunks)}
        for index, chunk in enumerate(chunks, 1)
    ]


def plan_review_batches(transcript: list[dict[str, str]], answers: dict[str, str]) -> list[ReviewBatch]:
    """Size batches and carry question context across boundaries without counting it twice."""
    prior_question: dict[str, list[dict[str, Any]]] = {}
    pieces: list[dict[str, Any]] = []
    question: list[dict[str, Any]] = []
    for turn in transcript:
        parts = _turn_parts(turn)
        pieces.extend(parts)
        if turn["speaker"] == "interviewer":
            question = parts
        elif question:
            prior_question[turn["id"]] = question
            for part in parts:
                part["question_id"] = question[0]["id"]

    batches: list[ReviewBatch] = []
    batch = ReviewBatch()
    size = 0
    for index, part in enumerate(pieces):
        answer_id = part["id"] if part["id"] in answers else None
        # A split answer's fragments get separate assessments and are synthesized
        # into one answer later. Flush at a question where its next reply would
        # otherwise be forced into the following batch.
        cost = review_payload_size(part) + (REVIEW_ANSWER_OUTPUT_RESERVE if answer_id else 0)
        next_part = pieces[index + 1] if index + 1 < len(pieces) else None
        next_cost = 0
        if part["speaker"] == "interviewer" and next_part and next_part["speaker"] == "candidate":
            next_cost = review_payload_size(next_part)
            if next_part["id"] in answers:
                next_cost += REVIEW_ANSWER_OUTPUT_RESERVE
        if batch.transcript and (
            cost + size > REVIEW_BATCH_BUDGET
            or cost + next_cost <= REVIEW_BATCH_BUDGET < cost + next_cost + size
            or (answer_id is not None and answer_id in batch.answer_ids)
        ):
            batches.append(batch)
            batch, size = ReviewBatch(), 0
        batch.transcript.append(part)
        if answer_id:
            batch.answer_ids.append(answer_id)
        size += cost
    if batch.transcript:
        batches.append(batch)

    offset = 0
    for batch in batches:
        present = {(part["id"], part.get("part", 1)) for part in batch.transcript}
        for part in batch.transcript:
            question = prior_question.get(part["id"], [])
            # For exceptionally long questions, attach the opening and the
            # final part where useful. All middle parts stay in the dialogue.
            context = [question[0], question[-1]] if len(question) > 1 else question
            for earlier in context:
                key = (earlier["id"], earlier.get("part", 1))
                if key not in present:
                    batch.question_context.append(earlier)
                    present.add(key)
        # Include the preceding exchange when a follow-up opens a new batch.
        for earlier in pieces[max(0, offset - 2):offset]:
            key = (earlier["id"], earlier.get("part", 1))
            if key not in present:
                batch.question_context.append(earlier)
                present.add(key)
        offset += len(batch.transcript)
        # Optional context can be limited independently of the primary dialogue.
        while review_payload_size(batch.question_context) > REVIEW_CONTEXT_BUDGET:
            batch.question_context.pop()
    return batches


def validate_review(review: InterviewReview, answers: dict[str, str]) -> None:
    """Scores must cite verbatim text from their own candidate answer."""
    ids = [item.answer_id for item in review.answer_reviews]
    if len(ids) != len(set(ids)) or set(ids) != set(answers):
        raise ValueError("复盘未覆盖所有要求评分的回答，或回答编号重复。")
    if review.improved_answer and review.improved_answer.answer_id not in answers:
        raise ValueError("参考回答引用了不存在的回答编号。")
    for item in review.answer_reviews:
        answer = answers[item.answer_id]
        for dimension in item.dimensions:
            quote = dimension.evidence_quote
            if dimension.score is not None and len(quote.strip()) < 2:
                raise ValueError(f"{item.answer_id} 的评分原话过短，无法构成依据。")
            if quote and quote not in answer:
                raise ValueError(f"{item.answer_id} 的评分依据不是该回答中的原文。")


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


def review_coverage_lines(review: InterviewReview, total_answers: int, language: str = "zh") -> list[str]:
    english = language == "en"
    coverage = getattr(review, "coverage", None)
    if coverage is None:
        assessed = len(review.answer_reviews)
        return [
            f"Legacy scoring coverage: {assessed} / {total_answers} completed candidate answers (up to 10 answers in the first 120 turns)."
            if english else f"旧版评分覆盖 {assessed} / {total_answers} 条已完成的候选人回答（前 120 个轮次内最多 10 条回答）。"
        ]
    assessed = coverage["assessed_answers"]
    total_answers = coverage["total_answers"]
    covered = coverage["covered_turns"]
    total_turns = coverage["total_turns"]
    lines = [
        f"Answers assessed: {assessed} / {total_answers} substantive candidate answers."
        if english else f"回答评估覆盖 {assessed} / {total_answers} 条实质性候选人回答。",
        f"Dialogue coverage: {covered} / {total_turns} completed turns."
        if english else f"对话覆盖 {covered} / {total_turns} 个已完成轮次。",
    ]
    if not coverage["complete"]:
        lines.append(
            "This report is partial. Scores use the available validated assessments."
            if english else "复盘仅部分完成，分数依据已通过核验的回答评估。"
        )
    if coverage["failed_batches"]:
        count = coverage["failed_batches"]
        lines.append(f"Dialogue batches unavailable: {count}." if english else f"未成功处理的对话批次共 {count} 个。")
    if coverage["unassessed_answer_ids"]:
        answer_ids = ", ".join(coverage["unassessed_answer_ids"])
        lines.append(f"Answers awaiting assessment: {answer_ids}." if english else f"未完成评估的回答编号为 {answer_ids}。")
    if not coverage["synthesis_complete"]:
        lines.append(
            "The session-wide synthesis failed. The summary shows available batch findings."
            if english else "全场总结生成失败，当前总结汇集了已处理批次的结果。"
        )
    return lines


def export_review_markdown(review: InterviewReview, answers: dict[str, str], total_answers: int, role: str, language: str = "zh") -> str:
    """Create a downloadable report from validated results and local calculations."""
    averages, overall = score_summary(review)
    t = lambda zh, en: en if language == "en" else zh
    labels = LABELS_EN if language == "en" else LABELS
    not_assessed = t("证据不足", "Insufficient evidence")
    lines = [t("# 语音模拟面试复盘", "# Voice interview practice review"), "", f"{t('岗位', 'Role')}: {role}", "",
             t("本报告基于文字转写，仅供练习；个性化面试的分数不适用于候选人之间的比较。", "This transcript-based report is for practice, not comparison between candidates."),
             "", *review_coverage_lines(review, total_answers, language),
             f"{t('综合分', 'Overall score')}: {f'{overall:.2f} / 5' if overall is not None else not_assessed}",
             t("各维度先对有效分数取平均，再对可评分维度等权平均；无证据的项目不计零分。", "Dimension averages use assessed answers; assessed dimensions are equally weighted. Missing evidence is not scored zero."), ""]
    for name, label in labels.items():
        value = averages[name]
        lines.append(f"- {label}: {f'{value:.2f} / 5' if value is not None else not_assessed}")
    lines.extend(["", t("## 总结", "## Summary"), "", review.summary, ""])
    for item in review.answer_reviews:
        answer_id = item.answer_id
        original = answers.get(answer_id, "")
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


def review_schema(*, synthesis: bool = False) -> dict[str, Any]:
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
    properties = {
        "summary": text, "strengths": texts, "improvements": texts, "action_plan": texts,
        "improved_answer": {"anyOf": [revised, {"type": "null"}]},
    }
    if not synthesis:
        properties["answer_reviews"] = {"type": "array", "items": answer}
    return obj(properties)
