"""Offline coverage of discovery, summary retries and the no-research voice path."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import app
from coach import firecrawl_service, openai_service
from tests.test_resume_lifecycle import EDITED, button, confirm, setup_page


SUMMARY = {"summary": "Evidence-based fixture", "likely_topics": [], "reported_process": [],
           "preparation_tips": [], "reference_questions": []}


def prepared(monkeypatch, *, fail=(), empty=(), malformed=()):
    def search(key, payload, timeout):
        domain = payload["includeDomains"][0]
        if domain in fail:
            raise RuntimeError("private provider error")
        if domain in malformed:
            return {"data": {"web": None}}
        results = [] if domain in empty else [{"title": domain, "url": f"https://{domain}/post"}]
        return {"data": {"web": results}, "creditsUsed": 1}

    post_search = Mock(side_effect=search)
    responses = Mock(return_value=SimpleNamespace(output_text=json.dumps(SUMMARY)))
    sign = Mock(return_value={"value": "offline-fixture"})
    monkeypatch.setattr(app, "_firecrawl_api_key", lambda: "fake")
    monkeypatch.setattr(firecrawl_service, "_post_search", post_search)
    monkeypatch.setattr(openai_service, "_client", lambda settings: SimpleNamespace(
        responses=SimpleNamespace(create=responses),
        realtime=SimpleNamespace(client_secrets=SimpleNamespace(create=sign)),
    ))
    page = setup_page(monkeypatch)
    page.text_area(key="resume_text").set_value(EDITED)
    page.text_area(key="job_description").set_value("SQL experience")
    confirm(page)
    return page, post_search, responses, sign


def test_summary_retries_keep_discovery_and_never_repeat_search(monkeypatch):
    page, search, summary, _ = prepared(monkeypatch)
    button(page, "搜索公开面经").click().run()
    assert (search.call_count, summary.call_count) == (4, 0)
    summary.side_effect = [
        RuntimeError("provider error"),
        SimpleNamespace(output_text="{malformed"),
        SimpleNamespace(output_text=json.dumps(SUMMARY)),
    ]
    for _ in range(3):
        button(page, "整理面经摘要").click().run()
        assert not page.exception
        assert search.call_count == 4
    assert summary.call_count == 3
    assert page.session_state["research"].summary == "Evidence-based fixture"
    assert page.session_state["firecrawl_search_runs"] == 1


def test_explicit_refresh_failure_keeps_previous_sources_and_summary(monkeypatch):
    page, search, summary, _ = prepared(monkeypatch)
    button(page, "搜索公开面经").click().run()
    button(page, "整理面经摘要").click().run()
    original = page.session_state["research"]
    search.side_effect = RuntimeError("offline search failure")
    button(page, "刷新搜索结果").click().run()
    assert not page.exception
    assert page.session_state["research"] == original
    assert (search.call_count, summary.call_count) == (8, 1)
    assert any("仍可使用上一次的搜索结果" in notice.value for notice in page.warning)


def test_skip_uses_confirmed_resume_and_jd_without_search_or_summary(monkeypatch):
    page, search, summary, sign = prepared(monkeypatch)
    button(page, "跳过面经").click().run()
    button(page, "初始化安全语音连接").click().run()
    assert not page.exception
    assert search.call_count == summary.call_count == 0
    assert sign.call_count == 1
    instructions = sign.call_args.kwargs["session"]["instructions"]
    data = json.loads(instructions.split("<candidate_context_json>\n")[1].split("\n</candidate_context_json>")[0])
    assert data["resume"] == EDITED.strip()
    assert data["job_description"] == "SQL experience"
    assert data["public_research"] == "No public interview-experience research was available."
    assert "Do not infer a company-specific hiring process" in instructions


@pytest.mark.parametrize(("outcome", "expected", "cached"), [
    ("empty", "所有站点搜索完成，未找到可用公开面经", True),
    ("partial-empty", "其余站点未找到可用结果", False),
    ("failed", "全部站点搜索失败", False),
    ("malformed", "全部站点搜索失败", False),
])
def test_empty_partial_and_failed_searches_keep_distinct_ui(monkeypatch, outcome, expected, cached):
    domains = firecrawl_service.ALLOWED_DOMAINS
    page, search, summary, sign = prepared(
        monkeypatch,
        empty=domains if outcome == "empty" else domains[:1] if outcome == "partial-empty" else (),
        fail=domains if outcome == "failed" else domains[1:] if outcome == "partial-empty" else (),
        malformed=domains if outcome == "malformed" else (),
    )
    button(page, "搜索公开面经").click().run()
    notices = [element.value for element in [*page.error, *page.warning, *page.info]]
    assert any(expected in notice for notice in notices)
    assert all("private provider error" not in notice for notice in notices)
    assert not any(widget.label == "整理面经摘要" for widget in page.button)
    assert any(widget.label == "重新搜索公开面经" for widget in page.button) is not cached
    assert bool(page.session_state["research_discovery_cache"]) is cached
    assert (search.call_count, summary.call_count) == (4, 0)
    button(page, "跳过面经").click().run()
    button(page, "初始化安全语音连接").click().run()
    assert sign.call_count == 1
    assert (search.call_count, summary.call_count) == (4, 0)


def test_partial_with_sources_can_summarize_and_reports_failed_sites(monkeypatch):
    failed = firecrawl_service.ALLOWED_DOMAINS[-1]
    page, search, summary, _ = prepared(monkeypatch, malformed=(failed,))
    button(page, "搜索公开面经").click().run()
    assert any(failed in notice.value and "部分站点搜索失败" in notice.value for notice in page.warning)
    button(page, "整理面经摘要").click().run()
    assert search.call_count == 4 and summary.call_count == 1
    assert page.session_state["research"].summary == SUMMARY["summary"]
    assert all(source.domain != failed for source in page.session_state["research"].sources)
    assert any(failed in notice.value for notice in page.warning)


def test_session_caches_search_by_query_and_summary_by_jd_and_language(monkeypatch):
    page, search, summary, _ = prepared(monkeypatch)
    button(page, "搜索公开面经").click().run()
    button(page, "整理面经摘要").click().run()

    def prepare_again(jd, company="Sample Company"):
        button(page, "重新填写面试资料").click().run()
        page.text_area(key="resume_text").set_value(EDITED)
        page.text_area(key="job_description").set_value(jd)
        page.text_input(key="company_name").set_value(company)
        page.text_input(key="role_name").set_value("Analyst")
        button(page, "确认面试资料").click().run()

    prepare_again("SQL experience")
    assert page.session_state["research"].summary == SUMMARY["summary"]
    assert (search.call_count, summary.call_count) == (4, 1)
    prepare_again("New JD", company="sample   company")
    assert not any(widget.label == "搜索公开面经" for widget in page.button)
    button(page, "整理面经摘要").click().run()
    assert (search.call_count, summary.call_count) == (4, 2)
    assert json.loads(summary.call_args.kwargs["input"].splitlines()[-1])["job_description"] == "New JD"

    page.radio(key="ui_language").set_value("en").run()
    assert not any(widget.label == "Search public interview references" for widget in page.button)
    button(page, "Summarize interview references").click().run()
    assert (search.call_count, summary.call_count) == (4, 3)
    assert "Write all summaries and reference questions in English" in summary.call_args.kwargs["input"]
    page.radio(key="ui_language").set_value("zh").run()
    assert page.session_state["research"].summary == SUMMARY["summary"]
    assert (search.call_count, summary.call_count) == (4, 3)


def test_negative_cache_expires_and_a_successful_retry_clears_old_failure(monkeypatch):
    tick = [100.0]
    monkeypatch.setattr(app, "time", SimpleNamespace(monotonic=lambda: tick[0]))
    page, search, summary, _ = prepared(monkeypatch, fail=firecrawl_service.ALLOWED_DOMAINS)
    button(page, "搜索公开面经").click().run()
    search.side_effect = None
    search.return_value = {"data": {"web": []}}
    button(page, "重新搜索公开面经").click().run()
    page.run()
    assert search.call_count == 8 and summary.call_count == 0
    assert page.session_state["research_last_failure"] is None
    assert not any(widget.label == "搜索公开面经" for widget in page.button)

    tick[0] += app.EMPTY_DISCOVERY_TTL
    page.run()
    assert not page.session_state["research_discovery_cache"]
    assert any(widget.label == "搜索公开面经" for widget in page.button)
    assert (search.call_count, summary.call_count) == (8, 0)


def test_missing_key_and_search_cap_keep_skip_available(monkeypatch):
    page, search, summary, sign = prepared(monkeypatch)

    def no_key():
        raise ValueError("No Firecrawl key")

    monkeypatch.setattr(app, "_firecrawl_api_key", no_key)
    button(page, "搜索公开面经").click().run()
    assert any("面经搜索暂未启用" in error.value and "跳过面经" in error.value for error in page.error)
    assert not any("No Firecrawl key" in error.value for error in page.error)
    assert page.session_state["firecrawl_search_runs"] == 0
    page.session_state["firecrawl_search_runs"] = app.MAX_RESEARCH_SEARCHES
    button(page, "搜索公开面经").click().run()
    assert any("搜索上限" in error.value for error in page.error)
    button(page, "跳过面经").click().run()
    button(page, "初始化安全语音连接").click().run()
    assert (search.call_count, summary.call_count, sign.call_count) == (0, 0, 1)


def test_late_summary_cannot_replace_another_profile(monkeypatch):
    page, search, summary, _ = prepared(monkeypatch)
    button(page, "搜索公开面经").click().run()

    def complete_old_summary(**kwargs):
        state = app.st.session_state
        state.profile = state.profile.model_copy(update={"role_name": "Engineer"})
        return SimpleNamespace(output_text=json.dumps(SUMMARY))

    summary.side_effect = complete_old_summary
    button(page, "整理面经摘要").click().run()
    assert page.session_state["profile"].role_name == "Engineer"
    assert page.session_state["research"] is None
    assert len(page.session_state["research_summary_cache"]) == 1
    page.run()
    assert any(widget.label == "搜索公开面经" for widget in page.button)
    assert search.call_count == 4


def test_actions_already_in_flight_do_not_send_duplicate_requests(monkeypatch):
    monkeypatch.setenv("OPENAI_TEXT_MODEL", "fixture-model")
    page, search, summary, _ = prepared(monkeypatch)
    inflight = page.session_state["research_inflight"]
    inflight["search"] = object()
    button(page, "搜索公开面经").click().run()
    assert search.call_count == 0 and page.session_state["firecrawl_search_runs"] == 0
    assert any("搜索正在进行" in notice.value for notice in page.info)

    del inflight["search"]
    button(page, "搜索公开面经").click().run()
    assert search.call_count == 4 and not inflight
    discovery = next(iter(page.session_state["research_discovery_cache"].values()))[0]
    profile = page.session_state["profile"]
    key = app._summary_cache_key(profile, discovery.sources, "fixture-model")
    inflight["summary", key] = object()
    button(page, "整理面经摘要").click().run()
    assert summary.call_count == 0
    assert any("正在整理" in notice.value for notice in page.info)

    del inflight["summary", key]
    button(page, "整理面经摘要").click().run()
    assert (search.call_count, summary.call_count) == (4, 1)
    assert not inflight


def test_summary_cache_key_changes_with_evidence_model_and_prompt_version(monkeypatch):
    page, _, _, _ = prepared(monkeypatch)
    button(page, "搜索公开面经").click().run()
    discovery = next(iter(page.session_state["research_discovery_cache"].values()))[0]
    profile = page.session_state["profile"]
    key = app._summary_cache_key(profile, discovery.sources, "model-one")
    updated = [discovery.sources[0].model_copy(update={"snippet": "Different evidence"}), *discovery.sources[1:]]
    assert app._summary_cache_key(profile, updated, "model-one") != key
    assert app._summary_cache_key(profile, discovery.sources, "model-two") != key
    monkeypatch.setattr(app, "RESEARCH_SUMMARY_PROMPT_VERSION", app.RESEARCH_SUMMARY_PROMPT_VERSION + 1)
    assert app._summary_cache_key(profile, discovery.sources, "model-one") != key


def test_model_change_requires_matching_summary_until_voice_is_initialized(monkeypatch):
    monkeypatch.setenv("OPENAI_TEXT_MODEL", "model-a")
    page, search, summary, sign = prepared(monkeypatch)
    button(page, "搜索公开面经").click().run()
    button(page, "整理面经摘要").click().run()
    assert summary.call_args.kwargs["model"] == "model-a"

    monkeypatch.setenv("OPENAI_TEXT_MODEL", "model-b")
    page.run()
    assert page.session_state["research"] is None
    assert not any(widget.label == "初始化安全语音连接" for widget in page.button)
    button(page, "整理面经摘要").click().run()
    assert summary.call_args.kwargs["model"] == "model-b"
    assert (search.call_count, summary.call_count) == (4, 2)

    button(page, "初始化安全语音连接").click().run()
    monkeypatch.setenv("OPENAI_TEXT_MODEL", "model-c")
    page.run()
    assert page.session_state["research"].summary == SUMMARY["summary"]
    assert (search.call_count, summary.call_count, sign.call_count) == (4, 2, 1)


def test_inflight_summary_from_previous_model_is_not_adopted(monkeypatch):
    monkeypatch.setenv("OPENAI_TEXT_MODEL", "model-a")
    page, search, summary, _ = prepared(monkeypatch)
    button(page, "搜索公开面经").click().run()

    def complete_model_a(**kwargs):
        assert kwargs["model"] == "model-a"
        monkeypatch.setenv("OPENAI_TEXT_MODEL", "model-b")
        return SimpleNamespace(output_text=json.dumps(SUMMARY))

    summary.side_effect = complete_model_a
    button(page, "整理面经摘要").click().run()
    assert page.session_state["research"] is None
    assert len(page.session_state["research_summary_cache"]) == 1
    assert button(page, "整理面经摘要")
    assert (search.call_count, summary.call_count) == (4, 1)
