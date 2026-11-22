"""AI Mock Interview Coach — preparation, realtime interview, records, and settings."""

from __future__ import annotations

import hashlib
import html
import json
import random
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import streamlit as st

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
from coach.voice_review import LABELS, LABELS_EN, MAX_ANSWERS, MAX_TURNS, RUBRIC, RUBRIC_EN, export_review_markdown, prepare_transcript, review_fingerprint, score_summary
from voice_component import realtime_voice_component

APP_ROOT = Path(__file__).resolve().parent
PAGES = ("AI 面试", "记录")
EMPTY_DISCOVERY_TTL = 300
MAX_RESEARCH_SEARCHES = 5
RANDOM_INTERVIEW_VOICES = ("marin", "cedar", "coral", "sage", "verse", "alloy")
REALTIME_VOICE_PRESETS = frozenset((*RANDOM_INTERVIEW_VOICES, "ash", "ballad", "echo", "shimmer"))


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
        ack = st.session_state.get("voice_acknowledgement") or {}
        return not ack
    component = st.session_state.get(f"realtime_interview_{session_id}", {}) or {}
    return not bool(component.get("result"))


def _language_changed() -> None:
    # Do not relabel a completed interview; old records keep their own language.
    if not st.session_state.realtime_secret and st.session_state.profile is not None:
        st.session_state.profile = st.session_state.profile.model_copy(update={"language": st.session_state.ui_language})
        st.session_state.research = None


def _html(value: object) -> str:
    return html.escape(str(value), quote=True)


def _section_header(title: str, subtitle: str) -> None:
    st.markdown(
        f'<div class="section-head"><div><h2>{_html(title)}</h2><p>{_html(subtitle)}</p></div></div>',
        unsafe_allow_html=True,
    )


def main() -> None:
    st.set_page_config(page_title="MockMate | AI Interview Coach", page_icon="🎙️", layout="wide")
    _init_state()
    _receive_voice_result()
    _styles()
    st.sidebar.markdown(
        '<div class="brand"><div class="brand-mark">M</div><div><strong>MockMate</strong><span>AI Interview Coach</span></div></div>',
        unsafe_allow_html=True,
    )
    locked = _language_locked()
    st.sidebar.radio("Language / 语言", ["zh", "en"], format_func=lambda value: "中文" if value == "zh" else "English",
                     key="ui_language", horizontal=True, disabled=locked, on_change=_language_changed)
    if locked:
        st.sidebar.caption(_t("面试进行中，语言已锁定。", "Language is locked during the interview."))
    page_labels = {"AI 面试": _t("AI 面试", "Interview"), "记录": _t("记录", "Records")}
    page = st.sidebar.radio(_t("功能导航", "Navigation"), PAGES, key="page", label_visibility="collapsed", disabled=locked,
                            format_func=page_labels.__getitem__)
    st.sidebar.markdown(
        f'<div class="sidebar-note"><span>{_t("隐私保护", "Privacy")}</span><br>{_t("本应用的简历和记录保存在当前会话。各功能的发送范围见操作按钮旁。", "This app keeps resumes and records in the current session. See each action for the data it sends.")}</div>',
        unsafe_allow_html=True,
    )
    if page == "AI 面试":
        _interview_page()
    else:
        _records_page()


def _init_state() -> None:
    state = st.session_state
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
        "interview_mode_label": "模拟模式",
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
        "interview_session_id": "",
        "voice_attempt_id": "",
        "voice_acknowledgement": None,
        "session_records": [],
        "interview_reviews": {},
        **dict.fromkeys(SECRET_FIELDS.values(), ""),
        "secret_settings_loaded": False,
    }
    for key, value in defaults.items():
        state.setdefault(key, value)
    if not state.secret_settings_loaded:
        _load_secret_defaults()
        state.secret_settings_loaded = True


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


def _styles() -> None:
    st.markdown(
        """<style>
        :root{--ink:#172033;--muted:#667085;--line:#e7eaf0;--surface:#fff;--soft:#f7f8fb;--accent:#635bff;--accent2:#8b5cf6}
        .stApp{background:radial-gradient(circle at 82% 0%,rgba(99,91,255,.08),transparent 28rem),#f8f9fc;color:var(--ink)}
        .block-container{max-width:1160px;padding:2.4rem 2rem 4rem}
        [data-testid="stSidebar"]{background:#fff;border-right:1px solid var(--line)}
        [data-testid="stSidebar"]>div:first-child{padding:1.65rem 1.15rem}
        [data-testid="stSidebar"] [role="radiogroup"]{gap:.35rem}
        [data-testid="stSidebar"] label[data-baseweb="radio"]{padding:.7rem .8rem;border-radius:10px;transition:.18s ease}
        [data-testid="stSidebar"] label[data-baseweb="radio"]:hover{background:#f2f3ff}
        [data-testid="stSidebar"] label[data-baseweb="radio"]:has(input:checked){background:#eeefff;color:#5148e5;font-weight:650}
        .brand{display:flex;align-items:center;gap:.72rem;margin:.05rem .15rem 1.6rem}
        .brand-mark{display:grid;place-items:center;width:2.15rem;height:2.15rem;border-radius:11px;background:linear-gradient(145deg,var(--accent),var(--accent2));color:#fff;font-weight:800;box-shadow:0 8px 18px rgba(99,91,255,.24)}
        .brand strong{display:block;font-size:1.02rem;color:var(--ink);letter-spacing:-.02em}.brand span{display:block;color:#98a2b3;font-size:.7rem;margin-top:.05rem}
        .sidebar-note{margin-top:2rem;padding:.85rem .9rem;border-radius:12px;background:#f8f9fc;border:1px solid #eef0f4;color:#7b8497;font-size:.74rem;line-height:1.55}.sidebar-note span{color:#475467;font-weight:700}
        h1,h2,h3{letter-spacing:-.035em;color:var(--ink)}
        .hero{position:relative;overflow:hidden;padding:2.25rem 2.4rem;border:1px solid rgba(99,91,255,.12);border-radius:24px;background:linear-gradient(135deg,#fff 0%,#f4f2ff 100%);box-shadow:0 18px 45px rgba(34,41,57,.07);margin-bottom:1.75rem}
        .hero:after{content:"";position:absolute;width:15rem;height:15rem;border-radius:50%;right:-5rem;top:-7rem;background:linear-gradient(140deg,rgba(99,91,255,.2),rgba(139,92,246,.04))}
        .hero-badge{display:inline-flex;align-items:center;gap:.35rem;padding:.3rem .62rem;border-radius:999px;background:#ecebff;color:#554de5;font-size:.73rem;font-weight:700;margin-bottom:.9rem}
        .hero h1{position:relative;margin:0;color:#1d2440;font-size:clamp(1.8rem,3.6vw,2.75rem);line-height:1.08;z-index:1}.hero p{position:relative;max-width:42rem;margin:.8rem 0 0;color:#667085;font-size:1rem;line-height:1.7;z-index:1}
        .section-head{display:flex;align-items:flex-start;justify-content:space-between;gap:1rem;margin:1.65rem 0 .9rem}.section-head h2{font-size:1.32rem;margin:0}.section-head p{margin:.32rem 0 0;color:var(--muted);font-size:.84rem}
        .step{display:flex;align-items:center;gap:.55rem;font-weight:720;color:#2d3650;margin:.2rem 0 .85rem}.step-num{display:inline-grid;place-items:center;width:1.58rem;height:1.58rem;border-radius:8px;background:#eeefff;color:#554de5;font-size:.76rem}
        .mode-card{min-height:4.7rem;padding:.9rem 1rem;border:1px solid #e8e9f5;border-radius:13px;background:#fafaff;color:#667085;font-size:.84rem;line-height:1.55}.mode-card b{color:#353d58}
        .profile-strip{display:grid;grid-template-columns:1.2fr 1.2fr .8fr;gap:.75rem;margin:.3rem 0 1.2rem}.profile-item{padding:.85rem 1rem;background:#fff;border:1px solid var(--line);border-radius:13px}.profile-item span{display:block;color:#98a2b3;font-size:.71rem;margin-bottom:.2rem}.profile-item strong{color:#344054;font-size:.94rem}
        .callout{padding:1rem 1.1rem;border:1px solid #e8e7ff;border-radius:14px;background:#f8f7ff;color:#535d76;font-size:.87rem;line-height:1.65}
        [data-testid="stMetric"]{background:#fff;border:1px solid var(--line);padding:.8rem 1rem;border-radius:13px}
        [data-testid="stFileUploader"]{background:#fff;border-radius:14px}[data-testid="stFileUploaderDropzone"]{border:1.5px dashed #cfd3df;background:#fafbfe;border-radius:13px}
        .stTextInput input,.stTextArea textarea{border-color:#dfe3eb!important;border-radius:10px!important;background:#fff!important}.stTextInput input:focus,.stTextArea textarea:focus{border-color:#8179ff!important;box-shadow:0 0 0 3px rgba(99,91,255,.09)!important}
        .stButton>button,.stDownloadButton>button{border-radius:10px;min-height:2.55rem;font-weight:650;border-color:#dfe3eb;transition:.18s ease}.stButton>button[kind="primary"]{background:linear-gradient(135deg,var(--accent),#7568ff);border:0;box-shadow:0 7px 16px rgba(99,91,255,.18)}.stButton>button:hover,.stDownloadButton>button:hover{transform:translateY(-1px)}
        [data-testid="stAlert"]{border-radius:13px;border-width:1px}[data-testid="stExpander"]{background:#fff;border:1px solid var(--line);border-radius:13px;overflow:hidden}
        hr{border-color:var(--line)!important;margin:1.8rem 0!important}
        @media(max-width:760px){.block-container{padding:1.35rem .9rem 3rem}.hero{padding:1.5rem 1.25rem;border-radius:18px}.profile-strip{grid-template-columns:1fr}.section-head{display:block}}
        </style>""",
        unsafe_allow_html=True,
    )


def _interview_page() -> None:
    st.markdown(
        _t('<div class="hero"><div class="hero-badge">✦ AI 语音面试教练</div><h1>让每一次回答<br>都更接近理想表现</h1><p>结合你的简历、目标岗位与公开面经，打造真实的语音模拟面试，并提供有依据的个性化改进建议。</p></div>',
           '<div class="hero"><div class="hero-badge">✦ AI VOICE INTERVIEW COACH</div><h1>Make every answer<br>more effective</h1><p>Practice a personalized voice interview using your resume, target role, and public interview references.</p></div>'),
        unsafe_allow_html=True,
    )
    profile: CandidateProfile | None = st.session_state.profile
    if profile is None:
        _setup_panel()
        return
    mode_label = _t("模拟模式", "Simulation") if profile.mode == InterviewMode.SIMULATION else _t("训练模式", "Training")
    st.markdown(
        f'<div class="profile-strip"><div class="profile-item"><span>{_t("目标公司", "Company")}</span><strong>{_html(profile.company_name)}</strong></div>'
        f'<div class="profile-item"><span>{_t("目标岗位", "Role")}</span><strong>{_html(profile.role_name)}</strong></div>'
        f'<div class="profile-item"><span>{_t("面试模式", "Mode")}</span><strong>{mode_label}</strong></div></div>',
        unsafe_allow_html=True,
    )
    if st.button(_t("重新填写面试资料", "Start new interview"), disabled=_language_locked()):
        _reset_preparation()
        st.rerun()
    _research_panel(profile)
    if st.session_state.research is not None or st.session_state.research_skipped:
        _voice_panel(profile, st.session_state.research)


def _setup_panel() -> None:
    _section_header(_t("开始面试准备", "Prepare your interview"), _t("完善三项信息，我们会据此生成更贴近目标岗位的面试体验。", "Add your details to personalize the interview."))
    left, right = st.columns([1.05, 1], gap="large")
    with left:
        st.markdown(f'<div class="step"><span class="step-num">01</span>{_t("上传并确认简历", "Upload and confirm your resume")}</div>', unsafe_allow_html=True)
        state = st.session_state
        upload_key = f"resume_upload_{state.resume_uploader_generation}"
        uploaded = st.file_uploader(
            _t("支持 PDF、Word（.docx）和图片", "PDF, Word (.docx), or image"),
            type=["pdf", "docx", "png", "jpg", "jpeg"],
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
                if st.button(_t("移除附件", "Remove attachment")):
                    _detach_resume(reset_upload=True)
                    st.rerun()
            result = attachment.result
            if result.error:
                st.error(result.error)
            for warning in result.warnings:
                st.warning(warning)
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
        if "resume_text" not in state:
            state.resume_text = state.resume_draft
        state.resume_draft = st.text_area(
            _t("简历文字预览（可编辑）", "Resume text (review and edit)"), key="resume_text", height=330,
        )
    with right:
        st.markdown(f'<div class="step"><span class="step-num">02</span>{_t("填写目标公司与岗位", "Enter your target company and role")}</div>', unsafe_allow_html=True)
        st.text_input(_t("公司名称", "Company"), key="company_name", placeholder=_t("例如：腾讯", "e.g. HSBC"))
        st.text_input(_t("准备面试的岗位", "Target role"), key="role_name", placeholder=_t("例如：数据分析师", "e.g. Data analyst"))
        st.text_area(
            _t("岗位 JD（选填）", "Job description (optional)"),
            key="job_description",
            height=220,
            placeholder=_t("粘贴岗位职责和任职要求；留空时将根据岗位名称、简历和公开面经生成问题", "Paste the responsibilities and requirements, or leave blank to use the role and public references."),
        )
        st.markdown(f'<div class="step"><span class="step-num">03</span>{_t("选择练习方式", "Choose a practice mode")}</div>', unsafe_allow_html=True)
        mode_labels = {"模拟模式": _t("模拟模式", "Simulation"), "训练模式": _t("训练模式", "Training")}
        st.radio(
            _t("模式", "Mode"),
            ["模拟模式", "训练模式"],
            key="interview_mode_label",
            horizontal=True,
            label_visibility="collapsed",
            format_func=mode_labels.__getitem__,
        )
        if st.session_state.interview_mode_label == "模拟模式":
            st.markdown(_t('<div class="mode-card"><b>模拟模式</b><br>从自我介绍到结束完整模拟；过程中不提示答案，结束后统一复盘。</div>', '<div class="mode-card"><b>Simulation</b><br>Complete the interview without coaching until the review.</div>'), unsafe_allow_html=True)
        else:
            st.markdown(_t('<div class="mode-card"><b>训练模式</b><br>每次回答后立即指出一个优点、关键不足和改进方法，并可重答。</div>', '<div class="mode-card"><b>Training</b><br>Get immediate coaching after each answer and optionally try again.</div>'), unsafe_allow_html=True)
        st.write("")
        if st.button(_t("确认面试资料", "Confirm interview details"), type="primary", use_container_width=True):
            _save_profile()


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
            st.error(str(exc))
        return
    if state.resume_attachment is not attachment or state.get("resume_text", state.resume_draft) != draft_before:
        return
    state.resume_draft = state.resume_text = text
    st.success(_t("识别完成，请检查并修正文字。", "Extraction complete. Please review and edit the text."))


def _save_profile() -> None:
    try:
        mode = InterviewMode.SIMULATION if st.session_state.interview_mode_label == "模拟模式" else InterviewMode.TRAINING
        attachment = st.session_state.resume_attachment
        profile = CandidateProfile(
            resume_text=st.session_state.resume_draft,
            resume_filename=attachment.filename if attachment else "",
            company_name=st.session_state.company_name,
            role_name=st.session_state.role_name,
            job_description=st.session_state.job_description,
            mode=mode,
            language=st.session_state.ui_language,
        )
        st.session_state.profile = profile
        st.session_state.research = None
        st.session_state.research_last_failure = None
        st.session_state.research_skipped = False
        _reset_voice_attempt(uuid.uuid4().hex)
        st.rerun()
    except Exception as exc:
        st.error(f"{_t('请检查输入', 'Please check your input')}: {exc}")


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


def _search_for_profile(profile: CandidateProfile, key: tuple[int, str]) -> None:
    state = st.session_state
    inflight = state.research_inflight
    cache = state.research_discovery_cache
    token = object()
    if inflight.setdefault("search", token) is not token:
        st.info(_t("已有搜索正在进行。", "A search is already in progress."))
        return
    try:
        cached = _get_discovery(key)
        if cached is not None and (cached.sources or cached.status == "empty"):
            st.rerun()
        if state.firecrawl_search_runs >= MAX_RESEARCH_SEARCHES:
            st.error(_t("当前会话已达到搜索上限。你可以跳过面经继续面试。", "This session has reached its search limit. You can skip research and continue."))
            return
        try:
            api_key = _firecrawl_api_key()
        except ValueError as exc:
            st.error(str(exc))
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
    _section_header(_t("岗位面试情报", "Interview research"), "")
    if state.research_skipped:
        st.info(_t("本次使用简历和岗位资料练习。", "This interview uses your resume and role details."))
        if not state.realtime_secret and st.button(_t("返回面经准备", "Return to interview research")):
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
    # Freeze the selected brief once voice has been initialized. Until then,
    # only a cache hit for the current sources, profile and model is usable.
    brief: ResearchBrief | None = state.research if state.realtime_secret else None
    if not state.realtime_secret:
        state.research = None
    if brief is None and (discovery is None or not discovery.sources):
        if discovery is None or discovery.status in {"failed", "partial"}:
            st.caption(_t("Firecrawl 接收公司和岗位作为查询。", "Firecrawl receives the company and role as the search query."))
            label = _t("搜索公开面经", "Search public interview references") if discovery is None else _t("重新搜索公开面经", "Retry public interview search")
            if st.button(label, type="primary"):
                _search_for_profile(profile, key)
        return
    if brief is None and discovery is not None:
        settings = _settings()
        summary_key = _summary_cache_key(profile, discovery.sources, settings.text_model)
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
                            settings, company=profile.company_name, role=profile.role_name,
                            job_description=profile.job_description, discovered_sources=discovery.sources,
                            language=profile.language,
                        )
                        cache[summary_key] = brief
                    if state.profile is profile and not state.research_skipped:
                        st.rerun()
                except Exception:
                    st.error(_t(
                        "摘要整理失败。可重试整理，已有搜索结果会保留。",
                        "The summary failed. Retry summarizing to reuse the existing search results.",
                    ))
                finally:
                    inflight.pop(action, None)
            return
        state.research = brief
    st.markdown(f'<div class="callout">{_html(brief.summary)}</div>', unsafe_allow_html=True)
    a, b, c = st.columns(3)
    _bullet_box(a, _t("可能考察主题", "Likely topics"), brief.likely_topics)
    _bullet_box(b, _t("经验帖提及的流程", "Reported process"), brief.reported_process)
    _bullet_box(c, _t("准备建议", "Preparation tips"), brief.preparation_tips)
    if brief.reference_questions:
        with st.expander(f"{_t('面经参考问题', 'Reference questions')} ({len(brief.reference_questions)})"):
            for index, question in enumerate(brief.reference_questions[:8], start=1):
                st.markdown(f"**{index}.** {question}")
            st.caption(_t("AI 面试官会优先参考这些主题，并结合你的简历与 JD 调整措辞和难度。", "The interviewer uses these topics alongside your resume and job description."))
    _research_sources(brief.sources)
    st.caption(brief.caveat)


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
            st.markdown(f"- {item}")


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
        instructions = build_realtime_instructions(profile, research)
        session_settings = _settings()
        voice = session_settings.voice or state.interview_voice or random.choice(RANDOM_INTERVIEW_VOICES)
        if voice not in REALTIME_VOICE_PRESETS:
            st.error(_t("OPENAI_REALTIME_VOICE 不是受支持的预设音色。",
                        "OPENAI_REALTIME_VOICE must be a supported preset voice."))
            return
        session_settings = session_settings.model_copy(update={"voice": voice})
        with st.spinner(_t("正在准备语音面试…", "Preparing the voice interview…")):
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
        state.voice_attempt_id = uuid.uuid4().hex
        state.voice_acknowledgement = None
        st.rerun()
    except Exception:
        st.error(_t("无法签发语音凭据。请检查 OpenAI 配置后重试。", "Could not issue a voice credential. Check the OpenAI configuration and retry."))
    finally:
        inflight.pop("credential", None)


def _voice_connection_failure(interview_id: str, attempt_id: str) -> str | None:
    component = st.session_state.get(f"realtime_interview_{interview_id}", {}) or {}
    failure = component.get("connection_failure")
    if (
        isinstance(failure, dict)
        and failure.get("interview_id") == interview_id
        and failure.get("attempt_id") == attempt_id
        and failure.get("reason") in ("expired", "handshake")
    ):
        return failure["reason"]
    return None


def _voice_panel(profile: CandidateProfile, research: ResearchBrief | None) -> None:
    st.divider()
    _section_header(_t("实时语音面试", "Live voice interview"), _t("自我介绍 → 简历深挖 → 行为问题 → 专业问题 → 候选人提问与结束", "Introduction → Resume → Behavioral → Technical → Your questions"))
    answer_labels = {"自动语音": _t("自动语音", "Automatic"), "手动完成回答": _t("手动完成回答", "Finish answer manually")}
    st.radio(
        _t("回答方式", "Answer mode"),
        ["自动语音", "手动完成回答"],
        format_func=answer_labels.__getitem__,
        key="voice_input_mode",
        horizontal=True,
        disabled=bool(st.session_state.realtime_secret),
        help=_t("手动完成回答：面试官说完后自动开始聆听，说完后点击按钮提交。", "Manual mode starts listening after the interviewer speaks. Click Finish answer when ready."),
    )
    if not st.session_state.realtime_secret:
        st.info(_t("语音服务已由平台配置。点击下方按钮准备本次实时面试连接。", "Prepare a secure connection to start your voice interview."))
        _voice_data_notice(research)
        if st.button(_t("初始化安全语音连接", "Initialize secure voice connection"), type="primary"):
            _issue_voice_credential(profile, research)
        return
    session_id = st.session_state.interview_session_id or uuid.uuid4().hex
    st.session_state.interview_session_id = session_id
    if not st.session_state.voice_attempt_id:
        st.session_state.voice_attempt_id = uuid.uuid4().hex
    ack = st.session_state.voice_acknowledgement
    attempt_id = st.session_state.voice_attempt_id
    failure = None if ack else _voice_connection_failure(session_id, attempt_id)
    if failure:
        st.warning(_t("语音凭据已过期。", "The voice credential expired.") if failure == "expired" else
                   _t("语音握手失败。可用相同资料原地重试。", "The voice handshake failed. You can retry with the same details."))
        _voice_data_notice(research)
        if st.button(_t("换发语音凭据", "Renew voice credential"), type="primary"):
            _issue_voice_credential(profile, research)
    if ack and ack.get("status") in ("saved", "cancelled"):
        if st.button(_t("使用相同资料再面试", "Interview again with the same details")):
            _reset_voice_attempt(uuid.uuid4().hex)
            st.rerun()
    saved_record = next((record for record in st.session_state.session_records if record.get("id") == session_id), {})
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
        initial_turns=saved_record.get("turns", []),
        key=f"realtime_interview_{session_id}",
    )
    st.caption(_t("连接建立后可持续完成整场面试；请勿刷新页面或切换导航。浏览器拒绝麦克风或网络阻止 WebSocket 时，连接会中断。音频默认不保存。", "Keep this page open during the interview. Microphone permission and a WebSocket connection are required. Audio is not saved by default."))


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
    if not isinstance(turns, list) or any(
        not isinstance(turn, dict)
        or turn.get("speaker") not in ("candidate", "interviewer")
        or not isinstance(turn.get("text"), str)
        for turn in turns
    ):
        return
    snapshot = {key: result.get(key) for key in ("turns", "incomplete", "ended_at", "reason")}
    fingerprint = hashlib.sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()
    records = state.session_records
    existing = next((record for record in records if record.get("id") == session_id), None)
    previous_ack = state.get("voice_acknowledgement") or {}
    if existing is None and previous_ack.get("snapshot_id") == attempt_id and previous_ack.get("status") == "cancelled":
        return
    if existing is None and not turns and snapshot["reason"] == "cancelled":
        state.voice_acknowledgement = {"snapshot_id": attempt_id, "status": "cancelled"}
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
            "end_reason": snapshot["reason"],
            "snapshot_fingerprint": fingerprint,
        })
    state.voice_acknowledgement = {
        "snapshot_id": attempt_id,
        "status": "saved" if existing is None or existing.get("snapshot_fingerprint") == fingerprint else "conflict",
    }


def _records_page() -> None:
    st.markdown(
        _t('<div class="hero"><div class="hero-badge">✦ 复盘中心</div><h1>面试记录</h1><p>查看完整实时转写、下载记录，并基于你的真实回答生成下一步改善建议。</p></div>', '<div class="hero"><div class="hero-badge">✦ REVIEW CENTER</div><h1>Interview records</h1><p>Review and download transcripts and generate personalized feedback.</p></div>'),
        unsafe_allow_html=True,
    )
    records = st.session_state.session_records
    if not records:
        st.info(_t("还没有面试记录。请先在“AI 面试”中开始一次语音面试。", "No records yet. Start a voice interview first."))
        return
    total_turns = sum(len(item.get("turns", [])) for item in records)
    latest = records[-1]
    m1, m2, m3 = st.columns(3)
    m1.metric(_t("面试次数", "Interviews"), len(records))
    m2.metric(_t("累计对话", "Conversation turns"), total_turns)
    m3.metric(_t("最近岗位", "Latest role"), latest.get("role", "—"))
    st.write("")
    for index, record in enumerate(reversed(records), start=1):
        with st.expander(f"{record['company']} · {record['role']} · #{index}", expanded=index == 1):
            if record.get("incomplete"):
                st.warning(_t("本次语音连接或转写未完整结束。评分仅涵盖已完成转写的回答。", "The voice session or transcription was interrupted. Feedback covers only answers with a completed transcript."))
            for turn in record.get("turns", []):
                speaker = _t("你", "You") if turn.get("speaker") == "candidate" else _t("AI 面试官", "AI interviewer")
                partial = _t("（转写未完成）", " (partial transcript)") if turn.get("final") is False else ""
                st.markdown(f"**{speaker}{partial}**  {turn.get('text', '')}")
                if turn.get("feedback"):
                    st.success(turn["feedback"])
            transcript = "\n\n".join(
                f"{'Candidate' if turn.get('speaker') == 'candidate' else 'AI Interviewer'}"
                f"{' (partial transcript)' if turn.get('final') is False else ''}: {turn.get('text', '')}"
                for turn in record.get("turns", [])
            )
            st.download_button(_t("下载文字记录", "Download transcript"), transcript, file_name="interview-transcript.md", mime="text/markdown", key=f"download-{index}")
            record_language = record.get("language", "zh")
            st.caption(_t("面试和报告语言：", "Interview and report language: ") + ("English" if record_language == "en" else "中文"))
            record_id = record.get("id") or f"legacy-position-{len(records) - index}"
            review_key = (record_id, review_fingerprint(record))
            reviews = st.session_state.interview_reviews
            review = reviews.get(review_key)
            historical = reviews.get(record.get("id")) if record.get("id") else None
            if historical is not None and review is None:
                st.caption(_t("历史复盘的原始转写版本无法确认。", "The original transcript version of this historical review is unverified."))
                st.write(historical.summary)
            _, assessed_answers, total_answers = prepare_transcript(record.get("turns", []))
            if review is None and assessed_answers:
                st.caption(_t(
                    f"生成复盘会将最多前 {MAX_TURNS} 个已完成轮次的转写、公司、岗位、岗位 JD、练习模式及面试语言发送给 OpenAI。其中最多 {MAX_ANSWERS} 条候选人回答参与评分。",
                    f"Generating feedback sends OpenAI up to the first {MAX_TURNS} completed turns, plus the company, role, job description, practice mode, and interview language. Up to {MAX_ANSWERS} candidate answers are scored.",
                ))
            if review is None and st.button(
                _t("生成改善建议", "Generate feedback"), key=f"review-{record_id}",
                type="primary", disabled=not assessed_answers,
                help=_t("需要至少一条完整回答。", "At least one complete answer is needed.") if not assessed_answers else None,
            ):
                try:
                    with st.spinner(_t("正在根据文字记录生成复盘…", "Generating feedback from the transcript…")):
                        reviews[review_key] = generate_interview_review(
                            _settings(),
                            company=record["company"],
                            role=record["role"],
                            mode=record["mode"],
                            turns=record.get("turns", []),
                            job_description=record.get("job_description", ""),
                            language=record.get("language", "zh"),
                        )
                    st.rerun()
                except Exception as exc:
                    st.error(f"{_t('复盘生成失败', 'Feedback generation failed')}: {exc}")
            if review is not None:
                st.markdown(_t("### AI 改善建议", "### AI feedback"))
                st.write(review.summary)
                averages, overall = score_summary(review)
                rated_dimensions = sum(value is not None for value in averages.values())
                if overall is not None:
                    st.metric(_t("练习综合分", "Overall practice score"), f"{overall:.2f} / 5")
                else:
                    st.info(_t("当前回答证据不足，无法计算综合分。", "Insufficient evidence to calculate an overall score."))
                st.caption(
                    _t(
                        f"评分覆盖 {len(review.answer_reviews)} / {total_answers} 条候选人回答，{rated_dimensions} / 4 个维度。最多评估前 10 条回答及前 120 条对话；未评估项不计零分，各有分数的维度等权计算。分数仅供练习，不代表录用预测。",
                        f"Reviewed {len(review.answer_reviews)} / {total_answers} answers and {rated_dimensions} / 4 dimensions. At most the first 10 answers and 120 turns are evaluated. Unassessed items do not count as zero; scored dimensions have equal weight. Scores are for practice, not hiring predictions."
                    )
                )
                columns = st.columns(4)
                labels = LABELS_EN if st.session_state.ui_language == "en" else LABELS
                for column, (name, label) in zip(columns, labels.items()):
                    value = averages[name]
                    column.metric(label, _t("证据不足", "Insufficient evidence") if value is None else f"{value:.2f} / 5")
                with st.expander(_t("查看评分标准", "Scoring rubric")):
                    st.write(RUBRIC_EN if st.session_state.ui_language == "en" else RUBRIC)
                    st.caption(_t("评分依据文字转写，不能评价语速、声音或口音；转写可能存在错误。", "Scores are based on transcripts, not speech delivery; transcription may contain errors."))
                by_id = {answer.answer_id: answer for answer in review.answer_reviews}
                for answer_id, original in assessed_answers.items():
                    item = by_id[answer_id]
                    with st.expander(f"{answer_id} · {_t('逐条回答反馈', 'Answer feedback')}"):
                        st.markdown(_t("**候选人回答**", "**Candidate answer**"))
                        st.write(original)
                        for dimension in item.dimensions:
                            value = _t("证据不足", "Insufficient evidence") if dimension.score is None else f"{dimension.score} / 5"
                            st.markdown(f"**{labels[dimension.dimension]}：{value}**")
                            if dimension.evidence_quote:
                                st.caption(f"{_t('原话依据', 'Evidence')}: {dimension.evidence_quote}")
                            st.write(dimension.explanation)
                            st.write(f"{_t('改进', 'Suggestion')}: {dimension.suggestion}")
                        st.markdown(_t("**优点**", "**Strengths**"))
                        for value in item.strengths:
                            st.write(f"- {value}")
                        st.markdown(_t("**可改进**", "**Improvements**"))
                        for value in item.improvements:
                            st.write(f"- {value}")
                        if item.star is not None:
                            st.markdown(_t("**STAR 经历题分析**", "**STAR analysis**"))
                            for label, value in ((_t("情境", "Situation"), item.star.situation), (_t("任务", "Task"), item.star.task),
                                                 (_t("行动", "Action"), item.star.action), (_t("结果", "Result"), item.star.result),
                                                 (_t("缺口", "Missing"), item.star.missing)):
                                st.write(f"- {label}：{value or _t('未提及', 'Not mentioned')}")
                if review.improved_answer is not None:
                    st.markdown(f"**{_t('参考回答', 'Example answer')} ({review.improved_answer.answer_id})**")
                    st.write(review.improved_answer.text)
                    st.caption(_t("请用自己的真实经历替换占位内容，勿将参考回答中的假设当作事实。", "Replace placeholders with your own experience; do not present assumptions as facts."))
                st.markdown(_t("**做得好的地方**", "**Overall strengths**"))
                for item in review.strengths:
                    st.markdown(f"- {item}")
                st.markdown(_t("**最需要改善**", "**Priorities for improvement**"))
                for item in review.improvements:
                    st.markdown(f"- {item}")
                st.markdown(_t("**下一步训练计划**", "**Next steps**"))
                for item in review.action_plan:
                    st.markdown(f"- {item}")
                st.caption(_t("AI 反馈基于文字记录，仅供模拟练习；面试题和追问因人而异，分数不适用于候选人之间的比较。", "Feedback is based on the transcript and is for practice only; scores should not be used to compare candidates."))
                st.download_button(
                    _t("下载评分复盘", "Download feedback"), export_review_markdown(review, assessed_answers, total_answers, record["role"], language=record.get("language", "zh")),
                    file_name="interview-review.md", mime="text/markdown", key=f"review-download-{record_id}",
                )


def _deployment_setting(name: str, default: str = "") -> str:
    return environment_value(name) or st.session_state.get(SECRET_FIELDS[name], "").strip() or default


def _firecrawl_api_key() -> str:
    key = _deployment_setting("FIRECRAWL_API_KEY")
    if not key:
        raise ValueError(_t("平台尚未配置 Firecrawl。请由部署者在 Streamlit Secrets 中设置 FIRECRAWL_API_KEY。", "Firecrawl is not configured. Set FIRECRAWL_API_KEY in Streamlit Secrets."))
    return key


def _settings() -> OpenAIProductSettings:
    defaults = OpenAIProductSettings()
    return OpenAIProductSettings(
        api_key=_deployment_setting("OPENAI_API_KEY"),
        text_model=_deployment_setting("OPENAI_TEXT_MODEL", defaults.text_model),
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
    state.interview_voice = ""
    state.voice_acknowledgement = None


def _reset_preparation() -> None:
    _detach_resume(reset_upload=True)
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
