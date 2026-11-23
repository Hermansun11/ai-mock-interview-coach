"""Render interview evidence and feedback separately from review generation."""

from datetime import datetime
from zoneinfo import ZoneInfo

import streamlit as st

from coach.product_models import InterviewReview
from coach.voice_review import LABELS, LABELS_EN, prepare_transcript, review_coverage_lines, score_summary
from product_ui import text


def format_time(value, *, date=False):
    if not value:
        return ""
    try:
        timestamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return ""
    aware = timestamp.utcoffset() is not None
    if aware:
        timestamp = timestamp.astimezone(ZoneInfo("Asia/Hong_Kong"))
    pattern = "%Y-%m-%d %H:%M" if date else "%H:%M"
    return timestamp.strftime(pattern) + (" UTC+08:00" if date and aware else "")


def transcript_view(turns, t):
    if not turns:
        st.info(t("这一场没有可查看的转写。", "There is no transcript for this session."))
        return
    st.caption(t("右侧为发言时刻（香港时间 UTC+8），不是面试已用时。", "Times on the right show when each turn was recorded (Hong Kong time, UTC+8), not elapsed interview time."))
    speakers = {
        "candidate": t("你", "You"),
        "interviewer": t("AI 面试官", "AI interviewer"),
        "feedback": t("文字改进建议", "Written coaching"),
    }
    rows = []
    for turn in turns:
        speaker = turn.get("speaker")
        kind = speaker if speaker in speakers else ""
        label = speakers.get(speaker, t("转写", "Transcript"))
        partial = f'<span class="mm-status partial">{t("转写未完成", "Partial transcript")}</span>' if turn.get("final") is False else ""
        stamp = format_time(turn.get("timestamp"))
        time_label = f"<time>{text(stamp)}</time>" if stamp else ""
        rows.append(
            f'<li class="{kind}"><header><b>{text(label)}</b>{partial}{time_label}</header>'
            f'<p>{text(turn.get("text", ""))}</p></li>'
        )
    st.html(f'<ol class="mm-turns">{"".join(rows)}</ol>')


def _original_turns(turns):
    """Group replies under the preceding interviewer turn, with the rubric’s A-number order."""
    groups = []
    current = None
    answer_number = 0
    for turn in turns:
        speaker = turn.get("speaker")
        value = str(turn.get("text", ""))
        if not value.strip():
            continue
        if speaker == "interviewer":
            current = {"prompt": value, "partial": turn.get("final") is False, "answers": []}
            groups.append(current)
        elif speaker == "candidate":
            if current is None:
                current = {"prompt": "", "partial": False, "answers": []}
                groups.append(current)
            answer_id = None
            if turn.get("final") is not False:
                answer_number += 1
                answer_id = f"A{answer_number}"
            current["answers"].append((answer_id, value))
    return groups


def _list(title, values, *, ordered=False):
    tag = "ol" if ordered else "ul"
    entries = "".join(f"<li>{text(value)}</li>" for value in values)
    return f'<div><h3>{text(title)}</h3><{tag}>{entries}</{tag}></div>' if values else ""


def _answer_block(source, answer_id, review, labels, t, *, eligible):
    reference = f'<span class="mm-note">{text(answer_id)}</span>' if answer_id else ""
    content = [f'<div class="mm-answer-voice"><h3>{t("我的原话", "My words")}</h3>{reference}<p>{text(source)}</p></div>']
    if review is None:
        if answer_id is None:
            message = t("转写未完成，未参与评分。", "Partial transcript. This answer was not scored.")
        elif not eligible:
            message = t("候选人反问或流程性发言仅用于对话总结。", "Candidate questions and procedural remarks are used for the dialogue summary.")
        else:
            message = t("此回答不在本报告的评分覆盖范围内。", "This answer is outside the report’s scoring coverage.")
        return "".join(content) + f'<p class="mm-note">{message}</p>'
    for dimension in review.dimensions:
        label = labels[dimension.dimension]
        score = f"{dimension.score} / 5" if dimension.score is not None else t("证据不足", "Insufficient evidence")
        content.append(f'<section class="mm-dimension"><h3>{text(label)} <span class="mm-status">{text(score)}</span></h3>'
                       f'<p><b>{t("AI 判断", "AI assessment")}</b> {text(dimension.explanation)}</p>')
        if dimension.evidence_quote:
            content.append(f'<blockquote class="mm-dimension-quote"><b>{t("证据引用", "Evidence quote")}</b>'
                           f'<p>{text(dimension.evidence_quote)}</p></blockquote>')
        content.append(f'<p class="mm-suggestion"><b>{t("如何改进", "How to improve")}</b> {text(dimension.suggestion)}</p></section>')
    content.append('<div class="mm-recommendations">' + _list(t("回答的优点", "Answer strengths"), review.strengths)
                   + _list(t("回答的不足", "Answer gaps"), review.improvements) + '</div>')
    if review.star is not None:
        fields = (
            (t("情境", "Situation"), review.star.situation), (t("任务", "Task"), review.star.task),
            (t("行动", "Action"), review.star.action), (t("结果", "Result"), review.star.result),
            (t("缺口", "Missing"), review.star.missing),
        )
        rows = "".join(f"<dt>{name}</dt><dd>{text(value or t('未提及', 'Not mentioned'))}</dd>" for name, value in fields)
        content.append(f'<section class="mm-dimension"><h3>{t("STAR 经历题分析", "STAR analysis")}</h3><dl class="mm-star">{rows}</dl></section>')
    return "".join(content)


def show_report(review: InterviewReview, turns, total_answers: int, t, *, english: bool = False,
                transcript_complete: bool = True):
    labels = LABELS_EN if english else LABELS
    averages, overall = score_summary(review)
    dimensions = sum(value is not None for value in averages.values())
    scoped_lines = review_coverage_lines(review, total_answers, language="en" if english else "zh")
    coverage = "".join(f'<p class="mm-note">{text(line)}</p>' for line in scoped_lines)
    coverage += f'<p class="mm-note">{t(f"评估了 {dimensions} / 4 个维度。", f"Assessed {dimensions} of 4 dimensions.")}</p>'
    summary_title = t("总体表现", "Overall performance")
    if review.coverage is not None:
        summary_title = (t("全场总结", "Full-session summary") if review.coverage["complete"] and transcript_complete
                         else t("已覆盖内容总结", "Summary of covered dialogue"))
    score = f'<strong>{overall:.2f}</strong><small>/ 5</small>' if overall is not None else f'<strong>{t("证据不足", "Insufficient evidence")}</strong>'
    score_rows = "".join(
        f'<li>{text(label)}<strong>{f"{averages[name]:.2f} / 5" if averages[name] is not None else t("证据不足", "Insufficient evidence")}</strong></li>'
        for name, label in labels.items()
    )
    by_id = {item.answer_id: item for item in review.answer_reviews}
    _, eligibility, _ = prepare_transcript(turns)
    items = []
    opened = False
    for index, group in enumerate(_original_turns(turns), start=1):
        prompt = group["prompt"] or t("没有对应的面试官转写", "No interviewer transcript")
        preview = prompt[:100].rstrip() + ("…" if len(prompt) > 100 else "")
        assessed = any(answer_id in by_id for answer_id, _ in group["answers"])
        flag = t("已评分", "Assessed") if assessed else t("未评分", "Unassessed")
        disclosure = " open" if assessed and not opened else ""
        opened = opened or assessed
        items.append(f'<details{disclosure}><summary><strong>{index:02}</strong>{text(preview)} '
                     f'<span class="mm-status {"complete" if assessed else ""}">{flag}</span></summary><div class="mm-answer">')
        if group["prompt"]:
            caption = t("面试官原话", "Interviewer’s words")
            if group["partial"]:
                caption += t("（转写未完成）", " (partial transcript)")
            items.append(f'<h3>{caption}</h3><p>{text(prompt)}</p>')
        if not group["answers"]:
            items.append(f'<p class="mm-note">{t("这一段没有收到候选人回答。", "No candidate answer was received here.")}</p>')
        example = review.improved_answer
        for answer_id, value in group["answers"]:
            items.append(_answer_block(value, answer_id, by_id.get(answer_id), labels, t,
                                       eligible=review.coverage is None or answer_id in eligibility))
            if example is not None and example.answer_id == answer_id:
                items.append(f'<section class="mm-dimension"><h3>{t("参考回答", "Example answer")}</h3>'
                             f'<p>{text(example.text)}</p><p class="mm-note">{t("请用真实经历补充占位内容。", "Fill in placeholders with your own experience.")}</p></section>')
        items.append("</div></details>")
    limits = t(
        "各可评分维度等权计算。证据不足的项目不计零分。结果仅供练习。",
        "Scored dimensions carry equal weight. Missing evidence is excluded. For practice only.",
    )
    st.html(f'''
        <article class="mm-report">
          <header class="mm-report-head">
            <div class="mm-report-score"><span>{t("练习综合分", "Overall practice score")}</span>{score}</div>
            <div class="mm-report-summary"><h2>{summary_title}</h2>
              <p>{text(review.summary)}</p>{coverage}</div>
          </header>
          <section><h2>{t("四个评价维度", "Four scoring dimensions")}</h2>
            <ul class="mm-dimensions">{score_rows}</ul><p class="mm-note">{limits}</p></section>
          <section><h2>{t("下一步训练", "What to practice next")}</h2><div class="mm-recommendations">
            {_list(t("做得好的地方", "Overall strengths"), review.strengths)}
            {_list(t("优先改善", "First improvements"), review.improvements)}
            </div>{_list(t("练习计划", "Practice plan"), review.action_plan, ordered=True)}</section>
          <section><h2>{t("逐题复盘", "Question-by-question review")}</h2>{"".join(items)}</section>
        </article>
    ''')
