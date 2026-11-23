"""Verify each outbound notice against the actual service payload with fake clients."""

import base64
from copy import deepcopy
import json
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

import app
from coach import firecrawl_service, openai_service
from tests.test_resume_lifecycle import EDITED, button, setup_page, upload
from tests.test_voice_review import TURNS, fake_review


from tests.support import resume_image_bytes
IMAGE = resume_image_bytes()
FILENAME = "private-fixture.png"
OCR_TEXT = "Private OCR resume text should not be used after removal. " * 3
COMPANY = "Sample Company"
ROLE = "Analyst"
JD = "Fixture job description"


@pytest.mark.parametrize("language", ["zh", "en"])
def test_preparation_notices_match_ocr_search_and_voice_requests(monkeypatch, language):
    sent = {}

    def respond(**payload):
        if isinstance(payload["input"], list):
            sent["ocr"] = payload
            return SimpleNamespace(output_text=OCR_TEXT)
        sent["summary"] = payload
        return SimpleNamespace(output_text=json.dumps({
            "summary": "Fixture interview research summary", "likely_topics": [], "reported_process": [],
            "preparation_tips": [], "reference_questions": [],
        }))

    def sign(**payload):
        sent["voice"] = payload
        return {"value": "temporary-fixture"}

    def search(key, payload, timeout):
        sent.setdefault("search", []).append(payload)
        return {"data": {"web": [
            {"title": "Public interview post", "url": "https://www.nowcoder.com/discuss/42",
             "description": "Public fixture snippet"}
        ]}}

    monkeypatch.setattr(app, "_firecrawl_api_key", lambda: "fixture")
    monkeypatch.setattr(firecrawl_service, "_post_search", search)
    monkeypatch.setattr(openai_service, "_client", lambda settings: SimpleNamespace(
        responses=SimpleNamespace(create=respond),
        realtime=SimpleNamespace(client_secrets=SimpleNamespace(create=sign)),
    ))
    page = setup_page(monkeypatch)
    if language == "en":
        page.radio(key="ui_language").set_value("en").run()
    upload(page, FILENAME, IMAGE, "image/png")
    assert sent == {}
    assert_notice(page, language, "图片识别会将当前简历图片发送给 OpenAI", "Image extraction sends the current resume image to OpenAI")
    click(page, language, "使用 OpenAI 识别图片简历", "Extract resume image using OpenAI")
    assert page.text_area(key="resume_text").value == OCR_TEXT.strip()
    assert list(sent) == ["ocr"]
    image = sent["ocr"]["input"][0]["content"][1]
    assert image == {"type": "input_image", "image_url": "data:image/png;base64," + base64.b64encode(IMAGE).decode(), "detail": "high"}
    assert FILENAME not in json.dumps(sent["ocr"])

    # Detach before the next submission and replace the OCR text with a new draft.
    page.get("file_uploader")[0].clear().run()
    assert page.text_area(key="resume_text").value == ""
    page.text_area(key="resume_text").set_value(EDITED)
    page.text_area(key="job_description").set_value(JD)
    page.text_input(key="company_name").set_value(COMPANY)
    page.text_input(key="role_name").set_value(ROLE)
    click(page, language, "确认面试资料", "Confirm interview details")
    assert list(sent) == ["ocr"]
    assert page.session_state["profile"].resume_filename == ""

    assert_notice(page, language, "Firecrawl 接收公司和岗位作为查询。", "Firecrawl receives the company and role as the search query.")
    click(page, language, "搜索公开面经", "Search public interview references")
    assert "summary" not in sent
    assert len(sent["search"]) == 4
    assert all(payload["query"] == '"Sample Company" "Analyst" (面经 OR 面试 OR 一面 OR 二面)' for payload in sent["search"])
    assert_notice(page, language, "OpenAI 接收公司、岗位、岗位 JD 和公开搜索结果", "OpenAI receives the company, role, job description, and public search results")
    click(page, language, "整理面经摘要", "Summarize interview references")
    assert len(sent["search"]) == 4
    summary = json.loads(sent["summary"]["input"].splitlines()[-1])
    assert set(summary) == {"company", "role", "job_description", "job_description_provided", "public_search_metadata"}
    assert (summary["company"], summary["role"], summary["job_description"]) == (COMPANY, ROLE, JD)
    assert summary["public_search_metadata"][0]["snippet"] == "Public fixture snippet"

    assert_notice(page, language, "初始化会将已确认的简历文字、公司、岗位、岗位 JD 和面经摘要发送给 OpenAI", "Initialization sends the confirmed resume text, company, role, job description, and research summary to OpenAI")
    assert_notice(page, language, "开始面试后才发送麦克风音频", "Microphone audio is sent after you start the interview")
    click(page, language, "初始化安全语音连接", "Initialize secure voice connection")
    instructions = sent["voice"]["session"]["instructions"]
    context = json.loads(instructions.split("<candidate_context_json>\n")[1].split("\n</candidate_context_json>")[0])
    assert set(context) == {"company", "role", "job_description", "resume", "public_research"}
    assert (context["company"], context["role"], context["job_description"]) == (COMPANY, ROLE, JD)
    assert context["resume"] == EDITED.strip()
    assert "Fixture interview research summary" in context["public_research"]
    assert sent["voice"]["session"]["audio"]["input"]["transcription"]["languages"] == [language]
    later = json.dumps({key: sent[key] for key in ("search", "summary", "voice")})
    for removed in (FILENAME, base64.b64encode(IMAGE).decode(), OCR_TEXT.strip()):
        assert removed not in later
    assert EDITED.strip() not in json.dumps([sent["search"], sent["summary"]])


@pytest.mark.parametrize("language", ["zh", "en"])
def test_feedback_notice_matches_payload_and_excludes_partial_transcript(monkeypatch, language):
    sent = []

    extra = [{"speaker": "candidate", "text": f"Extra complete answer {i}"} for i in range(3, 12)]
    review = fake_review()
    for i in range(3, 12):
        answer = deepcopy(review["answer_reviews"][0])
        answer["answer_id"] = f"A{i}"
        for dimension in answer["dimensions"]:
            dimension["evidence_quote"] = f"Extra complete answer {i}"
        review["answer_reviews"].append(answer)

    def respond(**payload):
        sent.append(payload)
        data = json.loads(payload["input"].splitlines()[-1])
        response = deepcopy(review)
        if payload["text"]["format"]["name"] == "interview_review":
            response["answer_reviews"] = [
                answer for answer in review["answer_reviews"] if answer["answer_id"] in data["score_answer_ids"]
            ]
            if "A1" not in data["score_answer_ids"]:
                response["improved_answer"] = None
        else:
            assert payload["text"]["format"]["name"] == "interview_review_synthesis"
            del response["answer_reviews"]
        return SimpleNamespace(output_text=json.dumps(response))

    monkeypatch.setattr(app, "_load_secret_defaults", lambda: None)
    monkeypatch.setattr(openai_service, "_client", lambda settings: SimpleNamespace(responses=SimpleNamespace(create=respond)))
    page = AppTest.from_string("import app\napp._init_state()\napp._records_page()")
    page.session_state["ui_language"] = language
    page.session_state["session_records"] = [{
        "id": "fixture", "company": COMPANY, "role": ROLE, "mode": "simulation",
        "language": language, "job_description": JD, "resume_filename": FILENAME, "resume_text": OCR_TEXT,
        "turns": [*TURNS, *extra, {"speaker": "candidate", "text": "Private incomplete utterance", "final": False}],
    }]
    page.run()
    assert_notice(page, language, "已完成的转写、公司、岗位、岗位 JD、练习模式及面试语言", "completed dialogue, company, role, job description, practice mode, and interview language")
    assert_notice(page, language, "只有实质回答参与评分", "Only substantive answers are scored")
    assert not sent
    click(page, language, "生成复盘", "Generate review")
    batches = []
    for request in sent:
        payload = json.loads(request["input"].splitlines()[-1])
        assert (payload["company"], payload["role"], payload["job_description"], payload["mode"], payload["language"]) == (
            COMPANY, ROLE, JD, "simulation", language,
        )
        assert ("Write all generated narrative fields" in request["input"]) == (language == "en")
        assert all(value not in request["input"] for value in (FILENAME, OCR_TEXT.strip(), "Private incomplete utterance"))
        if request["text"]["format"]["name"] == "interview_review":
            batches.append(payload)
    assert len(batches) > 1
    assert sent[-1]["text"]["format"]["name"] == "interview_review_synthesis"
    assert [turn["text"] for batch in batches for turn in batch["transcript"]] == [turn["text"] for turn in [*TURNS, *extra]]
    assert [answer_id for batch in batches for answer_id in batch["score_answer_ids"]] == [f"A{i}" for i in range(1, 12)]
    assert batches[-1]["transcript"][-1]["id"] == "A11"
    assert len(page.get("download_button")) == 2


def click(page, language, zh, en):
    button(page, zh if language == "zh" else en).click().run()
    assert not page.exception


def assert_notice(page, language, zh, en):
    text = zh if language == "zh" else en
    assert any(text in caption.value for caption in page.caption)
