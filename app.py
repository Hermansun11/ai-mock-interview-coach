"""Streamlit UI for the mock interview coach.

Model calls happen only inside button and form handlers. A rerun does not call the model again.
"""

import hashlib
import os
from pathlib import Path

import streamlit as st

from coach.config import LLMSettings, load_dotenv_file, settings_from_env
from coach.errors import LLMConfigError, explain_error
from coach.feedback import dimension_chart_data, export_markdown
from coach.interview import InterviewController, Stage
from coach.llm_client import LLMClient
from coach.offline_demo import (
    OFFLINE_BANNER,
    build_offline_decision,
    build_offline_plan,
    build_offline_report,
)
from coach.resume_parser import parse_pasted_text, parse_pdf

LIVE_NOTICE = (
    "Live mode sends your resume text, the job description, and your answers to the configured "
    "model provider when you submit a form. This app keeps that text in the current session and "
    "does not write it to disk."
)

_RETRY_STAGES = {Stage.PLAN_GENERATION, Stage.ANSWER_ANALYSIS, Stage.REPORT_GENERATION}
_SECRET_KEYS = (
    "LLM_API_KEY",
    "OPENAI_API_KEY",
    "LLM_BASE_URL",
    "LLM_MODEL",
    "LLM_TIMEOUT_SECONDS",
    "LLM_MAX_RETRIES",
)


def main() -> None:
    st.set_page_config(page_title="AI Mock Interview Coach", layout="wide")
    _init_state()
    controller = _controller()
    if _sidebar(controller):
        return
    st.title("AI Mock Interview Coach")
    st.caption("Three main questions, at most one follow-up each. Scores are practice feedback.")
    if _offline_selected(controller):
        st.warning(OFFLINE_BANNER)
    else:
        st.info(LIVE_NOTICE)

    if controller.state.error and controller.state.stage in _RETRY_STAGES:
        st.error(controller.state.error)
        if st.button("Retry this step", type="primary"):
            with st.spinner("Retrying this step..."):
                _retry(controller)
            st.rerun()
    elif controller.state.error:
        st.error(controller.state.error)

    stage = controller.state.stage
    fraction, label = interview_progress(controller)
    st.progress(fraction, text=label)
    if stage in {Stage.MATERIALS, Stage.PLAN_GENERATION}:
        _materials(controller)
    elif stage == Stage.WAITING_FOR_ANSWER:
        _question(controller)
    elif stage == Stage.ANSWER_ANALYSIS:
        st.info(
            "Your answer is saved. Analysis did not finish, so the question has not advanced. "
            "Retry this step. Do not submit the same answer again."
        )
        _transcript(controller)
    elif stage == Stage.REPORT_GENERATION:
        st.info(
            "Your questions and answers are saved. The report was not created. "
            "Retry the report only. You do not need to repeat the interview."
        )
        _transcript(controller)
    elif stage == Stage.DONE and controller.state.report is not None:
        _report(controller)


def interview_progress(controller: InterviewController) -> tuple[float, str]:
    state = controller.state
    if state.stage in {Stage.MATERIALS, Stage.PLAN_GENERATION}:
        return 0.0, "Setup · confirm materials and generate questions"
    if state.stage in {Stage.REPORT_GENERATION, Stage.DONE}:
        label = "Report ready" if state.stage == Stage.DONE else "Preparing report"
        return 1.0, f"{label} · 3 of 3 main questions completed"
    suffix = " · follow-up" if state.pending_followup is not None else ""
    if state.stage == Stage.ANSWER_ANALYSIS:
        suffix += " · answer saved, awaiting analysis"
    return state.question_index / 3, f"Interview · question {state.question_index + 1} of 3{suffix}"


def _init_state() -> None:
    st.session_state.setdefault("resume_draft", "")
    st.session_state.setdefault("paste_box", "")
    st.session_state.setdefault("role_choice", "Data Analyst")
    st.session_state.setdefault("custom_role", "")
    st.session_state.setdefault("jd_text", "")
    st.session_state.setdefault("mode_choice", "Offline demo")


def _controller() -> InterviewController:
    if "controller" not in st.session_state:
        st.session_state.controller = InterviewController()
    return st.session_state.controller


def _sidebar(controller: InterviewController) -> bool:
    """Draw the sidebar. Return True when a reset already reran the script."""
    st.sidebar.header("This session")
    if controller.state.plan is None:
        st.sidebar.radio(
            "Generation mode",
            ["Offline demo", "Live API"],
            key="mode_choice",
            help="Offline demo uses local rules and does not need an API key.",
        )
    else:
        label = "Offline demo" if controller.state.offline else "Live API"
        st.sidebar.write(f"**Mode:** {label}")
        st.sidebar.caption("Reset the interview to change mode.")
    st.sidebar.write(f"**Stage:** {controller.state.stage.value.replace('_', ' ')}")
    if controller.state.plan is not None and controller.state.stage not in {Stage.MATERIALS, Stage.PLAN_GENERATION}:
        number = min(controller.state.question_index + 1, 3)
        st.sidebar.write(f"**Main question:** {number} of 3")
    st.sidebar.write(f"**Answers saved:** {len(controller.state.answers)}")
    if st.sidebar.button("Reset interview"):
        st.session_state.controller = InterviewController()
        st.rerun()
        return True
    return False


def _offline_selected(controller: InterviewController) -> bool:
    if controller.state.plan is None:
        return st.session_state.mode_choice == "Offline demo"
    return controller.state.offline


def _load_uploaded_pdf(data: bytes) -> None:
    """Reparse changed bytes even when a replacement keeps its name and size."""
    signature = hashlib.sha256(data).hexdigest()
    if st.session_state.get("pdf_signature") != signature:
        result = parse_pdf(data)
        st.session_state.pdf_signature = signature
        st.session_state.pdf_result = result
        if result.error is None:
            st.session_state.resume_draft = result.text


def _materials(controller: InterviewController) -> None:
    st.subheader("1. Resume")
    st.caption(
        "Upload a text-based PDF, or paste the resume. You can edit the text before questions are created. "
        "Sample files live in samples/."
    )
    upload = st.file_uploader("Text-based PDF", type=["pdf"])
    if upload is not None:
        _load_uploaded_pdf(upload.getvalue())
    pdf_result = st.session_state.get("pdf_result")
    if pdf_result is not None:
        if pdf_result.error:
            st.error(pdf_result.error)
        else:
            for warning in pdf_result.warnings:
                st.warning(warning)

    st.text_area("Paste resume text if the PDF cannot be read", key="paste_box", height=140)
    if st.button("Use pasted text"):
        pasted = parse_pasted_text(st.session_state.paste_box)
        st.session_state.paste_result = pasted
        if pasted.error is None:
            st.session_state.resume_draft = pasted.text
    paste_result = st.session_state.get("paste_result")
    if paste_result is not None:
        if paste_result.error:
            st.error(paste_result.error)
        else:
            for warning in paste_result.warnings:
                st.warning(warning)

    st.text_area(
        "Resume text that will be used (preview and edit)",
        key="resume_draft",
        height=260,
    )

    st.subheader("2. Target role")
    st.selectbox("Role", ["Data Analyst", "Software Engineer", "Custom"], key="role_choice")
    st.text_input(
        "Custom role name",
        key="custom_role",
        disabled=st.session_state.role_choice != "Custom",
    )
    st.text_area("Job description (optional)", key="jd_text", height=160)
    st.caption(
        "With no job description, questions use a labeled generic competency template for the role. "
        "If the description asks for a skill the resume does not show, a question may be marked hypothetical."
    )

    with st.form("generate_plan"):
        st.caption("This button is what creates the three questions. Refreshing the page does not.")
        submitted = st.form_submit_button("Generate interview plan", type="primary")
    if submitted:
        with st.spinner("Creating the interview plan..."):
            _generate_plan(controller)
        st.rerun()


def _question(controller: InterviewController) -> None:
    prompt = _current_prompt(controller)
    plan = controller.state.plan
    assert plan is not None
    st.subheader("Interview plan")
    if plan.competency_source == "generic_template":
        st.info("Generic competency template: no job description was provided, so role competencies come from the built-in template.")
    else:
        st.caption("Competencies and questions are tied to the job description pasted for this session.")
    with st.expander("Resume highlights and competencies", expanded=False):
        for highlight in plan.resume_highlights:
            st.write(f"- {highlight}")
        st.write("**Competencies**")
        for competency in plan.role_competencies:
            st.write(f"- {competency}")

    title = f"Main question {prompt['number']} of 3"
    if prompt["is_followup"]:
        title += " · follow-up"
    st.subheader(title)
    badges = []
    if prompt["is_hypothetical"]:
        badges.append("Hypothetical — this does not claim you did the work")
    if prompt["experience_based"]:
        badges.append("Past-experience question")
    else:
        badges.append("STAR will not be forced on this question")
    st.caption(" · ".join(badges))
    if prompt["gap"]:
        st.caption(f"Gap noted: {prompt['gap']}")
    st.markdown(prompt["text"])
    with st.expander("Why this is being asked"):
        st.write(f"**Competency:** {prompt['competency']}")
        st.write(f"**Resume evidence:** {prompt['evidence']}")
        st.write(f"**Assessment goal:** {prompt['goal']}")

    form_key = f"answer-{prompt['number']}-{int(prompt['is_followup'])}"
    with st.form(form_key, clear_on_submit=True):
        answer = st.text_area(
            "Your answer",
            height=180,
            placeholder="If you have no such experience, say so. You will not be pressed for a story you do not have.",
        )
        submitted = st.form_submit_button("Submit answer", type="primary")
    if submitted:
        with st.spinner("Saving the answer and preparing the next step..."):
            _submit_answer(controller, answer)
        st.rerun()
    _transcript(controller)


def _report(controller: InterviewController) -> None:
    state = controller.state
    assert state.plan is not None and state.report is not None
    markdown = export_markdown(
        role=state.role,
        job_description=state.job_description,
        plan=state.plan,
        answers=state.answers,
        report=state.report,
    )
    st.download_button(
        "Download Markdown report",
        data=markdown,
        file_name="interview-report.md",
        mime="text/markdown",
        type="primary",
    )
    st.subheader("Practice dimension scores")
    data = {name: score for name, score in dimension_chart_data(state.report).items() if score is not None}
    if data:
        st.bar_chart({"Dimension": list(data), "Average score": list(data.values())},
                     x="Dimension", y="Average score", horizontal=True)
        st.caption("Average assessed scores, 1–5. Unassessed dimensions are omitted, not scored zero.")
    else:
        st.caption("No assessed dimension scores to chart.")
    st.markdown(markdown)


def _current_prompt(controller: InterviewController) -> dict:
    question = controller.current_question()
    pending = controller.state.pending_followup
    if pending is not None:
        return {
            "number": controller.state.question_index + 1,
            "text": pending.text,
            "is_followup": True,
            "is_hypothetical": pending.is_hypothetical or question.is_hypothetical,
            "experience_based": question.experience_based and not pending.is_hypothetical,
            "competency": question.target_competency,
            "evidence": question.resume_evidence,
            "goal": question.assessment_goal,
            "gap": pending.missing_information,
        }
    return {
        "number": controller.state.question_index + 1,
        "text": question.text,
        "is_followup": False,
        "is_hypothetical": question.is_hypothetical,
        "experience_based": question.experience_based,
        "competency": question.target_competency,
        "evidence": question.resume_evidence,
        "goal": question.assessment_goal,
        "gap": "",
    }


def _transcript(controller: InterviewController) -> None:
    st.subheader("Question and answer record")
    if not controller.state.answers:
        st.caption("No answers yet.")
        return
    for record in controller.state.answers:
        kind = "Follow-up" if record.is_followup else "Main question"
        st.markdown(f"**{record.question_id} · {record.id} · {kind}**")
        st.markdown(f"*Q:* {record.question_text}")
        st.markdown(record.answer_text)
        st.divider()


def _generate_plan(controller: InterviewController) -> None:
    offline = st.session_state.mode_choice == "Offline demo"
    try:
        controller.set_offline(offline)
        controller.confirm_materials(
            st.session_state.resume_draft,
            _selected_role(),
            st.session_state.jd_text,
        )
        if offline:
            plan = build_offline_plan(
                controller.state.resume_text,
                controller.state.role,
                controller.state.job_description,
            )
        else:
            settings = _settings()
            plan = _client(settings).generate_plan(
                controller.state.resume_text,
                controller.state.role,
                controller.state.job_description,
            )
        controller.set_plan(plan)
    except Exception as exc:
        controller.mark_error(explain_error(exc))


def _submit_answer(controller: InterviewController, answer: str) -> None:
    try:
        controller.submit_answer(answer)
    except Exception as exc:
        controller.mark_error(explain_error(exc))
        return
    try:
        _analyze_saved_answer(controller)
    except Exception as exc:
        controller.mark_error(explain_error(exc))


def _analyze_saved_answer(controller: InterviewController) -> None:
    """Run only after an answer is already stored, or when retrying that saved answer."""
    if controller.state.offline:
        decision = build_offline_decision(controller)
    else:
        question = controller.current_question()
        latest = controller.latest_answer()
        prior = controller.state.answers[:-1]
        decision = _client(_settings()).analyze_answer(
            role=controller.state.role,
            question=question,
            asked_text=latest.question_text,
            answer_text=latest.answer_text,
            prior_answers=prior,
            remaining_followups=controller.remaining_followup_quota(),
        )
    controller.resolve_answer(decision)
    if controller.state.stage == Stage.REPORT_GENERATION:
        _write_report(controller)


def _write_report(controller: InterviewController) -> None:
    if controller.state.offline:
        report = build_offline_report(controller)
    else:
        state = controller.state
        assert state.plan is not None
        report = _client(_settings()).generate_feedback(
            role=state.role,
            job_description=state.job_description,
            plan=state.plan,
            answers=state.answers,
        )
    controller.set_report(report)


def _retry(controller: InterviewController) -> None:
    try:
        stage = controller.state.stage
        if stage == Stage.PLAN_GENERATION:
            if controller.state.offline:
                plan = build_offline_plan(
                    controller.state.resume_text,
                    controller.state.role,
                    controller.state.job_description,
                )
            else:
                plan = _client(_settings()).generate_plan(
                    controller.state.resume_text,
                    controller.state.role,
                    controller.state.job_description,
                )
            controller.set_plan(plan)
        elif stage == Stage.ANSWER_ANALYSIS:
            _analyze_saved_answer(controller)
        elif stage == Stage.REPORT_GENERATION:
            _write_report(controller)
        else:
            controller.mark_error("There is no failed step to retry.")
    except Exception as exc:
        controller.mark_error(explain_error(exc))


def _selected_role() -> str:
    if st.session_state.role_choice == "Custom":
        return st.session_state.custom_role.strip()
    return st.session_state.role_choice


def _settings() -> LLMSettings:
    load_dotenv_file(Path(".env"))
    return settings_from_env(os.environ, _secret_values())


def _secret_values() -> dict:
    try:
        data = st.secrets
        return {key: data[key] for key in _SECRET_KEYS if key in data}
    except Exception:
        return {}


def _client(settings: LLMSettings) -> LLMClient:
    if not settings.api_key:
        raise LLMConfigError(
            "No API key is configured. Set LLM_API_KEY in the environment or "
            ".streamlit/secrets.toml, or switch to offline demo mode. "
            "Automatic retry has stopped."
        )
    return LLMClient(
        api_key=settings.api_key,
        base_url=settings.base_url,
        model=settings.model,
        timeout=settings.timeout_seconds,
        max_retries=settings.max_retries,
    )


if __name__ == "__main__":
    main()
