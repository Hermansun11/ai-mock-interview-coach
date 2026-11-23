"""Product v2: multi-format input, dual modes, research safety, and prompts."""

from io import BytesIO

from docx import Document

from coach.firecrawl_service import _bounded_query, _safe_source
from coach.interview_prompt import build_realtime_instructions
from coach.openai_service import _extract_sources
from coach.product_models import CandidateProfile, InterviewMode, ResearchBrief
from coach.resume_parser import _normalize_pdf_text, parse_docx, parse_resume_upload


RESUME = (
    "Candidate Profile\n"
    "Built a customer analytics dashboard and reduced weekly reporting time by 40 percent.\n"
    "Led stakeholder interviews and explained tradeoffs to product and engineering partners."
)


def profile(mode: InterviewMode) -> CandidateProfile:
    return CandidateProfile(
        resume_text=RESUME,
        resume_filename="resume.docx",
        company_name="Example Technology",
        role_name="Data Analyst",
        job_description="Analyze product metrics, communicate insights, and partner with engineering teams.",
        mode=mode,
    )


def test_candidate_profile_allows_empty_job_description():
    candidate = CandidateProfile(
        resume_text=RESUME,
        company_name="Example Technology",
        role_name="Data Analyst",
        job_description="",
        mode=InterviewMode.SIMULATION,
    )

    assert candidate.job_description == ""
    prompt = build_realtime_instructions(candidate, ResearchBrief(
        company=candidate.company_name,
        role=candidate.role_name,
        summary="Public posts mention SQL cases.",
        reference_questions=["How do you validate a metric?"],
    ))
    assert "No job description was provided" in prompt
    assert "primary source for role-specific" in prompt


def test_docx_resume_extracts_paragraphs_and_tables():
    document = Document()
    document.add_heading("Candidate", 0)
    document.add_paragraph("Built a dashboard that reduced reporting time by 40 percent.")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Skills"
    table.cell(0, 1).text = "Python, SQL"
    stream = BytesIO()
    document.save(stream)

    result = parse_docx(stream.getvalue())

    assert result.error is None
    assert "reduced reporting time" in result.text
    assert "Skills | Python, SQL" in result.text


def test_upload_dispatches_images_to_vision_and_rejects_unknown_formats():
    from tests.support import resume_image_bytes
    image = parse_resume_upload(resume_image_bytes(), "resume.PNG")
    unknown = parse_resume_upload(b"content", "resume.doc")

    assert image.needs_vision is True
    assert image.error is None
    assert unknown.error is not None


def test_pdf_normalization_keeps_normal_word_boundary():
    assert _normalize_pdf_text("Built weekly\nsql reports.") == "Built weekly sql reports."


def test_simulation_and_training_prompts_have_distinct_feedback_rules():
    simulation = build_realtime_instructions(profile(InterviewMode.SIMULATION), None)
    training = build_realtime_instructions(profile(InterviewMode.TRAINING), ResearchBrief(
        company="Example Technology",
        role="Data Analyst",
        summary="Public posts mention analytics cases.",
        likely_topics=["SQL"],
        reference_questions=["How would you validate an activation metric?"],
    ))

    assert "Do not coach" in simulation
    assert "Coaching is delivered separately in writing" in training
    assert "Never speak scores, coaching, suggested improvements, or sample answers" in training
    for section in ("Self-introduction", "Resume deep dive", "Behavioral questions", "Professional questions"):
        assert section in simulation
        assert section in training
    assert "P&G Eight Questions" in training
    assert "MUST speak and write in Simplified Chinese" in training
    assert "Never switch to Arabic, Korean" in training
    assert "How would you validate an activation metric?" in training
    assert "at least two questions derived" in training


def test_research_sources_are_allowlisted_and_deduplicated():
    raw = {
        "output": [
            {
                "action": {
                    "sources": [
                        {"title": "Nowcoder post", "url": "https://www.nowcoder.com/discuss/1"},
                        {"title": "duplicate", "url": "https://www.nowcoder.com/discuss/1"},
                        {"title": "not allowed", "url": "https://example.com/interview"},
                        {"title": "XHS", "url": "https://www.xiaohongshu.com/explore/abc"},
                    ]
                }
            }
        ]
    }

    sources = _extract_sources(raw)

    assert {source.domain for source in sources} == {"nowcoder.com", "xiaohongshu.com"}
    assert len(sources) == 2


def test_selected_firecrawl_domains_exclude_xiaohongshu():
    from coach.firecrawl_service import ALLOWED_DOMAINS

    assert ALLOWED_DOMAINS == ("nowcoder.com", "blog.csdn.net", "juejin.cn", "cnblogs.com")
    assert "xiaohongshu.com" not in ALLOWED_DOMAINS


def test_firecrawl_discovery_accepts_only_expected_https_domain():
    accepted = _safe_source(
        {"title": "Public post", "url": "https://www.nowcoder.com/discuss/123", "description": "公开摘要"},
        expected_domain="nowcoder.com",
    )
    wrong_host = _safe_source(
        {"title": "Lookalike", "url": "https://nowcoder.com.evil.test/post"},
        expected_domain="nowcoder.com",
    )
    insecure = _safe_source(
        {"title": "HTTP", "url": "http://www.nowcoder.com/discuss/123"},
        expected_domain="nowcoder.com",
    )

    assert accepted is not None and accepted.domain == "nowcoder.com"
    assert wrong_host is None
    assert insecure is None


def test_firecrawl_query_is_bounded_and_role_specific():
    query = _bounded_query(" Example Technology ", " Data Analyst ")

    assert '"Example Technology"' in query
    assert '"Data Analyst"' in query
    assert "面经" in query


def test_english_prompt_locks_interview_to_english():
    candidate = profile(InterviewMode.SIMULATION).model_copy(update={"language": "en"})
    prompt = build_realtime_instructions(candidate, None)
    assert "MUST speak and write in English" in prompt
    assert "MUST speak and write in Simplified Chinese" not in prompt
    assert "Self-introduction" in prompt
