"""AI Mock Interview Coach — preparation, realtime interview, records, and settings."""

from __future__ import annotations

import hashlib
import html
import os
import random
import uuid
from pathlib import Path

import streamlit as st

from coach.firecrawl_service import search_public_interview_experience
from coach.interview_prompt import build_realtime_instructions
from coach.openai_service import (
    create_realtime_credential,
    generate_interview_review,
    parse_resume_image,
    research_interview_experience,
)
from coach.product_models import CandidateProfile, InterviewMode, OpenAIProductSettings, ResearchBrief
from coach.resume_parser import ParseResult, parse_pdf, parse_resume_upload
from coach.voice_review import LABELS, LABELS_EN, RUBRIC, RUBRIC_EN, export_review_markdown, prepare_transcript, score_summary
from voice_component import realtime_voice_component

APP_ROOT = Path(__file__).resolve().parent
PAGES = ("AI 面试", "记录")


def _t(zh: str, en: str) -> str:
    return en if st.session_state.get("ui_language", "zh") == "en" else zh


def _language_locked() -> bool:
    if not st.session_state.realtime_secret:
        return False
    session_id = st.session_state.interview_session_id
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
    page = st.sidebar.radio(_t("功能导航", "Navigation"), PAGES, key="page", label_visibility="collapsed",
                            format_func=lambda value: _t(value, {"AI 面试": "Interview", "记录": "Records"}[value]))
    st.sidebar.markdown(
        f'<div class="sidebar-note"><span>{_t("隐私保护", "Privacy")}</span><br>{_t("简历与记录仅保存在当前会话，音频默认不落盘。", "Resumes and records stay in this session. Audio is not saved by default.")}</div>',
        unsafe_allow_html=True,
    )
    if page == "AI 面试":
        _interview_page()
    else:
        _records_page()


def _init_state() -> None:
    defaults = {
        "page": "AI 面试",
        "ui_language": "zh",
        "resume_text": "",
        "resume_result": None,
        "resume_signature": "",
        "resume_bytes": b"",
        "resume_filename": "",
        "company_name": "",
        "role_name": "",
        "job_description": "",
        "interview_mode_label": "模拟模式",
        "profile": None,
        "research": None,
        "research_cache": {},
        "firecrawl_credits_used": 0,
        "firecrawl_search_runs": 0,
        "firecrawl_secret_api_key": "",
        "realtime_secret": "",
        "realtime_model_for_secret": "",
        "interview_voice": "",
        "voice_input_mode": "自动语音",
        "interview_session_id": "",
        "session_records": [],
        "interview_reviews": {},
        "openai_secret_api_key": "",
        "openai_secret_text_model": "",
        "openai_secret_realtime_model": "",
        "openai_secret_voice": "",
        "openai_secret_base_url": "",
        "secret_settings_loaded": False,
    }
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)
    if not st.session_state.secret_settings_loaded:
        _load_secret_defaults()
        st.session_state.secret_settings_loaded = True


def _load_secret_defaults() -> None:
    try:
        secrets = st.secrets
        st.session_state.openai_secret_api_key = str(secrets.get("OPENAI_API_KEY", ""))
        st.session_state.openai_secret_text_model = str(secrets.get("OPENAI_TEXT_MODEL", ""))
        st.session_state.openai_secret_realtime_model = str(secrets.get("OPENAI_REALTIME_MODEL", ""))
        st.session_state.openai_secret_voice = str(secrets.get("OPENAI_REALTIME_VOICE", ""))
        st.session_state.openai_secret_base_url = str(secrets.get("OPENAI_BASE_URL", ""))
        st.session_state.firecrawl_secret_api_key = str(secrets.get("FIRECRAWL_API_KEY", ""))
    except Exception:
        return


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
    if st.button(_t("重新填写面试资料", "Start new interview")):
        _reset_preparation()
        st.rerun()
    _research_panel(profile)
    if st.session_state.research is not None:
        _voice_panel(profile, st.session_state.research)


def _setup_panel() -> None:
    _section_header(_t("开始面试准备", "Prepare your interview"), _t("完善三项信息，我们会据此生成更贴近目标岗位的面试体验。", "Add your details to personalize the interview."))
    left, right = st.columns([1.05, 1], gap="large")
    with left:
        st.markdown(f'<div class="step"><span class="step-num">01</span>{_t("上传并确认简历", "Upload and confirm your resume")}</div>', unsafe_allow_html=True)
        uploaded = st.file_uploader(
            _t("支持 PDF、Word（.docx）和图片", "PDF, Word (.docx), or image"),
            type=["pdf", "docx", "png", "jpg", "jpeg"],
            help=_t("单个文件最大 15MB。图片识别会发送至你配置的 OpenAI API。", "Maximum 15 MB. Image extraction sends the image to the configured OpenAI API."),
        )
        if uploaded is not None:
            _load_resume_upload(uploaded.getvalue(), uploaded.name)
        result: ParseResult | None = st.session_state.resume_result
        if result is not None:
            if result.error:
                st.error(result.error)
            for warning in result.warnings:
                st.warning(warning)
            suffix = st.session_state.resume_filename.rsplit(".", 1)[-1].lower()
            if result.needs_vision and suffix in {"png", "jpg", "jpeg"} and not st.session_state.resume_text:
                if st.button(_t("使用 OpenAI 识别图片简历", "Extract resume image using OpenAI"), type="primary"):
                    _vision_extract()
        st.text_area(_t("简历文字预览（可编辑）", "Resume text (review and edit)"), key="resume_text", height=330)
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
        st.radio(
            _t("模式", "Mode"),
            ["模拟模式", "训练模式"],
            key="interview_mode_label",
            horizontal=True,
            label_visibility="collapsed",
            format_func=lambda value: _t(value, {"模拟模式": "Simulation", "训练模式": "Training"}[value]),
        )
        if st.session_state.interview_mode_label == "模拟模式":
            st.markdown(_t('<div class="mode-card"><b>模拟模式</b><br>从自我介绍到结束完整模拟；过程中不提示答案，结束后统一复盘。</div>', '<div class="mode-card"><b>Simulation</b><br>Complete the interview without coaching until the review.</div>'), unsafe_allow_html=True)
        else:
            st.markdown(_t('<div class="mode-card"><b>训练模式</b><br>每次回答后立即指出一个优点、关键不足和改进方法，并可重答。</div>', '<div class="mode-card"><b>Training</b><br>Get immediate coaching after each answer and optionally try again.</div>'), unsafe_allow_html=True)
        st.write("")
        if st.button(_t("保存资料并搜索面试参考", "Save details and prepare interview"), type="primary", use_container_width=True):
            _save_profile()


def _load_resume_upload(data: bytes, filename: str) -> None:
    signature = hashlib.sha256(filename.lower().encode("utf-8") + b"\0" + data).hexdigest()
    if signature == st.session_state.resume_signature:
        return
    st.session_state.resume_text = ""
    result = parse_resume_upload(data, filename)
    st.session_state.resume_signature = signature
    st.session_state.resume_bytes = data
    st.session_state.resume_filename = filename
    st.session_state.resume_result = result
    if result.text:
        st.session_state.resume_text = result.text


def _vision_extract() -> None:
    try:
        settings = _settings()
        filename = st.session_state.resume_filename
        suffix = filename.rsplit(".", 1)[-1].lower()
        if suffix not in {"png", "jpg", "jpeg"}:
            raise ValueError(_t("当前版本的 OpenAI 视觉识别按钮用于 PNG/JPG；扫描 PDF 请转换为图片后上传。", "Image extraction supports PNG/JPG. Convert scanned PDFs to images first."))
        with st.spinner(_t("正在识别图片简历…", "Extracting resume text…")):
            text = parse_resume_image(settings, data=st.session_state.resume_bytes, filename=filename)
        st.session_state.resume_text = text
        st.success(_t("识别完成，请检查并修正文字。", "Extraction complete. Please review and edit the text."))
        st.rerun()
    except Exception as exc:
        st.error(str(exc))


def _save_profile() -> None:
    try:
        mode = InterviewMode.SIMULATION if st.session_state.interview_mode_label == "模拟模式" else InterviewMode.TRAINING
        profile = CandidateProfile(
            resume_text=st.session_state.resume_text,
            resume_filename=st.session_state.resume_filename,
            company_name=st.session_state.company_name,
            role_name=st.session_state.role_name,
            job_description=st.session_state.job_description,
            mode=mode,
            language=st.session_state.ui_language,
        )
        st.session_state.profile = profile
        st.session_state.research = None
        st.session_state.realtime_secret = ""
        st.session_state.interview_session_id = uuid.uuid4().hex
        st.session_state.interview_voice = random.choice(("marin", "cedar", "coral", "sage", "verse", "alloy"))
        st.rerun()
    except Exception as exc:
        st.error(f"{_t('请检查输入', 'Please check your input')}: {exc}")


def _research_panel(profile: CandidateProfile) -> None:
    st.divider()
    subtitle = (
        _t("未填写 JD：将以公开面经作为岗位问题的主要参考，并结合简历调整难度。", "No job description supplied: public interview references and your resume will guide the questions.")
        if not profile.job_description.strip()
        else _t("结合岗位 JD 与公开面经提炼参考主题，所有结论保留来源链接。", "Use the job description and public references to identify interview topics.")
    )
    _section_header(_t("岗位面试情报", "Interview research"), subtitle)
    brief: ResearchBrief | None = st.session_state.research
    if brief is None:
        if st.button(_t("开始检索并整理参考资料", "Find and organize interview references"), type="primary"):
            try:
                with st.spinner(_t("正在检索公开面经并核对来源…", "Searching public interview references…")):
                    cache_key = hashlib.sha256(
                        f"{profile.company_name}\0{profile.role_name}\0{profile.job_description}\0{profile.language}".encode("utf-8")
                    ).hexdigest()
                    cached = st.session_state.research_cache.get(cache_key)
                    if cached is not None:
                        st.session_state.research = cached
                    else:
                        if st.session_state.firecrawl_search_runs >= 5:
                            raise RuntimeError(_t("当前会话已达到 5 次 Firecrawl 检索上限，请重新开始会话或稍后再试。", "This session has reached its limit of five Firecrawl searches."))
                        discovery = search_public_interview_experience(
                            api_key=_firecrawl_api_key(),
                            company=profile.company_name,
                            role=profile.role_name,
                        )
                        st.session_state.firecrawl_credits_used += discovery.credits_used
                        st.session_state.firecrawl_search_runs += 1
                        st.session_state.research = research_interview_experience(
                            _settings(),
                            company=profile.company_name,
                            role=profile.role_name,
                            job_description=profile.job_description,
                            discovered_sources=discovery.sources,
                            language=profile.language,
                        )
                        st.session_state.research_cache[cache_key] = st.session_state.research
                st.rerun()
            except Exception as exc:
                st.error(f"{_t('资料检索失败', 'Research failed')}: {exc}")
        return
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
    if brief.sources:
        with st.expander(f"{_t('参考来源', 'Sources')} ({len(brief.sources)})"):
            for source in brief.sources:
                st.markdown(f"- [{source.title}]({source.url}) · `{source.domain}`")
    else:
        st.warning(_t("未获得可验证的公开来源。系统仍可依据简历与 JD 进行面试，但不会把通用问题描述成该公司的真实流程。", "No verifiable sources found. The interview can still use your resume and job description; generic questions are not claimed to be the company’s actual process."))
    st.caption(brief.caveat)


def _bullet_box(column, title: str, items: list[str]) -> None:
    with column:
        st.markdown(f"**{title}**")
        if not items:
            st.caption(_t("暂无可靠信息", "No reliable information available"))
        for item in items[:8]:
            st.markdown(f"- {item}")


def _voice_panel(profile: CandidateProfile, research: ResearchBrief) -> None:
    st.divider()
    _section_header(_t("实时语音面试", "Live voice interview"), _t("自我介绍 → 简历深挖 → 行为问题 → 专业问题 → 候选人提问与结束", "Introduction → Resume → Behavioral → Technical → Your questions"))
    # The client secret expires after about 10 minutes, but that expiry only
    # limits creating a new WebRTC connection. Clearing it after the connection
    # is established would unmount the component and terminate an active
    # interview on the next transcript rerun.
    st.radio(
        _t("回答方式", "Answer mode"),
        ["自动语音", "手动完成回答"],
        format_func=lambda value: _t(value, {"自动语音": "Automatic", "手动完成回答": "Finish answer manually"}[value]),
        key="voice_input_mode",
        horizontal=True,
        disabled=bool(st.session_state.realtime_secret),
        help=_t("手动完成回答：面试官说完后自动开始聆听，说完后点击按钮提交。", "Manual mode starts listening after the interviewer speaks. Click Finish answer when ready."),
    )
    if not st.session_state.realtime_secret:
        st.info(_t("语音服务已由平台配置。点击下方按钮准备本次实时面试连接。", "Prepare a secure connection to start your voice interview."))
        if st.button(_t("初始化安全语音连接", "Initialize secure voice connection"), type="primary"):
            try:
                instructions = build_realtime_instructions(profile, research)
                session_settings = _settings().model_copy(
                    update={"voice": st.session_state.interview_voice or random.choice(("marin", "cedar", "coral", "sage", "verse", "alloy"))}
                )
                st.session_state.interview_voice = session_settings.voice
                with st.spinner(_t("正在准备语音面试…", "Preparing the voice interview…")):
                    credential = create_realtime_credential(
                        session_settings,
                        instructions=instructions,
                        push_to_talk=st.session_state.voice_input_mode == "手动完成回答",
                        language=profile.language,
                    )
                st.session_state.realtime_secret = credential.value
                st.session_state.realtime_model_for_secret = credential.model
                st.rerun()
            except Exception as exc:
                st.error(f"{_t('无法初始化语音会话', 'Could not initialize voice session')}: {exc}")
        return
    session_id = st.session_state.interview_session_id or uuid.uuid4().hex
    st.session_state.interview_session_id = session_id
    component_state = st.session_state.get(f"realtime_interview_{session_id}", {})
    saved_result = component_state.get("result") or {}
    result = realtime_voice_component(
        client_secret=st.session_state.realtime_secret,
        model=st.session_state.realtime_model_for_secret,
        language=profile.language,
        push_to_talk=st.session_state.voice_input_mode == "手动完成回答",
        initial_turns=list(saved_result.get("turns", []) or []),
        key=f"realtime_interview_{session_id}",
    )
    completed = _result_value(result, "result", None)
    if completed:
        _sync_component_record(profile, completed)
    st.caption(_t("连接建立后可持续完成整场面试；请勿刷新页面或切换导航。浏览器拒绝麦克风或网络阻止 WebRTC 时，连接会中断。音频默认不保存。", "Keep this page open during the interview. Microphone permission and a WebRTC connection are required. Audio is not saved by default."))


def _result_value(result, name: str, default=None):
    if isinstance(result, dict):
        return result.get(name, default)
    return getattr(result, name, default)


def _sync_component_record(profile: CandidateProfile, result) -> None:
    turns = list(_result_value(result, "turns", []) or [])
    if not turns:
        return
    session_id = st.session_state.interview_session_id
    record = {
        "id": session_id,
        "company": profile.company_name,
        "role": profile.role_name,
        "mode": profile.mode.value,
        "language": profile.language,
        "job_description": profile.job_description,
        "turns": turns,
        "ended_at": str(_result_value(result, "ended_at", "") or ""),
    }
    records = st.session_state.session_records
    position = next((index for index, item in enumerate(records) if item.get("id") == session_id), None)
    if position is None:
        records.append(record)
    else:
        records[position] = record


def _records_page() -> None:
    st.markdown(
        _t('<div class="hero"><div class="hero-badge">✦ 复盘中心</div><h1>面试记录</h1><p>查看完整实时转写、下载记录，并基于你的真实回答生成下一步改善建议。</p></div>', '<div class="hero"><div class="hero-badge">✦ REVIEW CENTER</div><h1>Interview records</h1><p>Review and download transcripts and generate personalized feedback.</p></div>'),
        unsafe_allow_html=True,
    )
    records = st.session_state.session_records
    session_id = st.session_state.interview_session_id
    component_state = st.session_state.get(f"realtime_interview_{session_id}", {}) if session_id else {}
    completed = component_state.get("result") or {}
    if completed.get("turns") and st.session_state.profile:
        _sync_component_record(st.session_state.profile, completed)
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
            for turn in record.get("turns", []):
                speaker = _t("你", "You") if turn.get("speaker") == "candidate" else _t("AI 面试官", "AI interviewer")
                st.markdown(f"**{speaker}**  {turn.get('text', '')}")
                if turn.get("feedback"):
                    st.success(turn["feedback"])
            transcript = "\n\n".join(
                f"{'Candidate' if t.get('speaker') == 'candidate' else 'AI Interviewer'}: {t.get('text','')}"
                for t in record.get("turns", [])
            )
            st.download_button(_t("下载文字记录", "Download transcript"), transcript, file_name="interview-transcript.md", mime="text/markdown", key=f"download-{index}")
            record_language = record.get("language", "zh")
            st.caption(_t("面试和报告语言：", "Interview and report language: ") + ("English" if record_language == "en" else "中文"))
            record_id = record.get("id", f"legacy-{index}")
            review = st.session_state.interview_reviews.get(record_id)
            if review is None and st.button(_t("生成改善建议", "Generate feedback"), key=f"review-{record_id}", type="primary"):
                try:
                    with st.spinner(_t("正在根据文字记录生成复盘…", "Generating feedback from the transcript…")):
                        st.session_state.interview_reviews[record_id] = generate_interview_review(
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
            if st.session_state.interview_reviews.get(record_id) is not None:
                review = st.session_state.interview_reviews[record_id]
                st.markdown(_t("### AI 改善建议", "### AI feedback"))
                st.write(review.summary)
                _, assessed_answers, total_answers = prepare_transcript(record.get("turns", []))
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


def _firecrawl_api_key() -> str:
    key = os.getenv("FIRECRAWL_API_KEY", "").strip() or st.session_state.firecrawl_secret_api_key.strip()
    if not key:
        raise ValueError(_t("平台尚未配置 Firecrawl。请由部署者在 Streamlit Secrets 中设置 FIRECRAWL_API_KEY。", "Firecrawl is not configured. Set FIRECRAWL_API_KEY in Streamlit Secrets."))
    return key


def _settings() -> OpenAIProductSettings:
    env = os.environ
    return OpenAIProductSettings(
        api_key=(
            env.get("OPENAI_API_KEY", "").strip()
            or st.session_state.openai_secret_api_key.strip()
        ),
        text_model=(
            env.get("OPENAI_TEXT_MODEL", "").strip()
            or st.session_state.openai_secret_text_model.strip()
            or "gpt-5.4-mini"
        ),
        realtime_model=(
            env.get("OPENAI_REALTIME_MODEL", "").strip()
            or st.session_state.openai_secret_realtime_model.strip()
            or "gpt-realtime"
        ),
        voice=(
            env.get("OPENAI_REALTIME_VOICE", "").strip()
            or st.session_state.openai_secret_voice.strip()
            or "marin"
        ),
        base_url="https://api.openai.com/v1",
    )


def _reset_preparation() -> None:
    st.session_state.profile = None
    st.session_state.research = None
    st.session_state.realtime_secret = ""
    st.session_state.realtime_model_for_secret = ""
    st.session_state.interview_voice = ""
    st.session_state.interview_session_id = ""


# Compatibility helpers kept for original state-machine regression tests.
def _load_uploaded_pdf(data: bytes) -> None:
    signature = hashlib.sha256(data).hexdigest()
    if signature == st.session_state.get("resume_signature", ""):
        return
    result = parse_pdf(data)
    st.session_state.resume_signature = signature
    st.session_state.resume_result = result
    if result.text:
        st.session_state.resume_text = result.text
        st.session_state.resume_draft = result.text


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
