"""AI Mock Interview Coach — preparation, realtime interview, records, and settings."""

from __future__ import annotations

import hashlib
import json
import logging
import random
import re
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import streamlit as st
from pydantic import ValidationError

from coach import desktop_services
from coach.deployment import SECRET_FIELDS, environment_value
from coach.firecrawl_service import FirecrawlDiscovery, discovery_cache_key, search_public_interview_experience
from coach.interview_prompt import build_realtime_instructions
from coach.openai_service import (
    RESEARCH_SUMMARY_PROMPT_VERSION,
    create_realtime_credential,
    generate_interview_review,
    parse_resume_image,
    research_interview_experience,
)
from coach.product_models import CandidateProfile, InterviewMode, OpenAIProductSettings, ResearchBrief, ResearchSource
from coach.resume_parser import ParseResult, parse_resume_upload
from coach.voice_review import (
    RUBRIC, RUBRIC_EN, export_review_markdown, legacy_review_fingerprint, prepare_transcript,
    review_coverage_lines, review_fingerprint, validate_review,
)
from product_ui import apply_styles, brand, heading, section as _section_header, steps, text as _html
from review_view import format_time, show_report, transcript_view
from voice_component import realtime_voice_component
from workspace_component import StoredDiscovery, StoredReview, StoredSimulation, StoredWorkspace, browser_workspace
from service_settings import SETTINGS_PAGE, show_service_settings

APP_ROOT = Path(__file__).resolve().parent
logger = logging.getLogger(__name__)
PAGES = ("AI 面试", "记录")
EMPTY_DISCOVERY_TTL = 300
MAX_RESEARCH_SEARCHES = 5
RANDOM_INTERVIEW_VOICES = ("marin", "cedar", "coral", "sage", "verse", "alloy")
REALTIME_VOICE_PRESETS = frozenset((*RANDOM_INTERVIEW_VOICES, "ash", "ballad", "echo", "shimmer"))
MODE_LABELS = {InterviewMode.SIMULATION: "模拟模式", InterviewMode.TRAINING: "训练模式"}
SIMULATION_DURATIONS = (10, 20, 30, 40)
DEFAULT_SIMULATION_MINUTES = 20


@dataclass(frozen=True)
class ResumeAttachment:
    upload_id: str
    signature: str
    filename: str
    data: bytes
    result: ParseResult


def _t(zh: str, en: str) -> str:
    return en if st.session_state.get("ui_language", "zh") == "en" else zh


def _language_locked() -> bool:
    if not st.session_state.realtime_secret:
        return False
    session_id = st.session_state.interview_session_id
    if st.session_state.get("voice_attempt_id"):
        return _visible_voice_ack() is None
    component = st.session_state.get(f"realtime_interview_{session_id}", {}) or {}
    return not bool(component.get("result"))


def _language_changed() -> None:
    # Do not relabel a completed interview; old records keep their own language.
    if not st.session_state.realtime_secret and st.session_state.profile is not None:
        st.session_state.profile = st.session_state.profile.model_copy(update={"language": st.session_state.ui_language})
        st.session_state.research = None


def main() -> None:
    st.set_page_config(page_title="MockMate | AI Interview Coach", page_icon="🎙️", layout="wide")
    _init_state()
    _restore_browser_workspace()
    apply_styles()
    storage = st.empty()
    if not st.session_state.browser_workspace_ready:
        _publish_browser_workspace(storage)
        st.caption(_t("正在恢复面试资料…", "Restoring interview details…"))
        st.stop()
    _receive_browser_receipt()
    _receive_voice_result()
    locked = _language_locked()
    desktop_store = desktop_services.current()
    page_labels = {"AI 面试": _t("AI 面试", "Interview"), "记录": _t("记录", "Records")}
    pages = PAGES
    if desktop_store is not None:
        pages = (*PAGES, SETTINGS_PAGE)
        page_labels[SETTINGS_PAGE] = _t("服务设置", "Service settings")
    with st.container(key="product_nav"):
        left, middle, right = st.columns([1.2, 2.5, 1.3], vertical_alignment="center")
        with left:
            brand()
        with middle:
            page = st.radio(_t("功能导航", "Navigation"), pages, key="page", horizontal=True,
                            label_visibility="collapsed", disabled=locked,
                            format_func=page_labels.__getitem__, on_change=_close_report)
        with right:
            st.radio("Language / 语言", ["zh", "en"], format_func=lambda value: "中文" if value == "zh" else "English",
                     key="ui_language", horizontal=True, label_visibility="collapsed", disabled=locked, on_change=_language_changed)
        if locked:
            st.caption(_t("面试进行中，导航和语言已锁定。", "Navigation and language are locked during the interview."))
    if desktop_store is not None and page == SETTINGS_PAGE:
        show_service_settings(desktop_store, _t)
    elif page == "AI 面试":
        if desktop_store is not None and not locked and desktop_store.status("openai") != "configured":
            st.warning(_t("开始面试前，请在服务设置配置 OpenAI Key。", "Configure your OpenAI key in Service settings before starting an interview."))
            st.button(_t("打开服务设置", "Open service settings"), on_click=_open_service_settings)
            _publish_browser_workspace(storage)
            return
        _interview_page()
    else:
        _records_page()
    _publish_browser_workspace(storage)


def _init_state() -> None:
    state = st.session_state
    desktop_store = desktop_services.current()
    if "resume_attachment" not in state:
        # The old state could retain an already removed file. Only carry forward plain text.
        attached = bool(state.get("resume_filename") or state.get("resume_signature") or state.get("resume_bytes"))
        if attached:
            state.resume_text = ""
        else:
            state.resume_draft = state.get("resume_text", "")
        for key in ("resume_filename", "resume_signature", "resume_bytes", "resume_result"):
            state.pop(key, None)
    if "research_summary_cache" not in state and "research_cache" in state:
        state.pop("research_cache", None)
        if not state.get("realtime_secret"):
            state.research = None
    defaults = {
        "page": "AI 面试",
        "ui_language": "zh",
        "resume_draft": "",
        "resume_attachment": None,
        "resume_uploader_generation": 0,
        "company_name": "",
        "role_name": "",
        "job_description": "",
        "profile": None,
        "research": None,
        "research_discovery_cache": {},
        "research_last_failure": None,
        "research_summary_cache": {},
        "research_inflight": {},
        "research_skipped": False,
        "firecrawl_credits_used": 0,
        "firecrawl_search_runs": 0,
        "realtime_secret": "",
        "realtime_model_for_secret": "",
        "realtime_secret_expires_at": None,
        "voice_issue_inflight": {},
        "interview_voice": "",
        "voice_input_mode": "自动语音",
        "simulation_minutes": DEFAULT_SIMULATION_MINUTES,
        "locked_simulation_minutes": None,
        "interview_session_id": "",
        "voice_attempt_id": "",
        "voice_acknowledgement": None,
        "training_turns": [],
        "session_records": [],
        "interview_reviews": {},
        "browser_bridge_id": None,
        "browser_workspace_ready": False,
        "browser_workspace_available": False,
        "browser_record_saves": {},
        "browser_review_saves": {},
        "secret_settings_loaded": False,
    }
    if "page" not in state and desktop_store is not None and desktop_store.status("openai") != "configured":
        defaults["page"] = SETTINGS_PAGE
    defaults.update({
        field: "" for name, field in SECRET_FIELDS.items()
        if desktop_store is None or name not in desktop_services.ACCOUNT_BY_SETTING
    })
    for key, value in defaults.items():
        state.setdefault(key, value)
    if state.browser_bridge_id is None:
        state.browser_bridge_id = uuid.uuid4().hex
    if not state.secret_settings_loaded and desktop_store is None:
        _load_secret_defaults()
        state.secret_settings_loaded = True


def _restore_browser_workspace() -> None:
    state = st.session_state
    if state.browser_workspace_ready:
        return
    restored = (state.get("browser_workspace") or {}).get("restored")
    if not isinstance(restored, dict):
        return
    state.browser_workspace_ready = True
    state.browser_workspace_available = restored.get("available") is True
    records = restored.get("records")
    for raw in records if isinstance(records, list) else ():
        try:
            record = StoredSimulation.model_validate(raw).model_dump()
        except ValidationError:
            continue
        if all(existing.get("id") != record["id"] for existing in state.session_records):
            state.session_records.append(record)
    state.session_records.sort(key=lambda record: record.get("ended_at", ""))
    _restore_browser_reviews(restored.get("reviews"))
    if state.profile or any(state.get(key) for key in ("resume_text", "resume_draft", "company_name", "role_name", "job_description")):
        return
    try:
        workspace = StoredWorkspace.model_validate(restored.get("workspace") or {})
    except ValidationError:
        return
    state.resume_draft = state.resume_text = workspace.resume_text
    state.company_name = workspace.company_name
    state.role_name = workspace.role_name
    state.job_description = workspace.job_description
    state.ui_language = workspace.language
    try:
        profile = _candidate_profile()
    except ValidationError:
        return
    if workspace.confirmed:
        state.profile = profile
        state.research_skipped = workspace.research_skipped
        _reset_voice_attempt(uuid.uuid4().hex)
    discovery = workspace.discovery
    if discovery and (discovery.policy, discovery.query) == discovery_cache_key(profile.company_name, profile.role_name):
        state.research_discovery_cache[(discovery.policy, discovery.query)] = (FirecrawlDiscovery(
            discovery.sources, 0, discovery.searched_domains, discovery.limitations, discovery.failed_domains,
        ), None)
        state.research_summary_cache.update(workspace.summaries)


def _restore_browser_reviews(raw_reviews) -> None:
    if not isinstance(raw_reviews, list):
        return
    state = st.session_state
    records = {record["id"]: record for record in state.session_records if record.get("id")}
    for raw in raw_reviews:
        try:
            stored = StoredReview.model_validate(raw)
            record = records.get(stored.record_id)
            if (
                not record
                or record.get("snapshot_fingerprint") != stored.snapshot_fingerprint
                or review_fingerprint(record) != stored.transcript_version
            ):
                continue
            transcript, eligible, total = prepare_transcript(record["turns"])
            report = stored.report
            coverage = report.coverage
            sources = eligible if coverage is not None else {
                turn["id"]: turn["text"] for turn in transcript if turn["speaker"] == "candidate"
            }
            ids = {answer.answer_id for answer in report.answer_reviews}
            if not ids.issubset(sources):
                continue
            validate_review(report, {answer_id: sources[answer_id] for answer_id in ids})
            if coverage is not None and (
                coverage["total_answers"] != total
                or coverage["assessed_answers"] != len(ids)
                or coverage["total_turns"] != len(transcript)
                or not 0 <= coverage["covered_turns"] <= len(transcript)
                or coverage["failed_batches"] < 0
                or set(coverage["unassessed_answer_ids"]) != set(eligible) - ids
                or (coverage["complete"] and (
                    len(ids) != total or coverage["covered_turns"] != len(transcript)
                    or coverage["failed_batches"] or not coverage["synthesis_complete"]
                ))
            ):
                continue
        except (ValueError, TypeError):
            continue
        key = stored.record_id, stored.transcript_version
        state.interview_reviews.setdefault(key, report)
        state.browser_review_saves.setdefault(key, (0, "saved"))


def _pending_browser_review() -> tuple[dict | None, int | None]:
    state = st.session_state
    saves = state.browser_review_saves
    records = {record["id"]: record for record in state.session_records if record.get("id")}
    for key, (attempt, status) in saves.items():
        if status != "pending":
            continue
        record_id, version = key
        record = records.get(record_id)
        report = state.interview_reviews.get(key)
        if record is None or report is None or not record.get("snapshot_fingerprint") or version != review_fingerprint(record):
            saves[key] = (attempt, "failed")
            continue
        stored = StoredReview(record_id=record_id, transcript_version=version,
                              snapshot_fingerprint=record["snapshot_fingerprint"], report=report.model_dump(mode="json"))
        return stored.model_dump(mode="json"), attempt
    return None, None


def _publish_browser_workspace(container) -> None:
    state = st.session_state
    profile = state.profile
    workspace = StoredWorkspace(
        resume_text=profile.resume_text if profile else state.resume_draft,
        company_name=profile.company_name if profile else state.company_name,
        role_name=profile.role_name if profile else state.role_name,
        job_description=profile.job_description if profile else state.job_description,
        language=state.ui_language,
        confirmed=profile is not None,
        research_skipped=state.research_skipped,
    )
    if profile is None and state.research_discovery_cache:
        try:
            profile = _candidate_profile()
        except ValidationError:
            pass
    if profile:
        policy, query = discovery_cache_key(profile.company_name, profile.role_name)
        discovery = _get_discovery((policy, query))
        if discovery and discovery.sources:
            workspace.discovery = StoredDiscovery(
                policy=policy, query=query, sources=[source.model_dump(mode="json") for source in discovery.sources], searched_domains=discovery.searched_domains,
                failed_domains=discovery.failed_domains, limitations=discovery.limitations,
            )
            key = _summary_cache_key(profile, discovery.sources, _text_model())
            if key in state.research_summary_cache:
                # Reruns may retain instances from before a module reload. Rebuild
                # through JSON data so nested models use the storage schema's types.
                payload = workspace.model_dump(mode="json")
                payload["summaries"][key] = state.research_summary_cache[key].model_dump(mode="json")
                workspace = StoredWorkspace.model_validate(payload)
    record = None
    next_save = next(((record_id, attempt) for record_id, (attempt, status)
                      in state.browser_record_saves.items() if status == "pending"), None)
    if next_save:
        pending = next(session for session in state.session_records if session.get("id") == next_save[0])
        record = StoredSimulation.model_validate(pending).model_dump(mode="json")
    review, review_attempt = _pending_browser_review()
    with container.container():
        browser_workspace(
            bridge_id=state.browser_bridge_id, ready=state.browser_workspace_ready,
            available=state.browser_workspace_available, workspace=workspace.model_dump(mode="json"), record=record,
            record_attempt=next_save[1] if next_save else None,
            review=review, review_attempt=review_attempt,
        )
        bridge = state.get("browser_workspace") or {}
        if state.browser_workspace_ready and (not state.browser_workspace_available or bridge.get("write_error")):
            st.warning(_t("浏览器无法保存资料。刷新前可在记录页下载转写。", "Browser storage is unavailable. Download transcripts from Records before refreshing."))


def _receive_browser_receipt() -> None:
    state = st.session_state
    bridge = state.get("browser_workspace") or {}
    for receipt_name, state_name in (("receipt", "browser_record_saves"), ("review_receipt", "browser_review_saves")):
        receipt = bridge.get(receipt_name)
        if not isinstance(receipt, dict) or not isinstance(receipt.get("id"), str):
            continue
        key = receipt["id"]
        if receipt_name == "review_receipt":
            version = receipt.get("version")
            if not isinstance(version, str):
                continue
            key = (key, version)
        saves = state.get(state_name, {})
        attempt = receipt.get("attempt")
        if type(attempt) is int and saves.get(key) == (attempt, "pending"):
            saves[key] = (attempt, "saved" if receipt.get("saved") is True else "failed")


def _request_browser_save(state_name: str, key: str | tuple[str, str]) -> None:
    saves = st.session_state.setdefault(state_name, {})
    attempt, _ = saves.get(key, (0, "failed"))
    saves[key] = (attempt + 1, "pending")


def _request_record_save(record_id: str) -> None:
    _request_browser_save("browser_record_saves", record_id)


def _request_review_save(key: tuple[str, str]) -> None:
    if _record_save_status(key[0]) == "failed":
        _request_record_save(key[0])
    _request_browser_save("browser_review_saves", key)


def _review_save_status(key: tuple[str, str]) -> str | None:
    return st.session_state.get("browser_review_saves", {}).get(key, (0, None))[1]


def _record_save_status(record_id: str) -> str:
    return st.session_state.get("browser_record_saves", {}).get(record_id, (0, "saved"))[1]


def _visible_voice_ack() -> dict | None:
    state = st.session_state
    ack = state.get("voice_acknowledgement")
    if not ack or ack["status"] != "saved" or state.profile.mode == InterviewMode.TRAINING:
        return ack
    if not state.browser_workspace_ready:
        return None
    status = _record_save_status(state.interview_session_id)
    if status == "pending":
        return None
    if status == "saved":
        return ack
    return {**ack, "status": "memory_saved"}


def _load_secret_defaults() -> None:
    try:
        secrets = st.secrets
        section = secrets.get("mockmate", {})
    except (FileNotFoundError, st.errors.StreamlitSecretNotFoundError):
        return
    if not isinstance(section, Mapping):
        section = {}
    for name, field in SECRET_FIELDS.items():
        nested = section.get(name)
        legacy = secrets.get(name)
        st.session_state[field] = str(nested or "").strip() or str(legacy or "").strip()


def _interview_page() -> None:
    profile: CandidateProfile | None = st.session_state.profile
    room_open = profile is not None and bool(st.session_state.realtime_secret)
    if room_open:
        _voice_panel(profile, st.session_state.research)
        if _language_locked():
            st.session_state.interview_mode_label = MODE_LABELS[profile.mode]
            return
    else:
        heading(
            _t("面试准备", "Prepare for your interview"),
            _t("确认简历和目标岗位，再选择是否参考公开面经。", "Confirm your resume and target role, then decide whether to use public interview references."),
        )
        current = 1 if profile is None else 3 if st.session_state.research or st.session_state.research_skipped else 2
        steps((_t("面试资料", "Your details"), _t("公开面经", "Research"), _t("开始练习", "Practice")), current)
    if profile is None:
        _setup_panel()
        return
    st.html(
        f'<dl class="mm-profile"><div><dt>{_t("目标公司", "Company")}</dt><dd>{_html(profile.company_name)}</dd></div>'
        f'<div><dt>{_t("目标岗位", "Role")}</dt><dd>{_html(profile.role_name)}</dd></div></dl>'
    )
    locked = _language_locked()
    actions = st.container(horizontal=True, wrap=True, gap="small")
    action_width = 224 if st.session_state.ui_language == "zh" else 320
    if actions.button(_t("编辑面试资料", "Edit interview details"), type="primary", width=action_width, disabled=locked):
        state = st.session_state
        state.resume_text = state.resume_draft = profile.resume_text
        state.company_name = profile.company_name
        state.role_name = profile.role_name
        state.job_description = profile.job_description
        state.profile = state.research = None
        state.research_skipped = False
        _reset_voice_attempt("")
        st.rerun()
    if actions.button(_t("重新填写面试资料", "Start new interview"), type="primary", width=action_width, disabled=locked):
        _reset_preparation()
        st.rerun()
    _research_panel(profile)
    if st.session_state.research is not None or st.session_state.research_skipped:
        _practice_mode_panel(profile, locked)
        if not room_open:
            _voice_panel(profile, st.session_state.research)


def _setup_panel() -> None:
    left, right = st.columns([1.08, 1], gap="medium")
    with left, st.container(key="resume_panel", border=True):
        _section_header(_t("简历", "Resume"), _t("上传文件提取文字，也可以直接粘贴。", "Upload a file or paste your resume text directly."))
        state = st.session_state
        upload_key = f"resume_upload_{state.resume_uploader_generation}"
        uploaded = st.file_uploader(
            _t("支持 PDF、Word（.docx）和图片", "PDF, Word (.docx), or image"),
            type=["pdf", "docx", "png", "jpg", "jpeg"],
            max_upload_size=15,
            key=upload_key,
            on_change=_resume_upload_changed,
            args=(upload_key,),
            help=_t("单个文件最大 15MB。PDF 和 Word 在本地提取文字。", "Maximum 15 MB. PDF and Word text is extracted locally."),
        )
        if uploaded is not None:
            _load_resume_upload(uploaded.getvalue(), uploaded.name, uploaded.file_id)

        attachment = state.resume_attachment
        if attachment is not None:
            # On return from another page the uploader is new, but the draft still owns the attachment.
            if uploaded is None:
                st.text(_t("当前附件", "Current attachment") + " · " + attachment.filename)
            result = attachment.result
            if result.error:
                st.error(_resume_message(result.error))
            for warning in result.warnings:
                if warning.startswith("Extracted text can be out of order"):
                    st.info(_resume_message(warning))
                else:
                    st.warning(_resume_message(warning))
            suffix = attachment.filename.rsplit(".", 1)[-1].lower()
            if result.needs_vision and suffix in {"png", "jpg", "jpeg"} and not state.get("resume_text", state.resume_draft).strip():
                st.caption(_t(
                    "图片识别会将当前简历图片发送给 OpenAI。",
                    "Image extraction sends the current resume image to OpenAI.",
                ))
                if st.button(_t("使用 OpenAI 识别图片简历", "Extract resume image using OpenAI"), type="primary"):
                    _vision_extract(attachment)
            if state.get("resume_text", state.resume_draft).strip():
                if st.button(_t("保留为纯文本并移除附件", "Keep as plain text and remove attachment")):
                    _detach_resume(keep_text=True, reset_upload=True)
                    st.rerun()
            if st.button(_t("移除附件", "Remove attachment"), key="profile_remove"):
                _detach_resume(reset_upload=True)
                st.rerun()
        if "resume_text" not in state:
            state.resume_text = state.resume_draft
        state.resume_draft = st.text_area(
            _t("简历文字预览（可编辑）", "Resume text (review and edit)"), key="resume_text", height=270,
        )
    with right, st.container(key="role_panel", border=True):
        _section_header(_t("目标岗位", "Target position"), _t("公司和岗位必填。JD 可帮助面试官聚焦职责。", "Company and role are required. A job description helps focus the interview."))
        st.text_input(_t("公司名称", "Company"), key="company_name", placeholder=_t("例如：腾讯", "e.g. HSBC"))
        st.text_input(_t("准备面试的岗位", "Target role"), key="role_name", placeholder=_t("例如：数据分析师", "e.g. Data analyst"))
        st.text_area(
            _t("岗位 JD（选填）", "Job description (optional)"),
            key="job_description",
            height=174,
            placeholder=_t("粘贴岗位职责和任职要求；留空时将根据岗位名称、简历和公开面经生成问题", "Paste the responsibilities and requirements, or leave blank to use the role and public references."),
        )
        if st.button(_t("确认面试资料", "Confirm interview details"), type="primary", width="stretch"):
            _save_profile()
    st.html(
        f'<p class="mm-privacy">{_t("PDF 和 Word 在本机提取文字。浏览器保留简历文字、岗位资料、面经和模拟记录；可清除此站点数据。", "PDF and Word text is extracted locally. Resume text, role details, references, and simulation records stay in this browser. Clear this site’s data to remove them.")}</p>'
    )


def _resume_message(message: str) -> str:
    zh = {
        "Extracted text can be out of order in multi-column or heavily formatted files. Review and edit it before you start the interview.":
            "简历文字已提取。复杂排版可能影响文字顺序，建议检查下方预览后继续。",
        "Very little of this file looks like ordinary words. Review the extraction carefully.":
            "文件中可识别文字较少，请核对提取结果。",
        "This file could not be read as a PDF. Paste the resume text to continue.": "无法读取 PDF。可直接粘贴简历文字。",
        "The PDF exceeds 15MB. Compress it and try again.": "PDF 超过 15 MB。请压缩后重试。",
        "This PDF is encrypted and could not be opened.": "无法打开加密 PDF。请上传解锁版本或粘贴文字。",
        "The PDF has more than 30 pages. Upload a shorter resume.": "PDF 超过 30 页。请上传较短的简历。",
        "This file could not be read as a PDF. It may be damaged.": "无法读取 PDF，文件可能已损坏。请重新上传或粘贴文字。",
        "This PDF opened, but it has no extractable text. Convert scanned pages to PNG/JPG for OpenAI vision, or paste the resume text.":
            "PDF 可打开，但没有可提取的文字。可将扫描页转成 PNG 或 JPG 后发起识别，也可粘贴文字。",
        "This Word document is empty or unreadable.": "Word 文档为空或无法读取。",
        "The Word document exceeds 15MB. Compress it and try again.": "Word 文档超过 15 MB。请压缩后重试。",
        "The Word document expands beyond safe processing limits.": "Word 文档解压后超过处理限制，请上传精简版。",
        "This Word document could not be read. Upload a valid .docx file.": "无法读取 Word 文档。请上传有效的 DOCX 文件。",
        "No editable text was found in this DOCX. Export it as PDF or upload the resume image directly.": "DOCX 中没有找到可编辑文字。可导出为 PDF 或直接上传图片。",
        "The image is empty or unreadable.": "图片为空或无法读取。",
        "The image exceeds 15MB. Compress it and try again.": "图片超过 15 MB。请压缩后重试。",
        "This image could not be read. Upload another PNG or JPG file, or paste the resume text.": "暂时无法读取这张图片。请重新上传 PNG 或 JPG 图片，或直接粘贴简历文字。",
        "The image format does not match a supported PNG or JPG file. Export it as PNG or JPG and try again.": "图片实际格式不受支持。请将图片导出为 PNG 或 JPG 后重新上传。",
        "The image resolution is too large. Resize it and try again.": "图片分辨率过大。请缩小图片尺寸后重新上传。",
        "Unsupported resume format. Upload PDF, DOCX, PNG, JPG, or JPEG.": "简历格式不受支持。请上传 PDF、DOCX、PNG、JPG 或 JPEG。",
    }
    en = {
        "Extracted text can be out of order in multi-column or heavily formatted files. Review and edit it before you start the interview.":
            "Resume text extracted. Complex layouts may affect the reading order. Review the preview below before continuing.",
        "This Word document is empty or unreadable.":
            "We could not read this Word document. Upload another DOCX file or paste your resume text.",
    }
    zh["This Word document is empty or unreadable."] = "暂时无法读取这份 Word 文档。请重新上传 DOCX 文件，或直接粘贴简历文字。"
    return _t(zh.get(message, message), en.get(message, message))


def _resume_upload_changed(upload_key: str) -> None:
    state = st.session_state
    if (
        upload_key == f"resume_upload_{state.resume_uploader_generation}"
        and state.resume_attachment is not None
        and state.get(upload_key) is None
    ):
        # A fresh widget also lets the browser choose the exact same file again.
        _detach_resume(reset_upload=True)


def _detach_resume(*, keep_text: bool = False, reset_upload: bool = False) -> None:
    state = st.session_state
    text = state.get("resume_text", state.resume_draft) if keep_text else ""
    state.resume_attachment = None
    state.resume_draft = state.resume_text = text
    if reset_upload:
        state.resume_uploader_generation += 1


def _load_resume_upload(data: bytes, filename: str, upload_id: str) -> None:
    state = st.session_state
    signature = hashlib.sha256(filename.encode("utf-8") + b"\0" + data).hexdigest()
    current = state.resume_attachment
    if current is not None and current.upload_id == upload_id and current.signature == signature:
        return
    result = parse_resume_upload(data, filename)
    state.resume_attachment = ResumeAttachment(upload_id, signature, filename, data, result)
    state.resume_draft = state.resume_text = result.text


def _vision_extract(attachment: ResumeAttachment) -> None:
    state = st.session_state
    draft_before = state.get("resume_text", state.resume_draft)
    try:
        with st.spinner(_t("正在识别图片简历…", "Extracting resume text…")):
            text = parse_resume_image(_settings(), data=attachment.data, filename=attachment.filename)
    except Exception as exc:
        if state.resume_attachment is attachment:
            st.error(_provider_error(exc, "图片识别失败。", "Could not extract the resume image."))
        return
    if state.resume_attachment is not attachment or state.get("resume_text", state.resume_draft) != draft_before:
        return
    state.resume_draft = state.resume_text = text
    st.success(_t("识别完成，请检查并修正文字。", "Extraction complete. Please review and edit the text."))


def _candidate_profile() -> CandidateProfile:
    state = st.session_state
    attachment = state.resume_attachment
    return CandidateProfile(
        resume_text=state.resume_draft,
        resume_filename=attachment.filename if attachment else "",
        company_name=state.company_name,
        role_name=state.role_name,
        job_description=state.job_description,
        mode=InterviewMode.SIMULATION,
        language=state.ui_language,
    )


def _save_profile() -> None:
    try:
        profile = _candidate_profile()
    except ValidationError as exc:
        for message in _profile_validation_messages(exc):
            st.error(message)
        return
    except Exception as exc:
        logger.error("Profile validation failed (%s)", type(exc).__name__)
        st.error(_t("暂时无法确认面试资料。请重试，你填写的内容仍在当前页面。",
                    "We could not confirm your interview details. Try again; your entries are still on this page."))
        return
    try:
        st.session_state.interview_mode_label = MODE_LABELS[profile.mode]
        st.session_state.profile = profile
        st.session_state.research = None
        st.session_state.research_last_failure = None
        st.session_state.research_skipped = False
        _reset_voice_attempt(uuid.uuid4().hex)
        st.rerun()
    except Exception as exc:
        logger.error("Saving interview profile failed (%s)", type(exc).__name__)
        st.error(_t("暂时无法保存面试资料。请重试，你填写的内容仍在当前页面。",
                    "We could not save your interview details. Try again; your entries are still on this page."))


def _profile_validation_messages(exc: ValidationError) -> list[str]:
    """Translate validation metadata without exposing input values or internals."""
    labels = {
        "resume_text": _t("简历文字", "Resume text"),
        "company_name": _t("公司名称", "Company name"),
        "role_name": _t("准备面试的岗位", "Target role"),
        "job_description": _t("岗位 JD", "Job description"),
    }
    messages = []
    for error in exc.errors(include_input=False, include_url=False):
        field = error["loc"][0] if error["loc"] else ""
        kind = error["type"]
        if kind == "string_too_long" and field in labels:
            limit = error.get("ctx", {}).get("max_length", "")
            message = _t(f"{labels[field]}内容过长，请精简至 {limit} 个字符以内后继续。",
                         f"{labels[field]} is too long. Shorten it to {limit} characters or fewer to continue.")
        elif kind in {"string_too_short", "missing"} and field == "resume_text":
            if not st.session_state.get("resume_draft", "").strip():
                message = _t("请先上传简历或粘贴简历文字，再确认面试资料。",
                             "Upload your resume or paste its text before confirming your interview details.")
            else:
                limit = error.get("ctx", {}).get("min_length", 80)
                message = _t(f"简历内容较少，请补充教育、实习或项目经历，至少填写 {limit} 个字符后继续。",
                             f"Your resume needs more detail. Add education, work or project experience (at least {limit} characters) to continue.")
        elif kind in {"string_too_short", "missing"} and field == "company_name":
            message = _t("请填写目标公司名称。", "Enter the name of your target company.")
        elif kind in {"string_too_short", "missing"} and field == "role_name":
            message = _t("请填写准备面试的岗位，例如：数据分析师。", "Enter your target role, for example: Data analyst.")
        else:
            message = _t("面试资料尚未填写完整，请检查简历、公司名称和岗位后继续。",
                         "Check your resume, company and target role before continuing.")
        if message not in messages:
            messages.append(message)
    logger.info("Profile needs correction: %s", [(e["loc"], e["type"]) for e in exc.errors(include_input=False, include_url=False)])
    return messages


def _get_discovery(key: tuple[int, str]) -> FirecrawlDiscovery | None:
    state = st.session_state
    cached = state.research_discovery_cache.get(key)
    if cached:
        discovery, expires = cached
        if expires is None or time.monotonic() < expires:
            return discovery
        del state.research_discovery_cache[key]
    failure = state.research_last_failure
    return failure[1] if failure and failure[0] == key else None


def _search_for_profile(profile: CandidateProfile, key: tuple[int, str], *, refresh: bool = False) -> None:
    state = st.session_state
    inflight = state.research_inflight
    cache = state.research_discovery_cache
    token = object()
    if inflight.setdefault("search", token) is not token:
        st.info(_t("已有搜索正在进行。", "A search is already in progress."))
        return
    try:
        cached = _get_discovery(key)
        if not refresh and cached is not None and (cached.sources or cached.status == "empty"):
            st.rerun()
        if state.firecrawl_search_runs >= MAX_RESEARCH_SEARCHES:
            st.error(_t("当前会话已达到搜索上限。你可以跳过面经继续面试。", "This session has reached its search limit. You can skip research and continue."))
            return
        try:
            api_key = _firecrawl_api_key()
        except ValueError as exc:
            st.error(_t("面经搜索暂未启用。你可以选择“跳过面经”继续，或联系部署者完成服务配置。",
                        "Interview research is not enabled. Choose Skip research to continue, or ask the app administrator to finish setup."))
            return
        with st.spinner(_t("正在搜索公开面经…", "Searching public interview references…")):
            state.firecrawl_search_runs += 1
            try:
                discovery = search_public_interview_experience(
                    api_key=api_key, company=profile.company_name, role=profile.role_name,
                )
            except RuntimeError:
                st.error(_t("面经搜索失败。可重试或跳过面经。", "Interview research failed. Retry or skip research."))
                return
            if discovery.sources or discovery.status == "empty":
                expires = time.monotonic() + EMPTY_DISCOVERY_TTL if discovery.status == "empty" else None
                cache[key] = (discovery, expires)
            state.firecrawl_credits_used += discovery.credits_used
            if state.profile is profile and not state.research_skipped:
                state.research_last_failure = None if discovery.sources or discovery.status == "empty" else (key, discovery)
                st.rerun()
    finally:
        inflight.pop("search", None)


def _summary_cache_key(profile: CandidateProfile, sources: list[ResearchSource], model: str) -> str:
    content = [
        RESEARCH_SUMMARY_PROMPT_VERSION, model, profile.company_name, profile.role_name,
        profile.job_description, profile.language, [source.model_dump(mode="json") for source in sources],
    ]
    return hashlib.sha256(json.dumps(content, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def _research_panel(profile: CandidateProfile) -> None:
    state = st.session_state
    st.divider()
    _section_header(_t("公开面经", "Public interview references"), _t("查看公开资料，或直接按简历和岗位练习。", "Review public sources or practice using only your resume and role."))
    if state.research_skipped:
        st.info(_t("本次使用简历和岗位资料练习。", "This interview uses your resume and role details."))
        if not state.realtime_secret and st.button(_t("返回面经准备", "Return to interview research"), icon=":material/arrow_back:"):
            state.research_skipped = False
            st.rerun()
        return
    if not state.realtime_secret and st.button(_t("跳过面经", "Skip interview research")):
        state.research = None
        state.research_skipped = True
        st.rerun()

    key = discovery_cache_key(profile.company_name, profile.role_name)
    discovery = _get_discovery(key)
    if discovery is not None:
        if discovery.status == "failed":
            st.error(_t("全部站点搜索失败。可重试或跳过面经。", "Search failed on all sites. Retry or skip research."))
        elif discovery.status == "partial":
            sites = ", ".join(discovery.failed_domains)
            st.warning(_t(
                f"部分站点搜索失败（{sites}）。" + ("可整理已找到的公开资料。" if discovery.sources else "其余站点未找到可用结果。"),
                f"Search failed on some sites ({sites}). " + ("You can summarize the available sources." if discovery.sources else "No usable results were found on the other sites."),
            ))
        elif discovery.status == "empty":
            st.info(_t("所有站点搜索完成，未找到可用公开面经。可跳过面经开始练习。", "All sites were searched. No usable public interview references were found. You can skip research."))
        else:
            st.success(_t(f"找到 {len(discovery.sources)} 条公开来源。", f"Found {len(discovery.sources)} public sources."))
        if not state.realtime_secret and (discovery.sources or discovery.status == "empty"):
            last_failure = state.research_last_failure
            if last_failure and last_failure[0] == key:
                st.warning(_t("重新搜索失败，仍可使用上一次的搜索结果。", "The new search failed. Previous results are still available."))
            desktop_store = desktop_services.current()
            if desktop_store is None or desktop_store.status("firecrawl") == "configured":
                st.caption(_t("Firecrawl 接收公司和岗位作为查询。", "Firecrawl receives the company and role as the search query."))
                if st.button(_t("刷新搜索结果", "Refresh search results")):
                    _search_for_profile(profile, key, refresh=True)
    # Freeze the selected brief once voice has been initialized. Until then,
    # only a cache hit for the current sources, profile and model is usable.
    brief: ResearchBrief | None = state.research if state.realtime_secret else None
    if not state.realtime_secret:
        state.research = None
    if brief is None and (discovery is None or not discovery.sources):
        if discovery is None or discovery.status in {"failed", "partial"}:
            desktop_store = desktop_services.current()
            if desktop_store is not None and desktop_store.status("firecrawl") != "configured":
                st.info(_t("配置 Firecrawl Key 后可搜索公开面经，也可直接跳过。", "Add a Firecrawl key to search public references, or skip research."))
                st.button(_t("去设置 Firecrawl", "Configure Firecrawl"), on_click=_open_service_settings)
                return
            st.caption(_t("Firecrawl 接收公司和岗位作为查询。", "Firecrawl receives the company and role as the search query."))
            label = _t("搜索公开面经", "Search public interview references") if discovery is None else _t("重新搜索公开面经", "Retry public interview search")
            if st.button(label, type="primary"):
                _search_for_profile(profile, key)
        return
    if brief is None and discovery is not None:
        summary_key = _summary_cache_key(profile, discovery.sources, _text_model())
        cache = state.research_summary_cache
        brief = cache.get(summary_key)
        if brief is None:
            _research_sources(discovery.sources)
            st.caption(_t(
                "OpenAI 接收公司、岗位、岗位 JD 和公开搜索结果，用于整理面经。",
                "OpenAI receives the company, role, job description, and public search results to organize the references.",
            ))
            if st.button(_t("整理面经摘要", "Summarize interview references"), type="primary"):
                inflight = state.research_inflight
                action = ("summary", summary_key)
                token = object()
                if inflight.setdefault(action, token) is not token:
                    st.info(_t("此摘要正在整理。", "This summary is already in progress."))
                    return
                try:
                    with st.spinner(_t("正在整理面经摘要…", "Summarizing interview references…")):
                        brief = research_interview_experience(
                            _settings(), company=profile.company_name, role=profile.role_name,
                            job_description=profile.job_description, discovered_sources=discovery.sources,
                            language=profile.language,
                        )
                        cache[summary_key] = brief
                    if state.profile is profile and not state.research_skipped:
                        st.rerun()
                except Exception as exc:
                    st.error(_provider_error(exc,
                        "摘要整理失败。可重试整理，已有搜索结果会保留。",
                        "The summary failed. Retry summarizing to reuse the existing search results.",
                    ))
                finally:
                    inflight.pop(action, None)
            return
        state.research = brief
    st.html(f'<div class="mm-callout">{_html(brief.summary)}</div>')
    a, b, c = st.columns(3)
    _bullet_box(a, _t("可能考察主题", "Likely topics"), brief.likely_topics)
    _bullet_box(b, _t("经验帖提及的流程", "Reported process"), brief.reported_process)
    _bullet_box(c, _t("准备建议", "Preparation tips"), brief.preparation_tips)
    if brief.reference_questions:
        with st.expander(f"{_t('面经参考问题', 'Reference questions')} ({len(brief.reference_questions)})"):
            for index, question in enumerate(brief.reference_questions[:8], start=1):
                st.html(f"<p><b>{index}.</b> {_html(question)}</p>")
            st.caption(_t("AI 面试官会优先参考这些主题，并结合你的简历与 JD 调整措辞和难度。", "The interviewer uses these topics alongside your resume and job description."))
    _research_sources(brief.sources)
    st.caption(brief.caveat)


def _practice_mode_panel(profile: CandidateProfile, locked: bool) -> None:
    state = st.session_state
    mode_labels = {"模拟模式": _t("模拟模式", "Simulation"), "训练模式": _t("训练模式", "Training")}
    if "interview_mode_label" not in state:
        state.interview_mode_label = MODE_LABELS[profile.mode]
    _section_header(_t("选择练习方式", "Choose a practice mode"))
    with st.container(key="practice_options"):
        st.radio(
            _t("练习方式", "Practice mode"), list(mode_labels), key="interview_mode_label",
            horizontal=True, format_func=mode_labels.__getitem__, disabled=locked, on_change=_practice_mode_changed,
        )
    if profile.mode == InterviewMode.SIMULATION:
        if not locked and not state.realtime_secret:
            if "simulation_minutes_widget" not in state:
                state.simulation_minutes_widget = state.simulation_minutes
            minutes_suffix = _t("分钟", "min")
            st.radio(
                _t("模拟面试目标时长", "Simulation target duration"), SIMULATION_DURATIONS,
                key="simulation_minutes_widget", horizontal=True,
                format_func=lambda minutes: f"{minutes} {minutes_suffix}",
                on_change=_set_simulation_minutes,
            )
        st.caption(_t(
            "目标时长包含你的反问时间。告别和转写完成后会自动保存；也可主动结束。复盘在记录页手动生成。",
            "The target includes time for your questions. The transcript saves after closing, or you can end early. Generate a review from Records.",
        ))
    else:
        st.caption(_t("回答后显示文字建议。语音播放面试对话。训练结束后不会生成正式记录。", "Coaching appears as text after each answer. Interview dialogue plays aloud. Training does not create a saved record."))
        st.caption(_t("文字建议使用本轮问题和回答转写，由同一 OpenAI 实时连接生成。", "Written coaching sends the current question and answer transcript over the same OpenAI Realtime connection."))


def _set_simulation_minutes() -> None:
    st.session_state.simulation_minutes = st.session_state.simulation_minutes_widget


def _practice_mode_changed() -> None:
    state = st.session_state
    profile = state.profile
    if profile is None or _language_locked():
        return
    mode = InterviewMode.TRAINING if state.interview_mode_label == MODE_LABELS[InterviewMode.TRAINING] else InterviewMode.SIMULATION
    if profile.mode != mode:
        state.profile = profile.model_copy(update={"mode": mode, "language": state.ui_language})
        _reset_voice_attempt(uuid.uuid4().hex)


def _research_sources(sources: list[ResearchSource]) -> None:
    if sources:
        with st.expander(f"{_t('参考来源', 'Sources')} ({len(sources)})"):
            for source in sources:
                st.link_button(source.title, str(source.url), help=source.domain)


def _bullet_box(column, title: str, items: list[str]) -> None:
    with column:
        st.markdown(f"**{title}**")
        if not items:
            st.caption(_t("暂无可靠信息", "No reliable information available"))
        for item in items[:8]:
            st.html(f"<p>• {_html(item)}</p>")


def _voice_data_notice(research: ResearchBrief | None) -> None:
    if research is None:
        st.caption(_t(
            "初始化会将已确认的简历文字、公司、岗位和岗位 JD 发送给 OpenAI，并应用所选语言及练习设置。开始面试后才发送麦克风音频。",
            "Initialization sends the confirmed resume text, company, role, and job description to OpenAI, with the selected language and interview settings. Microphone audio is sent after you start the interview.",
        ))
    else:
        st.caption(_t(
            "初始化会将已确认的简历文字、公司、岗位、岗位 JD 和面经摘要发送给 OpenAI，并应用所选语言及练习设置。开始面试后才发送麦克风音频。",
            "Initialization sends the confirmed resume text, company, role, job description, and research summary to OpenAI, with the selected language and interview settings. Microphone audio is sent after you start the interview.",
        ))


def _issue_voice_credential(profile: CandidateProfile, research: ResearchBrief | None) -> None:
    state = st.session_state
    inflight = state.voice_issue_inflight
    token = object()
    if inflight.setdefault("credential", token) is not token:
        return
    try:
        interview_id = state.interview_session_id
        attempt_id = state.voice_attempt_id
        ack = state.voice_acknowledgement
        target = None
        if profile.mode == InterviewMode.SIMULATION:
            target = state.locked_simulation_minutes or state.simulation_minutes
        instructions = build_realtime_instructions(profile, research, target_minutes=target)
        session_settings = _settings()
        voice = session_settings.voice or state.interview_voice or random.choice(RANDOM_INTERVIEW_VOICES)
        if voice not in REALTIME_VOICE_PRESETS:
            st.error(_t("当前语音设置暂不可用。请联系部署者选择受支持的音色后重试。",
                        "The selected voice is unavailable. Ask the app administrator to select a supported voice, then retry."))
            return
        session_settings = session_settings.model_copy(update={"voice": voice})
        progress = _t("正在换发语音凭据…", "Renewing the voice credential…") if state.realtime_secret else _t("正在准备语音面试…", "Preparing the voice interview…")
        with st.spinner(progress):
            credential = create_realtime_credential(
                session_settings, instructions=instructions,
                push_to_talk=state.voice_input_mode == "手动完成回答", language=profile.language,
            )
        if (
            state.profile is not profile
            or (state.interview_session_id, state.voice_attempt_id) != (interview_id, attempt_id)
            or state.voice_acknowledgement != ack
        ):
            return
        state.interview_voice = session_settings.voice
        state.realtime_secret = credential.value
        state.realtime_model_for_secret = credential.model
        state.realtime_secret_expires_at = credential.expires_at
        state.locked_simulation_minutes = target
        state.voice_attempt_id = uuid.uuid4().hex
        state.voice_acknowledgement = None
        st.rerun()
    except Exception as exc:
        st.error(_provider_error(
            exc, "无法签发语音凭据。请检查 OpenAI 配置后重试。",
            "Could not issue a voice credential. Check the OpenAI configuration and retry.",
        ))
    finally:
        inflight.pop("credential", None)


def _voice_connection_failure(interview_id: str, attempt_id: str) -> str | None:
    component = st.session_state.get(f"realtime_interview_{interview_id}", {}) or {}
    failure = component.get("connection_failure")
    if (
        isinstance(failure, dict)
        and failure.get("interview_id") == interview_id
        and failure.get("attempt_id") == attempt_id
        and failure.get("reason") in ("expired", "handshake", "quota", "rate_limit", "access", "service")
    ):
        return failure["reason"]
    return None


def _voice_failure_message(failure: str) -> str:
    messages = {
        "expired": _t("语音访问凭据已失效，请重新连接；若仍失败，请联系部署者检查密钥。", "The voice credential is no longer valid. Reconnect; if this persists, ask the app administrator to check the key."),
        "quota": _t("AI 服务额度不足，请检查 API 账号余额后再试。换发凭据无法解决额度问题。", "The AI service has insufficient quota. Check the API account balance before retrying; renewing credentials will not fix this."),
        "rate_limit": _t("当前语音请求较多，请稍后重试。", "Too many voice requests right now. Please try again shortly."),
        "access": _t("当前账号无法使用这项语音服务，请联系部署者检查服务权限。", "This account cannot access the voice service. Ask the app administrator to check access."),
        "service": _t("语音服务暂时不可用，请稍后重试。", "The voice service is temporarily unavailable. Please try again shortly."),
        "handshake": _t("暂时无法连接语音服务。请检查网络后重试，也可尝试使用 Chrome。", "We could not connect to the voice service. Check your network and retry, or try Chrome."),
    }
    return messages.get(failure, messages["handshake"])


def _voice_panel(profile: CandidateProfile, research: ResearchBrief | None) -> None:
    state = st.session_state
    answer_labels = {"自动语音": _t("自动语音", "Automatic"), "手动完成回答": _t("手动完成回答", "Finish answer manually")}
    if not state.realtime_secret:
        st.divider()
        _section_header(_t("实时语音面试", "Live voice interview"), _t("自我介绍 → 简历深挖 → 行为问题 → 专业问题 → 候选人提问与结束", "Introduction → Resume → Behavioral → Technical → Your questions"))
        with st.container(key="answer_options"):
            st.radio(
                _t("回答方式", "Answer mode"), list(answer_labels), format_func=answer_labels.__getitem__,
                key="voice_input_mode", horizontal=True,
                help=_t("手动方式在面试官说完后自动聆听。说完后点击「完成当前回答」。", "Manual mode starts listening after the interviewer speaks. Select Finish current answer when ready."),
            )
        _voice_data_notice(research)
        if st.button(_t("初始化安全语音连接", "Initialize secure voice connection"), type="primary"):
            _issue_voice_credential(profile, research)
        return
    # Keep the chosen widget value across runs where the preparation controls are hidden.
    state.voice_input_mode = state.voice_input_mode
    practice_label = _t("训练模式", "Training") if profile.mode == InterviewMode.TRAINING else _t("模拟模式", "Simulation")
    company = _html(profile.company_name)
    role = _html(profile.role_name)
    mode = _html(f"{practice_label} / {answer_labels[state.voice_input_mode]}")
    title = f"{role}面试" if profile.language == "zh" else f"{role} interview"
    st.markdown(
        f'<header class="interview-room-heading"><p>{company}</p><h1>{title}</h1><span>{mode}</span></header>',
        unsafe_allow_html=True,
    )
    session_id = st.session_state.interview_session_id or uuid.uuid4().hex
    st.session_state.interview_session_id = session_id
    if not st.session_state.voice_attempt_id:
        st.session_state.voice_attempt_id = uuid.uuid4().hex
    ack = _visible_voice_ack()
    attempt_id = st.session_state.voice_attempt_id
    failure = _voice_connection_failure(session_id, attempt_id)
    if failure:
        st.warning(_voice_failure_message(failure))
        if not ack:
            _voice_data_notice(research)
            label = _t("问题解决后重新连接", "Reconnect after resolving the issue") if failure in {"quota", "access"} else _t("重新连接语音服务", "Reconnect to voice service")
            if st.button(label, type="primary"):
                _issue_voice_credential(profile, research)
    saved_record = next((record for record in st.session_state.session_records if record.get("id") == session_id), {})
    result = (state.get(f"realtime_interview_{session_id}") or {}).get("result") or {}
    realtime_voice_component(
        client_secret=st.session_state.realtime_secret,
        model=st.session_state.realtime_model_for_secret,
        interview_id=session_id,
        attempt_id=attempt_id,
        expires_at=st.session_state.realtime_secret_expires_at,
        connection_failure=failure,
        acknowledgement=ack,
        language=profile.language,
        push_to_talk=st.session_state.voice_input_mode == "手动完成回答",
        training=profile.mode == InterviewMode.TRAINING,
        target_minutes=state.locked_simulation_minutes,
        initial_turns=st.session_state.training_turns if profile.mode == InterviewMode.TRAINING else saved_record.get("turns", []),
        end_reason=saved_record.get("end_reason", "") or (result.get("reason", "") if result.get("attempt_id") == attempt_id else ""),
        key=f"realtime_interview_{session_id}",
    )
    if ack and ack.get("status") in ("saved", "memory_saved", "completed", "cancelled"):
        if saved_record:
            if ack["status"] == "saved":
                st.caption(_t("已保存到此浏览器", "Saved to this browser"))
            elif ack["status"] == "memory_saved":
                _record_save_retry(saved_record, location="room")
            st.button(_t("查看记录", "View records"), key="room_open_records", on_click=_open_records_page)
        if st.button(_t("使用相同资料再面试", "Interview again with the same details"), type="primary", width=224 if st.session_state.ui_language == "zh" else 320):
            _reset_voice_attempt(uuid.uuid4().hex)
            st.rerun()
    else:
        if saved_record and _record_save_status(session_id) == "pending":
            _record_save_retry(saved_record, location="room")
        st.caption(_t("面试中请保持此页打开。音频不保存在本机。", "Keep this page open during the interview. Audio is not stored on this device."))


def _open_records_page() -> None:
    _close_report()
    st.session_state.page = "记录"


def _receive_voice_result() -> None:
    """Accept the terminal component value before rendering either page."""
    state = st.session_state
    if not state.profile or not state.interview_session_id or not state.voice_attempt_id:
        return
    component = state.get(f"realtime_interview_{state.interview_session_id}", {}) or {}
    result = component.get("result")
    if result:
        _sync_component_record(state.profile, result)


def _sync_component_record(profile: CandidateProfile, result: dict) -> None:
    state = st.session_state
    session_id = state.interview_session_id
    attempt_id = state.voice_attempt_id
    if not isinstance(result, dict) or not attempt_id or (
        result.get("interview_id"), result.get("attempt_id"), result.get("snapshot_id")
    ) != (session_id, attempt_id, attempt_id):
        return
    turns = result.get("turns")
    training = profile.mode == InterviewMode.TRAINING
    speakers = ("candidate", "interviewer", "feedback") if training else ("candidate", "interviewer")
    if not isinstance(turns, list) or any(
        not isinstance(turn, dict)
        or turn.get("speaker") not in speakers
        or not isinstance(turn.get("text"), str)
        or (not training and turn.get("phase") not in (None, "interview", "candidate_questions", "closing"))
        for turn in turns
    ):
        return
    snapshot = {key: result.get(key) for key in ("turns", "incomplete", "ended_at", "reason")}
    timing = {}
    if not training and state.get("locked_simulation_minutes") in SIMULATION_DURATIONS:
        timing["target_minutes"] = state.locked_simulation_minutes
        seconds = result.get("duration_seconds")
        if type(seconds) is int and seconds >= 0:
            timing["duration_seconds"] = seconds
        snapshot.update(timing)
    fingerprint = hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()
    records = state.session_records
    existing = next((record for record in records if record.get("id") == session_id), None)
    previous_ack = state.get("voice_acknowledgement") or {}
    if existing is None and previous_ack.get("snapshot_id") == attempt_id and previous_ack.get("status") == "cancelled":
        return
    if existing is None and not turns and snapshot["reason"] == "cancelled":
        state.voice_acknowledgement = {"snapshot_id": attempt_id, "status": "cancelled"}
        return
    if training:
        if previous_ack.get("snapshot_id") != attempt_id:
            state.training_turns = [dict(turn) for turn in turns]
            state.voice_acknowledgement = {"snapshot_id": attempt_id, "status": "completed"}
        return
    if existing is None:
        records.append({
            "id": session_id,
            "company": profile.company_name,
            "role": profile.role_name,
            "mode": profile.mode.value,
            "language": profile.language,
            "job_description": profile.job_description,
            "turns": [dict(turn) for turn in turns],
            "incomplete": bool(snapshot["incomplete"]),
            "ended_at": str(snapshot["ended_at"] or ""),
            "end_reason": str(snapshot["reason"] or "ended"),
            "snapshot_fingerprint": fingerprint,
            **timing,
        })
        _request_record_save(session_id)
    state.voice_acknowledgement = {
        "snapshot_id": attempt_id,
        "status": "saved" if existing is None or existing.get("snapshot_fingerprint") == fingerprint else "conflict",
    }


def _close_report() -> None:
    st.session_state.pop("review_view_key", None)


def _record_identity(record: dict, position: int) -> tuple[str, str]:
    return record.get("id") or f"legacy-position-{position}", review_fingerprint(record)


def _bound_review(record: dict, key: tuple[str, str]):
    reviews = st.session_state.interview_reviews
    review = reviews.get(key)
    if review is None and not any(turn.get("phase") for turn in record.get("turns", [])):
        legacy = reviews.get((key[0], legacy_review_fingerprint(record)))
        if legacy is not None and legacy.coverage is None:
            return legacy
    return review


def _duration_note(record: dict, *, language: str | None = None) -> str:
    parts = []
    english = (language or st.session_state.ui_language) == "en"
    if (target := record.get("target_minutes")) is not None:
        parts.append(f"Target {target} min" if english else f"目标 {target} 分钟")
    if (duration := record.get("duration_seconds")) is not None:
        minutes, seconds = divmod(duration, 60)
        parts.append(f"Actual {minutes}:{seconds:02}" if english else f"实际 {minutes}:{seconds:02}")
    return " · ".join(parts)


def _record_save_retry(record: dict, *, location: str) -> None:
    st.button(_t("重试保存到此浏览器", "Retry saving to this browser"),
              key=f"retry-record-save-{location}-{record['id']}", on_click=_request_record_save, args=(record["id"],))


def _transcript_text(record: dict) -> str:
    english = record.get("language") == "en"
    speakers = {
        "candidate": "Candidate" if english else "你",
        "interviewer": "AI Interviewer" if english else "AI 面试官",
        "feedback": "Written coaching" if english else "文字改进建议",
    }
    rows = []
    for turn in record.get("turns", []):
        label = speakers.get(turn.get("speaker"), "Transcript" if english else "转写")
        if turn.get("final") is False:
            label += " (partial transcript)" if english else "（转写未完成）"
        stamp = format_time(turn.get("timestamp"))
        if stamp:
            label += f" [{stamp} UTC+08:00]"
        rows.append(f"{label}: {turn.get('text', '')}")
    transcript = "\n\n".join(rows)
    metadata = _duration_note(record, language=record.get("language", "zh"))
    if record.get("incomplete"):
        warning = "Partial transcript" if record.get("language") == "en" else "部分转写"
        metadata = " · ".join(part for part in (metadata, warning) if part)
    if metadata:
        transcript = f"{metadata}\n\n{transcript}"
    return transcript


def _download_transcript(record: dict, record_id: str) -> None:
    st.download_button(_t("下载文字记录（TXT）", "Download transcript (TXT)"), _transcript_text(record), file_name="interview-transcript.txt",
                       mime="text/plain; charset=utf-8", key=f"download-{record_id}")


def _report_page(record: dict, key: tuple[str, str], review) -> None:
    st.button(_t("返回面试记录", "Back to records"), key="back_to_records", on_click=_close_report)
    heading(_t("AI 复盘报告", "AI interview report"), f"{record['role']} / {record['company']}")
    record_language = record.get("language", "zh")
    st.caption(_t("报告语言", "Report language") + (" · English" if record_language == "en" else " · 中文"))
    status = _review_save_status(key)
    if status == "saved":
        st.caption(_t("复盘已保存到此浏览器", "Review saved to this browser"))
    elif status == "pending":
        st.caption(_t("正在保存复盘…", "Saving review…"))
    elif status == "failed":
        st.warning(_t("复盘暂存在当前会话。可重试保存或下载报告。", "The review is available in this session. Retry saving or download it."))
        st.button(_t("重试保存复盘", "Retry saving review"), key=f"retry-review-{key[0]}",
                  on_click=_request_review_save, args=(key,))
    turns = record.get("turns", [])
    complete_turns, _, total = prepare_transcript(turns)
    originals = {turn["id"]: turn["text"] for turn in complete_turns if turn["speaker"] == "candidate"}
    if review.coverage is None:
        total = len(originals)
    markdown = export_review_markdown(review, originals, total, record["role"], language=record_language)
    duration = _duration_note(record, language=record_language)
    if duration:
        st.caption(_duration_note(record))
        markdown += f"\n\n{duration}\n"
    if record.get("incomplete"):
        st.warning(_t("本场转写不完整，报告仅依据已收到的完整发言。", "The transcript is incomplete. The report uses available completed turns."))
        markdown += "\n" + ("The transcript is incomplete. The report uses available completed turns.\n" if record_language == "en" else "本场转写不完整，报告仅依据已收到的完整发言。\n")
    with st.container(horizontal=True, gap="small"):
        st.download_button(
            _t("下载评分复盘（TXT）", "Download feedback (TXT)"), markdown,
            file_name="interview-review.txt", mime="text/plain; charset=utf-8", key=f"review-download-{key[0]}", type="primary",
        )
        _download_transcript(record, key[0])
    show_report(review, turns, total, _t, english=st.session_state.ui_language == "en",
                transcript_complete=not record.get("incomplete"))
    with st.expander(_t("查看评分标准", "Scoring rubric")):
        st.write(RUBRIC_EN if st.session_state.ui_language == "en" else RUBRIC)
        st.caption(_t("评分依据文字转写，不能评价语速、声音或口音；转写可能存在错误。", "Scores are based on transcripts, not speech delivery; transcription may contain errors."))


def _records_page() -> None:
    state = st.session_state
    records = state.session_records
    active = state.get("review_view_key")
    if active is not None:
        for position, record in enumerate(records):
            key = _record_identity(record, position)
            if key[0] != active[0]:
                continue
            review = _bound_review(record, key)
            if review is not None and (key == active or (
                review.coverage is None and active == (key[0], legacy_review_fingerprint(record))
            )):
                state.review_view_key = key
                _report_page(record, key, review)
                return
        st.warning(_t("当前记录的转写版本已变更。请从记录中生成该版本的复盘。", "The transcript version has changed. Generate feedback for the current version from Records."))
        _close_report()
    heading(
        _t("面试记录", "Interview records"),
        _t("回看模拟面试的文字记录，或选择一场生成复盘。", "Read a simulation transcript or choose an interview to generate a review."),
    )
    if not records:
        with st.container(border=True):
            _section_header(_t("还没有模拟面试记录", "No simulation records yet"))
            st.write(_t("完成一场模拟面试后，转写将出现在这里。", "Your transcript will appear here after you finish a simulation."))
            st.button(_t("去准备面试", "Prepare an interview"), on_click=_open_interview_page, type="primary")
        return
    count = len(records)
    order = _t("1 场模拟面试。", "1 simulation.") if count == 1 else _t(f"{count} 场模拟面试，最近一场排在最前。", f"{count} simulations, most recent first.")
    _section_header(_t("历史记录", "Interview history"), order)
    for position in reversed(range(len(records))):
        record = records[position]
        key = _record_identity(record, position)
        review = _bound_review(record, key)
        # Streamlit uses Markdown for expander labels, so escape its inline formatting delimiters.
        stamp = format_time(record.get("ended_at"), date=True)
        title = f"{record['company']} / {record['role']}" + (f" · {stamp}" if stamp else "")
        title = re.sub(r"([\\`*_\[\]<>])", r"\\\1", title)
        with st.expander(title, expanded=position == len(records) - 1):
            _session_record(record, key, review)


def _session_record(record: dict, key: tuple[str, str], review) -> None:
    turns = record.get("turns", [])
    incomplete = record.get("incomplete")
    saved = _record_save_status(key[0])
    status = _t("部分转写", "Partial transcript") if incomplete else {
        "saved": _t("转写已保存", "Transcript saved"),
        "pending": _t("正在保存转写", "Saving transcript"),
        "failed": _t("转写仅保存在当前会话", "Transcript kept for this session only"),
    }[saved]
    review_status = _t("复盘已生成", "Report available") if review else _t("尚未生成复盘", "No report yet")
    record_language = "English" if record.get("language") == "en" else "中文"
    complete = "partial" if incomplete or saved != "saved" else "complete"
    st.html(
        f'<div class="mm-session"><span class="mm-status {complete}">{status}</span>'
        f'<span class="mm-status">{review_status}</span><span>{record_language}</span></div>'
    )
    if incomplete:
        st.warning(_t("本次语音连接或转写未完整结束。评分仅涵盖已完成转写的回答。", "The voice session or transcription was interrupted. Feedback covers only answers with a completed transcript."))
    if saved == "failed":
        st.warning(_t("浏览器未确认写入，当前可重试保存或下载转写。", "Browser storage could not be confirmed. Retry or download the transcript."))
        _record_save_retry(record, location="history")
    if (duration := _duration_note(record)):
        st.caption(duration)
    _section_header(_t("面试转写", "Interview transcript"))
    transcript_view(turns, _t)
    completed_turns, _, total = prepare_transcript(turns)
    can_generate = any(turn["speaker"] == "candidate" for turn in completed_turns)
    if review is None:
        st.caption(_t(f"全场有 {total} 条实质回答，尚未评分。", f"{total} substantive answers in this session. No review created yet."))
    else:
        coverage_total = sum(turn["speaker"] == "candidate" for turn in completed_turns) if review.coverage is None else total
        for line in review_coverage_lines(review, coverage_total, language=st.session_state.ui_language):
            st.caption(line)
    reviews = st.session_state.interview_reviews
    historical = reviews.get(record.get("id")) if record.get("id") else None
    if historical is not None and review is None:
        st.caption(_t("历史复盘的原始转写版本无法确认。", "The original transcript version of this historical review is unverified."))
        st.text(historical.summary)
    if review is None and can_generate:
        st.caption(_t(
            "点击生成会将本场已完成的转写、公司、岗位、岗位 JD、练习模式及面试语言发送给 OpenAI。长转写按段处理。只有实质回答参与评分。",
            "Generating feedback sends completed dialogue, company, role, job description, practice mode, and interview language to OpenAI. Long transcripts are processed in sections. Only substantive answers are scored.",
        ))
        st.caption(_t("复盘会与这场转写一起保存在此浏览器。", "The report is saved to this browser with the session transcript."))
    elif review is None:
        st.caption(_t("至少需要一条完整回答才能生成复盘。", "A report requires at least one complete answer."))
    with st.container(horizontal=True, gap="small"):
        _download_transcript(record, key[0])
        if review is not None and st.button(_t("查看 AI 复盘", "View AI report"), key=f"open-review-{key[0]}", type="primary"):
            st.session_state.review_view_key = key
            st.rerun()
        if review is None and st.button(
            _t("生成复盘", "Generate review"), key=f"review-{key[0]}",
            type="primary", disabled=not can_generate,
        ):
            try:
                with st.spinner(_t("正在根据文字记录生成复盘…", "Generating feedback from the transcript…")):
                    reviews[key] = generate_interview_review(
                        _settings(), company=record["company"], role=record["role"], mode=record["mode"], turns=turns,
                        job_description=record.get("job_description", ""), language=record.get("language", "zh"),
                    )
                if record.get("snapshot_fingerprint"):
                    _request_review_save(key)
                st.session_state.review_view_key = key
                st.rerun()
            except Exception as exc:
                st.error(_provider_error(exc, "复盘生成失败。可重试，转写仍可下载。", "Feedback generation failed. Retry or download the transcript."))


def _open_interview_page() -> None:
    st.session_state.page = "AI 面试"


def _open_service_settings() -> None:
    st.session_state.page = SETTINGS_PAGE


def _provider_error(exc: Exception, zh: str, en: str) -> str:
    status = getattr(exc, "status_code", None)
    # Do not log exception text: providers may include submitted resume text.
    logger.warning("AI service failed (%s, status=%s)", type(exc).__name__, status)
    if status == 401:
        return _t("AI 服务暂时无法验证访问权限。请检查服务密钥配置，或联系部署者处理后重试。",
                  "The AI service could not verify access. Check the service key or contact the app administrator, then retry.")
    if status == 403:
        return _t("当前账号暂时无法使用这项 AI 服务。请联系部署者确认服务权限后重试。",
                  "This account cannot access the requested AI service. Ask the app administrator to check access, then retry.")
    if status == 429:
        if getattr(exc, "code", None) in {"insufficient_quota", "credit_balance_exhausted", "billing_hard_limit_reached"}:
            return _t("AI 服务的可用额度不足。请检查 API 账号额度，或联系部署者处理后重试。",
                      "The AI service has insufficient quota. Check the API account balance or contact the app administrator before retrying.")
        return _t("当前请求较多，请稍后重试。如果持续出现，请检查 API 账号用量限制。",
                  "There are too many requests right now. Try again shortly. If this continues, check the API account limits.")
    if isinstance(exc, TimeoutError) or type(exc).__name__ in {"APITimeoutError", "ReadTimeout", "ConnectTimeout"} or status in {408, 504}:
        return _t("AI 服务响应超时，请稍后重试。你可以保留当前资料，继续其他操作。",
                  "The AI service took too long to respond. Try again shortly; you can keep your current details and continue with other tasks.")
    if isinstance(exc, ConnectionError) or type(exc).__name__ in {"APIConnectionError", "ConnectError"}:
        return _t("暂时无法连接 AI 服务，请检查网络后重试。",
                  "We could not connect to the AI service. Check your connection and try again.")
    if status is not None and status >= 500:
        return _t("AI 服务暂时不可用，请稍后重试。",
                  "The AI service is temporarily unavailable. Please try again shortly.")
    return _t(zh, en)


def _deployment_setting(name: str, default: str = "") -> str:
    desktop_store = desktop_services.current()
    if desktop_store is not None and name in desktop_services.ACCOUNT_BY_SETTING:
        try:
            return desktop_store.read(desktop_services.ACCOUNT_BY_SETTING[name]) or ""
        except desktop_services.CredentialUnavailable:
            return ""
    return environment_value(name) or st.session_state.get(SECRET_FIELDS[name], "").strip() or default


def _text_model() -> str:
    return _deployment_setting("OPENAI_TEXT_MODEL", OpenAIProductSettings().text_model)


def _firecrawl_api_key() -> str:
    key = _deployment_setting("FIRECRAWL_API_KEY")
    if not key:
        if desktop_services.current() is not None:
            raise ValueError(_t("请在服务设置配置 Firecrawl Key，或跳过面经。", "Configure your Firecrawl key in Service settings or skip research."))
        raise ValueError(_t("平台尚未配置 Firecrawl。请由部署者在 Streamlit Secrets 中设置 FIRECRAWL_API_KEY。", "Firecrawl is not configured. Set FIRECRAWL_API_KEY in Streamlit Secrets."))
    return key


def _settings() -> OpenAIProductSettings:
    defaults = OpenAIProductSettings()
    return OpenAIProductSettings(
        api_key=_deployment_setting("OPENAI_API_KEY"),
        text_model=_text_model(),
        review_model=_deployment_setting("OPENAI_REVIEW_MODEL", defaults.review_model),
        realtime_model=_deployment_setting("OPENAI_REALTIME_MODEL", defaults.realtime_model),
        voice=_deployment_setting("OPENAI_REALTIME_VOICE"),
        base_url=defaults.base_url,
    )


def _reset_voice_attempt(interview_id: str) -> None:
    state = st.session_state
    state.realtime_secret = ""
    state.realtime_model_for_secret = ""
    state.realtime_secret_expires_at = None
    state.interview_session_id = interview_id
    state.voice_attempt_id = ""
    state.locked_simulation_minutes = None
    state.interview_voice = ""
    state.voice_acknowledgement = None
    state.training_turns = []


def _reset_preparation() -> None:
    _detach_resume(reset_upload=True)
    st.session_state.company_name = ""
    st.session_state.role_name = ""
    st.session_state.job_description = ""
    st.session_state.profile = None
    st.session_state.research = None
    st.session_state.research_last_failure = None
    st.session_state.research_skipped = False
    _reset_voice_attempt("")


def interview_progress(controller) -> tuple[float, str]:
    from coach.interview import Stage

    state = controller.state
    if state.stage in {Stage.MATERIALS, Stage.PLAN_GENERATION}:
        return 0.0, "Setup · confirm materials and generate questions"
    if state.stage in {Stage.REPORT_GENERATION, Stage.DONE}:
        label = "Report ready" if state.stage == Stage.DONE else "Preparing report"
        return 1.0, f"{label} · 3 of 3 main questions completed"
    suffix = " · follow-up" if state.pending_followup is not None else ""
    return state.question_index / 3, f"Interview · question {state.question_index + 1} of 3{suffix}"


if __name__ == "__main__":
    main()
