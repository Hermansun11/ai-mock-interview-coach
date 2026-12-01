"""Offline browser regression using a real Streamlit page.

Run with a Python environment that has Playwright and Chromium installed:
  python tests/voice_recovery_browser.py --app-python .venv/bin/python
"""

import argparse
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
from urllib.error import URLError
from urllib.request import urlopen


REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
REVIEW_SUMMARY = "Fixture feedback for the restored simulation."


def render_fixture():
    import streamlit as st

    import app
    from tests.product_ui_browser import FIXTURES, showcase_review

    showcase = FIXTURES.get(st.query_params.get("showcase"))
    original = app.realtime_voice_component
    def issue(settings, **kwargs):
        number = st.session_state.get("fixture_issues", 0) + 1
        st.session_state.fixture_issues = number
        st.session_state.fixture_voice = settings.voice
        expired = st.query_params.get("credential") == "expired" and number == 1
        return SimpleNamespace(value=f"offline-token-{number}", model="offline-model",
                               expires_at=int(time.time()) + (-2 if expired else 120))

    app.create_realtime_credential = issue
    from coach import openai_service
    from coach.firecrawl_service import ALLOWED_DOMAINS, FirecrawlDiscovery
    from coach.product_models import REVIEW_DIMENSIONS, ResearchBrief, ResearchSource
    from tests.test_voice_review import fake_review, fake_session_review_response, long_review_turns

    long_review = st.query_params.get("review") == "long"
    if long_review and not st.session_state.get("fixture_long_loaded"):
        app._init_state()
        st.session_state.fixture_long_loaded = True
        st.session_state.session_records = [{
            "id": "fixture-long", "company": "Fixture Company", "role": "Engineer", "mode": "simulation",
            "language": "zh", "turns": long_review_turns(), "target_minutes": 40, "duration_seconds": 2410,
        }]
        st.session_state.page = "记录"

    def search(**kwargs):
        st.session_state.fixture_searches = st.session_state.get("fixture_searches", 0) + 1
        source = ResearchSource(title="Fixture result", url="https://www.nowcoder.com/discuss/1", domain="nowcoder.com")
        return FirecrawlDiscovery([source], 1, list(ALLOWED_DOMAINS), [], [])

    def summarize(settings, *, company, role, discovered_sources, **kwargs):
        st.session_state.fixture_summaries = st.session_state.get("fixture_summaries", 0) + 1
        return ResearchBrief(company=company, role=role, summary="Fixture research summary", sources=discovered_sources)

    app.search_public_interview_experience = search
    app.research_interview_experience = summarize
    def review(**kwargs):
        st.session_state.fixture_review_calls = st.session_state.get("fixture_review_calls", 0) + 1
        if long_review:
            return fake_session_review_response(**kwargs)
        transcript = json.loads(kwargs["input"].splitlines()[-1])["transcript"]
        if showcase:
            assert [turn["text"] for turn in transcript if turn["speaker"] == "candidate"] == [showcase["answer"]]
            return SimpleNamespace(output_text=json.dumps(showcase_review(showcase, REVIEW_DIMENSIONS)))
        assert [turn["text"] for turn in transcript if turn["speaker"] == "candidate"] == ["Simulation answer"]
        result = fake_review()
        result["summary"] = REVIEW_SUMMARY
        result["answer_reviews"] = result["answer_reviews"][:1]
        for dimension in result["answer_reviews"][0]["dimensions"]:
            if dimension["score"] is not None:
                dimension["evidence_quote"] = "Simulation answer"
        return SimpleNamespace(output_text=json.dumps(result))

    openai_service._client = lambda settings: SimpleNamespace(responses=SimpleNamespace(create=review))
    mounted = bool(showcase) or st.sidebar.checkbox('Mount test component', value=True)
    hold_ack = not showcase and st.sidebar.checkbox('Drop confirmation')
    def component(**kwargs):
        if mounted:
            if hold_ack and 'acknowledgement' in kwargs:
                kwargs['acknowledgement'] = None
            return original(**kwargs)
        return None
    app.realtime_voice_component = component
    try:
        if showcase:
            st.info("Offline product walkthrough · synthetic resume, simulated voice events and preset feedback. No microphone or model service is used.")
        app.main()
        if showcase:
            return
        st.sidebar.write(f'Review calls: {st.session_state.get("fixture_review_calls", 0)}')
        st.sidebar.write(f'Saved count: {len(st.session_state.session_records)}')
        st.sidebar.write(f'Secrets voice: {st.session_state.openai_secret_voice}')
        st.sidebar.write(f'Credential voice: {st.session_state.get("fixture_voice", "")}')
        st.sidebar.write(f'Credential issues: {st.session_state.get("fixture_issues", 0)}')
        st.sidebar.write(f'Searches: {st.session_state.get("fixture_searches", 0)}')
        st.sidebar.write(f'Summaries: {st.session_state.get("fixture_summaries", 0)}')
        st.sidebar.write(f'Interview identifier: {st.session_state.interview_session_id}')
        widget = st.session_state.get(f"realtime_interview_{st.session_state.interview_session_id}") or {}
        result = widget.get("result") or {}
        st.sidebar.write(f'Delivery: {result.get("delivery", 0)}')
        for record in st.session_state.session_records:
            st.sidebar.write(f'Saved turns: {len(record["turns"])}')
    finally:
        app.realtime_voice_component = original


FAKE = r"""
const NativeSocket = window.WebSocket;
const sockets = [];
let failNext = false;
let replayFailure = () => {};
class OfflineRealtime {
  static OPEN = 1;
  constructor() {
    sockets.push(this); this.readyState = 1; this.bufferedAmount = 0; this.sent = [];
    const reject = failNext; failNext = false;
    queueMicrotask(() => {
      if (reject) {
        const error = this.onerror, close = this.onclose;
        replayFailure = () => { error?.({type:'error'}); close?.({code:1006}); };
        replayFailure();
      } else this.emit('session.created');
    });
  }
  emit(type, fields = {}) { this.onmessage?.({data:JSON.stringify({type,...fields})}); }
  send(value) { this.sent.push(JSON.parse(value)); }
  close() { this.readyState = 3; }
  drop() { this.readyState = 3; this.onclose?.(); }
}
window.WebSocket = class extends NativeSocket {
  constructor(url, protocols) {
    if (String(url).startsWith('wss://api.openai.com/')) return new OfflineRealtime();
    super(url, protocols);
  }
};
window.voiceFixture = {
  emit: (type, fields) => sockets.at(-1).emit(type, fields),
  create: id => {
    const socket = sockets.at(-1);
    const request = socket.sent.findLast(event => event.response?.metadata?.interview_reply);
    socket.emit('response.created', {response:{id,metadata:request.response.metadata}});
  },
  drop: () => sockets.at(-1).drop(),
  connections: () => sockets.length,
  requests: () => sockets.at(-1).sent,
  connected: () => sockets.at(-1)?.readyState === 1,
  speak: () => {
    for (let i = 0; i < 3; i++) fixtureWorklet.port.onmessage?.({data:{
      type:'pcm',captureId:fixtureWorklet.captureId,pcm:new Int16Array(960).fill(800),
    }});
  },
  failNext: () => { failNext = true; },
  replayFailure: () => replayFailure(),
  expireClock: () => {
    const current = Date.now();
    Date.now = () => current + 600000;
  },
};
const track = {enabled:false, stop() {}};
navigator.mediaDevices.getUserMedia = async () => ({getTracks:()=>[track], getAudioTracks:()=>[track]});
window.AudioContext = class {
  constructor() { this.audioWorklet = {addModule: async () => {}}; this.currentTime = 0; }
  async resume() {} async close() {}
  createMediaStreamSource() { return {connect() {},disconnect() {}}; }
  createBuffer(channels, length, rate) {
    return {duration:length/rate, getChannelData:() => new Float32Array(length)};
  }
  createBufferSource() {
    return {connect() {}, disconnect() {}, stop() {},
      start() {
        window.fixtureAudioStarts++;
        if (window.fixtureHoldPlayback) window.fixtureFinishPlayback = () => this.onended?.();
        else queueMicrotask(() => this.onended?.());
      }};
  }
};
window.fixtureAudioStarts = 0;
let fixtureWorklet;
window.AudioWorkletNode = class {
  constructor() { fixtureWorklet = this; }
  port = {close() {}, postMessage: value => {
    if (value.type === 'start') this.captureId = value.captureId;
    if (value.type === 'flush') queueMicrotask(() => this.port.onmessage?.({data:{type:'flushed',captureId:value.captureId}}));
  }};
  connect() {} disconnect() {}
};
"""

def greet(page, transcript):
    from playwright.sync_api import expect

    page.evaluate("""text => {
      voiceFixture.create('greeting');
      voiceFixture.emit('response.output_audio.delta',{response_id:'greeting',delta:'AAAAAA=='});
      voiceFixture.emit('response.output_audio_transcript.done',{response_id:'greeting',item_id:'q',transcript:text});
      voiceFixture.emit('response.done',{response:{id:'greeting',status:'completed'}});
    }""", transcript)
    expect(page.get_by_text('正在聆听', exact=True)).to_be_visible()


def prepare(page, url, hold=False, start=True, manual=False, duration=None):
    from playwright.sync_api import expect

    page.goto(url)
    if hold:
        page.get_by_text('Drop confirmation',exact=True).click()
    for label, value in [('简历文字预览（可编辑）','Example skills and project work. ' * 5),('公司名称','Fixture Company'),('准备面试的岗位','Analyst')]:
        field = page.get_by_label(label, exact=True)
        field.fill(value)
        field.press('Tab')
    page.get_by_role('button',name='确认面试资料').click()
    page.get_by_role('button',name='跳过面经').click()
    if duration is not None:
        expect(page.get_by_role("radio", name="20 分钟", exact=True)).to_be_checked()
        for minutes in (10, 20, 30, 40):
            expect(page.get_by_role("radio", name=f"{minutes} 分钟", exact=True)).to_have_count(1)
        page.get_by_text(f"{duration} 分钟", exact=True).click()
        expect(page.get_by_role("radio", name=f"{duration} 分钟", exact=True)).to_be_checked()
    if manual:
        page.get_by_text("手动完成回答", exact=True).first.click()
    page.get_by_role('button',name='初始化安全语音连接').click()
    expect(page.get_by_text('Secrets voice: sage', exact=True)).to_be_visible()
    expect(page.get_by_text('Credential voice: echo', exact=True)).to_be_visible()
    if not start:
        return
    page.get_by_role('button',name='开始面试',exact=True).click()
    expect(page.get_by_text('实时面试进行中',exact=True)).to_be_visible()
    greet(page, 'Test question')
    page.evaluate("""() => {
      voiceFixture.emit('input_audio_buffer.committed',{item_id:'a'});
      voiceFixture.emit('conversation.item.input_audio_transcription.completed',{item_id:'a',transcript:'Test answer'});
      voiceFixture.emit('conversation.item.input_audio_transcription.completed',{item_id:'a',transcript:'Duplicated answer'});
    }""")

def records(page):
    from playwright.sync_api import expect

    expect(page.get_by_text('Saved count: 1',exact=True)).to_be_visible(timeout=5000)
    expect(page.get_by_text('Saved turns: 2',exact=True)).to_be_visible()
    page.get_by_text('记录',exact=True).click()
    expect(page.get_by_role('heading',name='面试记录')).to_be_visible()
    detail = page.get_by_test_id("stExpanderDetails")
    expect(detail.get_by_text('Test answer',exact=False)).to_be_visible()
    expect(detail.get_by_text('Duplicated answer',exact=False)).to_have_count(0)


def check_practice_and_restore(browser, url):
    from playwright.sync_api import expect

    context = browser.new_context()
    context.add_init_script(FAKE)
    context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(url + "/") else route.abort())
    page = context.new_page()
    page.goto(url)
    page.locator("input[type=file]").set_input_files(REPO / "samples/data_analyst_resume.pdf")
    expect(page.get_by_label("简历文字预览（可编辑）")).to_have_value(re.compile("Candidate sample, Data Analyst"))
    for label, value in (("公司名称", "Fixture Company"), ("准备面试的岗位", "Analyst"), ("岗位 JD（选填）", "SQL and dashboards")):
        field = page.get_by_label(label, exact=True)
        field.fill(value)
        field.press("Tab")
    mode = page.get_by_role("radio", name="训练模式")
    expect(mode).to_have_count(0)
    page.get_by_role("button", name="确认面试资料").click()
    expect(mode).to_have_count(0)
    page.get_by_role("button", name="搜索公开面经").click()
    page.get_by_role("button", name="整理面经摘要").click()
    expect(page.get_by_text("Fixture research summary", exact=True)).to_be_visible()
    page.get_by_text("训练模式", exact=True).first.click()
    page.get_by_role("button", name="初始化安全语音连接").click()
    page.get_by_role("button", name="开始面试", exact=True).click()
    expect(page.get_by_text("实时面试进行中", exact=True)).to_be_visible()
    expect(mode).to_have_count(0)
    expect(page.get_by_text("训练模式 / 自动语音", exact=True)).to_be_visible()
    expect(page.get_by_role("radio", name="记录")).to_be_disabled()
    greet(page, 'How did you use SQL?')
    page.evaluate("""() => {
      const emit = voiceFixture.emit;
      emit('input_audio_buffer.committed', {item_id:'a'});
      emit('conversation.item.input_audio_transcription.completed', {item_id:'a',transcript:'I built dashboards.'});
      emit('conversation.item.input_audio_transcription.completed', {item_id:'a',transcript:'Duplicate.'});
    }""")
    feedback = page.evaluate("voiceFixture.requests().filter(e => e.response?.conversation === 'none')")
    assert len(feedback) == 1
    assert feedback[0]["response"]["output_modalities"] == ["text"]
    page.evaluate("""metadata => {
      const emit = voiceFixture.emit;
      voiceFixture.create('next-question');
      emit('response.created', {response:{id:'coaching',metadata}});
      emit('response.output_audio.delta', {response_id:'coaching',delta:'AAAAAA=='});
      emit('response.output_text.done', {response_id:'coaching',text:'请量化看板节省的时间。'});
      emit('response.done', {response:{id:'coaching',metadata,status:'completed'}});
      emit('response.output_audio.delta', {response_id:'coaching',delta:'AAAAAA=='});
      emit('response.output_audio.delta', {response_id:'next-question',delta:'AAAAAA=='});
      emit('response.done', {response:{id:'next-question',status:'completed'}});
    }""", feedback[0]["response"]["metadata"])
    expect(page.locator(".caption.feedback")).to_contain_text("请量化看板节省的时间。")
    assert page.evaluate("fixtureAudioStarts") == 2
    confirm_end(page)
    expect(page.get_by_text("训练已结束", exact=True)).to_be_visible()
    expect(page.get_by_text("Saved count: 0", exact=True)).to_be_visible()
    expect(mode).to_be_enabled()
    expect(mode).to_be_checked()
    page.get_by_text("模拟模式", exact=True).first.click()
    expect(page.get_by_text("Fixture research summary", exact=True)).to_be_visible()
    expect(page.get_by_text("Searches: 1", exact=True)).to_be_visible()
    expect(page.get_by_text("Summaries: 1", exact=True)).to_be_visible()
    page.get_by_role("button", name="初始化安全语音连接").click()
    page.get_by_role("button", name="开始面试", exact=True).click()
    expect(page.get_by_text("实时面试进行中", exact=True)).to_be_visible()
    greet(page, 'Simulation question')
    page.evaluate("""() => {
      voiceFixture.emit('input_audio_buffer.committed',{item_id:'a'});
      voiceFixture.emit('conversation.item.input_audio_transcription.completed',{item_id:'a',transcript:'Simulation answer'});
    }""")
    assert not page.evaluate("voiceFixture.requests().some(e => e.response?.conversation === 'none')")
    confirm_end(page)
    expect(page.get_by_text("转写已保存", exact=True)).to_be_visible()
    persisted = page.evaluate("""() => Object.entries(localStorage)
      .filter(([key]) => key.startsWith('mockmate.workspace.')).map(([, value]) => value).join(' ')""")
    for forbidden in ("data_analyst_resume.pdf", "offline-token-", "offline-openai", "请量化看板节省的时间。", "I built dashboards."):
        assert forbidden not in persisted
    assert "Simulation answer" in persisted
    page.reload()
    expect(page.get_by_text("Fixture research summary", exact=True)).to_be_visible()
    expect(page.get_by_text("Searches: 0", exact=True)).to_be_visible()
    expect(page.get_by_text("Summaries: 0", exact=True)).to_be_visible()
    expect(page.get_by_text("Saved count: 1", exact=True)).to_be_visible()
    page.get_by_text("记录", exact=True).click()
    expect(page.get_by_text("Simulation answer", exact=False)).to_be_visible()
    page.evaluate("""() => {
      window.fixtureBlockReviewStorage = true;
      const write = Storage.prototype.setItem;
      Storage.prototype.setItem = function(key, value) {
        if (window.fixtureBlockReviewStorage && key.startsWith('mockmate.workspace.v1.review.'))
          throw new DOMException('fixture', 'QuotaExceededError');
        write.call(this, key, value);
      };
    }""")
    page.get_by_role("button", name="生成复盘").click()
    expect(page.get_by_text(REVIEW_SUMMARY, exact=True)).to_be_visible()
    expect(page.get_by_text("复盘暂存在当前会话。可重试保存或下载报告。", exact=True)).to_be_visible()
    expect(page.get_by_text("Review calls: 1", exact=True)).to_be_visible()
    page.evaluate("window.fixtureBlockReviewStorage = false")
    page.get_by_role("button", name="重试保存复盘").click()
    expect(page.get_by_text("复盘已保存到此浏览器", exact=True)).to_be_visible()
    expect(page.get_by_text("Review calls: 1", exact=True)).to_be_visible()
    assert page.evaluate("Object.keys(localStorage).filter(key => key.startsWith('mockmate.workspace.v1.review.')).length") == 1
    assert "offline-openai" not in page.evaluate("JSON.stringify(localStorage)")
    page.get_by_text("AI 面试", exact=True).click()
    page.get_by_role("button", name="编辑面试资料").click()
    expect(page.get_by_label("简历文字预览（可编辑）")).to_have_value(re.compile("Candidate sample, Data Analyst"))
    expect(page.get_by_label("公司名称")).to_have_value("Fixture Company")
    expect(page.get_by_label("准备面试的岗位")).to_have_value("Analyst")
    expect(page.get_by_label("岗位 JD（选填）")).to_have_value("SQL and dashboards")
    assert not page.locator("input[type=file]").evaluate("(input) => input.files.length")
    expect(page.get_by_text("data_analyst_resume.pdf", exact=False)).to_have_count(0)
    page.get_by_role("button", name="确认面试资料").click()
    expect(page.get_by_text("Fixture research summary", exact=True)).to_be_visible()
    page.get_by_text("训练模式", exact=True).first.click()
    expect(page.get_by_role("radio", name="训练模式")).to_be_checked()
    other = context.new_page()
    other.goto(url)
    expect(other.get_by_text("Fixture research summary", exact=True)).to_be_visible()
    expect(other.get_by_text("Saved count: 1", exact=True)).to_be_visible()
    other.get_by_text("记录", exact=True).click()
    other.get_by_role("button", name="查看 AI 复盘").click()
    expect(other.get_by_text(REVIEW_SUMMARY, exact=True)).to_be_visible()
    expect(other.get_by_text("复盘已保存到此浏览器", exact=True)).to_be_visible()
    expect(other.get_by_text("Review calls: 0", exact=True)).to_be_visible()
    print("PASS practice-and-restore: preparation order, text-only coaching, mode switch, durable simulation record and no PDF", flush=True)
    print("PASS local review: write failure, retry, reopening the same report without model requests", flush=True)
    context.close()


def check_storage_write_failure(browser, url):
    from playwright.sync_api import expect

    page = browser.new_page()
    page.add_init_script(FAKE + """
      window.fixtureBlockStorage = true;
      const setItem = Storage.prototype.setItem;
      Storage.prototype.setItem = function(key, value) {
        if (window.fixtureBlockStorage && key.startsWith('mockmate.workspace.')) throw new DOMException('fixture', 'QuotaExceededError');
        setItem.call(this, key, value);
      };
    """)
    page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(url + "/") else route.abort())
    prepare(page, url)
    confirm_end(page)
    expect(page.get_by_text("转写仅保存在当前会话", exact=True)).to_be_visible()
    expect(page.get_by_text("转写已保存", exact=True)).to_have_count(0)
    records(page)
    page.evaluate("window.fixtureBlockStorage = false")
    page.get_by_role("button", name="重试保存到此浏览器").click()
    expect(page.get_by_text("转写已保存", exact=True)).to_be_visible()
    page.reload()
    page.get_by_text("记录", exact=True).click()
    expect(page.get_by_test_id("stExpanderDetails").get_by_text("Test answer", exact=True)).to_be_visible()
    page.close()
    print("PASS storage-quota: session-only retention, retry, and one restored record", flush=True)


def check_timed_simulation(browser, url):
    from playwright.sync_api import expect

    def start_answer(page, manual):
        if manual:
            page.evaluate("voiceFixture.speak()")
        else:
            page.evaluate("voiceFixture.emit('input_audio_buffer.speech_started', {item_id:'speaking'})")

    def commit(page, manual, item, transcript):
        if manual:
            count = page.evaluate("voiceFixture.requests().filter(event => event.type === 'input_audio_buffer.commit').length")
            page.get_by_role("button", name="完成当前回答").click()
            page.wait_for_function(
                "count => voiceFixture.requests().filter(event => event.type === 'input_audio_buffer.commit').length === count + 1",
                arg=count,
            )
        page.evaluate("""([id, text]) => {
            voiceFixture.emit('input_audio_buffer.committed', {item_id:id});
            if (text !== null) voiceFixture.emit('conversation.item.input_audio_transcription.completed', {item_id:id, transcript:text});
        }""", [item, transcript])

    def play_reply(page, phase, item, text):
        page.wait_for_function(
            """phase => {
              const request = voiceFixture.requests().findLast(event => event.response?.metadata?.interview_reply);
              return request?.event_id !== window.fixtureLastPlayed && request?.response.metadata.interview_phase === phase;
            }""",
            arg=phase,
        )
        page.evaluate("""([id, text]) => {
            window.fixtureLastPlayed = voiceFixture.requests().findLast(event => event.response?.metadata?.interview_reply).event_id;
            voiceFixture.create(id);
            voiceFixture.emit('response.output_audio.delta', {response_id:id, item_id:id, delta:'AAAAAA=='});
            voiceFixture.emit('response.output_audio_transcript.done', {response_id:id, item_id:id, transcript:text});
            voiceFixture.emit('response.done', {response:{id, status:'completed'}});
        }""", [item, text])

    def classify(page, label):
        page.wait_for_function("() => voiceFixture.requests().some(event => event.response?.metadata?.interview_qa_route)")
        page.evaluate("""label => {
            const request = voiceFixture.requests().findLast(event => event.response?.metadata?.interview_qa_route);
            voiceFixture.emit('response.created', {response:{id:'qa-route', metadata:request.response.metadata}});
            voiceFixture.emit('response.output_text.done', {response_id:'qa-route', text:label});
            voiceFixture.emit('response.done', {response:{id:'qa-route', status:'completed'}});
        }""", label)

    for manual in (True, False):
        page = browser.new_page(accept_downloads=True)
        page.set_default_timeout(10000)
        page.clock.install()
        page.add_init_script(FAKE)
        page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(url + "/") else route.abort())
        prepare(page, url, start=False, manual=manual, duration=10)
        expect(page.get_by_role("timer")).to_be_hidden()
        page.get_by_role("button", name="开始面试", exact=True).click()
        expect(page.get_by_text("实时面试进行中", exact=True)).to_be_visible()
        expect(page.get_by_role("timer")).to_have_text(re.compile(r"剩余时间 (?:10:00|09:59)"))
        greet(page, "本轮请说明你如何核对数据口径。")
        start_answer(page, manual)
        page.clock.fast_forward(8 * 60_000)
        expect(page.get_by_role("timer")).to_have_text(re.compile(r"剩余时间 (?:02:00|01:5\d)"))
        assert not page.evaluate("voiceFixture.requests().some(event => event.response?.metadata?.interview_phase === 'candidate_questions')")
        commit(page, manual, "timed-answer", "我用 SQL 核对所有批次的总量。")
        play_reply(page, "candidate_questions", "invite", "我的问题问完了，你有什么想了解的吗？")
        expect(page.get_by_text("正在聆听", exact=True)).to_be_visible()
        start_answer(page, manual)
        if manual:
            commit(page, True, "final-answer", "没有其他问题了，谢谢。")
            classify(page, "FINISHED")
            last_line = "没有其他问题了，谢谢。"
        else:
            commit(page, False, "qa-question", "团队如何协作？")
            classify(page, "QUESTION")
            play_reply(page, "candidate_questions", "qa-answer", "面试中可以直接和团队进一步了解。")
            expect(page.get_by_text("正在聆听", exact=True)).to_be_visible()
            start_answer(page, False)
            page.clock.fast_forward(2 * 60_000)
            expect(page.get_by_text("目标时长已到，收完当前轮后结束。", exact=True)).to_be_visible()
            commit(page, False, "final-answer", None)
            page.clock.fast_forward(8_100)
            play_reply(page, "candidate_questions", "qa-answer-late", "团队会定期同步工作。")
            last_line = "最后想了解团队的同步频率。"
        page.evaluate("window.fixtureHoldPlayback = true")
        play_reply(page, "closing", "goodbye", "谢谢你参加本次模拟面试。")
        expect(page.get_by_text("Saved count: 0", exact=True)).to_be_visible()
        page.evaluate("window.fixtureFinishPlayback()")
        if not manual:
            expect(page.get_by_text("Saved count: 0", exact=True)).to_be_visible()
            page.evaluate("""text => voiceFixture.emit('conversation.item.input_audio_transcription.completed',
                {item_id:'final-answer', transcript:text})""", last_line)
        expect(page.get_by_text("已保存到此浏览器", exact=True)).to_be_visible(timeout=12000)
        expect(page.get_by_text("Saved count: 1", exact=True)).to_be_visible()
        expect(page.get_by_text("Review calls: 0", exact=True)).to_be_visible()
        assert not page.evaluate("voiceFixture.connected()")
        page.get_by_role("button", name="查看记录").click()
        expect(page.get_by_text("目标 10 分钟", exact=False)).to_be_visible()
        with page.expect_download() as download:
            page.get_by_role("button", name="下载文字记录").click()
        assert last_line in download.value.path().read_text(encoding="utf-8")
        assert "谢谢你参加本次模拟面试。" in download.value.path().read_text(encoding="utf-8")
        assert "目标 10 分钟 · 实际 " in download.value.path().read_text(encoding="utf-8")
        page.close()
    print("PASS timed simulations: in-flight cutover, manual early finish, automatic Q&A and late final transcript", flush=True)


def check_long_report(browser, url):
    from playwright.sync_api import expect

    page = browser.new_page(accept_downloads=True)
    page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(url + "/") else route.abort())
    page.goto(f"{url}/?review=long")
    expect(page.get_by_role("heading", name="面试记录")).to_be_visible()
    expect(page.get_by_text("全场有 14 条实质回答，尚未评分。", exact=True)).to_be_visible()
    expect(page.get_by_text("Review calls: 0", exact=True)).to_be_visible()
    page.get_by_role("button", name="生成复盘").click()
    expect(page.get_by_role("heading", name="全场总结", exact=True)).to_be_visible()
    report = page.locator(".mm-report")
    fact = "Late-only watermark: exactly-once"
    # The late fact is in the synthesis, a candidate's original answer, and the scored evidence.
    expect(report.locator(".mm-report-summary").get_by_text(fact, exact=False)).to_be_visible()
    expect(report.locator(".mm-answer-voice").filter(has_text=fact).get_by_text("A15", exact=True)).to_be_attached()
    assert report.locator(".mm-dimension-quote").get_by_text(fact, exact=True).count() >= 1
    answers = "回答评估覆盖 14 / 14 条实质性候选人回答。"
    turns = "对话覆盖 160 / 160 个已完成轮次。"
    expect(report.get_by_text(answers, exact=True)).to_be_visible()
    expect(report.get_by_text(turns, exact=True)).to_be_visible()
    with page.expect_download() as download:
        page.get_by_role("button", name="下载评分复盘").click()
    markdown = download.value.path().read_text(encoding="utf-8")
    assert all(value in markdown for value in (answers, turns, fact, "A15", "目标 40 分钟 · 实际 40:10"))
    print("PASS long report: late evidence in synthesis, scored A15 and matching 14/14 answers and 160/160 turns in UI and export", flush=True)
    page.close()


def check_reply_retry(browser, url):
    from playwright.sync_api import expect

    page = browser.new_page()
    page.add_init_script(FAKE + """
      window.fixtureReplyTrace = [];
      const info = console.info;
      console.info = (label, detail) => {
        if (label === '[MockMate Realtime]') fixtureReplyTrace.push(detail);
        info(label, detail);
      };
    """)
    page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(url + "/") else route.abort())
    page.clock.install()
    prepare(page, url)
    page.evaluate("voiceFixture.create('old')")
    page.clock.fast_forward(15_001)
    expect(page.get_by_text("等待面试官回复超时", exact=True)).to_be_visible()
    expect(page.locator(".caption.candidate")).to_contain_text("Test answer")
    retry = page.get_by_role("button", name="重试本轮回复")
    retry.click()
    expect(retry).to_be_disabled()
    assert page.evaluate("voiceFixture.requests().filter(e => e.type === 'response.cancel').map(e => e.response_id)") == ["old"]
    assert page.evaluate("voiceFixture.requests().filter(e => e.type === 'response.create').length") == 2
    page.evaluate("""() => {
      const emit = voiceFixture.emit;
      emit('response.output_audio_transcript.done',{response_id:'old',item_id:'stale-item',transcript:'Late reply'});
      emit('response.output_audio.delta',{response_id:'old',delta:'AAAAAA=='});
      emit('response.done',{response:{id:'old',status:'cancelled',output:[{type:'message',role:'assistant',id:'stale-item'}]}});
      emit('response.done',{response:{id:'old',status:'cancelled'}});
    }""")
    assert page.evaluate("voiceFixture.requests().filter(e => e.type === 'response.create').length") == 3
    assert page.evaluate("voiceFixture.requests().filter(e => e.type === 'conversation.item.delete').map(e => e.item_id)") == ["stale-item"]
    page.evaluate("""() => {
      const emit = voiceFixture.emit;
      voiceFixture.create('new');
      emit('response.output_audio.delta',{response_id:'old',delta:'AAAAAA=='});
      emit('response.output_audio.delta',{response_id:'new',event_id:'reply-audio',delta:'AAAAAA=='});
      emit('response.output_audio.delta',{response_id:'new',event_id:'reply-audio',delta:'AAAAAA=='});
      emit('response.output_audio_transcript.done',{response_id:'new',item_id:'new-item',transcript:'Recovered voice reply'});
      emit('response.done',{response:{id:'new',status:'completed'}});
    }""")
    expect(page.get_by_text("正在聆听", exact=True)).to_be_visible()
    expect(page.locator(".caption.interviewer").last).to_contain_text("Recovered voice reply")
    expect(page.get_by_text("Late reply", exact=False)).to_have_count(0)
    assert page.evaluate("fixtureAudioStarts") == 2
    assert page.evaluate("voiceFixture.connections()") == 1
    assert page.evaluate("voiceFixture.requests().filter(e => e.type === 'input_audio_buffer.commit').length") == 0
    logs = page.evaluate("fixtureReplyTrace.filter(e => e.round === 1)")
    assert any(entry["phase"] == "wait_timeout" and entry["stage"] == "first_audio" for entry in logs)
    assert [entry["phase"] for entry in logs if entry["attempt"] == 2] == [
        "requested", "created", "first_audio_received", "playback_scheduled", "response_finished", "playback_ended",
    ]
    assert all(set(entry) <= {"phase", "round", "attempt", "elapsed_ms", "stage"} for entry in logs)
    confirm_end(page)
    expect(page.get_by_text("转写已保存", exact=True)).to_be_visible()
    expect(page.get_by_text("Saved turns: 3", exact=True)).to_be_visible()
    page.close()
    print("PASS reply-retry: first-audio timeout, one in-place retry, no stale playback, transcript saved, phase logs", flush=True)


def check_browser(base_url, screenshots=None):
    from playwright.sync_api import expect, sync_playwright
    from tests.product_ui_browser import check_product_views

    with sync_playwright() as p:
        browser = p.chromium.launch()
        check_product_views(browser, base_url, FAKE, screenshots)
        check_practice_and_restore(browser, base_url)
        check_room_layout(browser, base_url)
        check_storage_write_failure(browser, base_url)
        check_timed_simulation(browser, base_url)
        check_long_report(browser, base_url)
        check_reply_retry(browser, base_url)
        for scenario in ('disconnect', 'remount', 'ack-retry', 'cancel-setup'):
            page = browser.new_page(accept_downloads=True)
            page.set_default_timeout(8000)
            page.add_init_script(FAKE)
            page.route('**/*',lambda route: route.continue_() if route.request.url.startswith(base_url + '/') else route.abort())
            prepare(page, base_url, hold=scenario == 'ack-retry', start=scenario != 'cancel-setup')
            if scenario == 'cancel-setup':
                page.get_by_role('button', name='取消语音准备').click()
                expect(page.get_by_text('已取消语音准备', exact=True)).to_be_visible()
                expect(page.get_by_text('Saved count: 0', exact=True)).to_be_visible()
                expect(page.get_by_role('radio', name='记录')).to_be_enabled()
                assert page.evaluate('voiceFixture.connections()') == 0
                print('PASS cancel-setup: no interview record or voice connection', flush=True)
                page.close()
                continue
            if scenario == 'remount':
                page.get_by_text('Mount test component',exact=True).click()
                expect(page.locator(".voice-shell")).to_have_count(0)
                page.get_by_text('Mount test component',exact=True).click()
            else:
                page.evaluate('voiceFixture.drop()')
            if scenario == 'ack-retry':
                expect(page.get_by_text('Saved count: 1',exact=True)).to_be_visible()
                with page.expect_download() as download:
                    page.get_by_role('button',name='下载本地转写').click()
                assert 'Test answer' in download.value.path().read_text(encoding="utf-8")
                expect(page.get_by_text('Delivery: 1',exact=True)).to_be_visible()
                page.get_by_role('button',name='重投转写').click()
                expect(page.get_by_text('Delivery: 2',exact=True)).to_be_visible()
                expect(page.get_by_text('Saved count: 1',exact=True)).to_be_visible()
                page.get_by_text('Drop confirmation',exact=True).click()
            expect(page.get_by_text('转写已保存',exact=True)).to_be_visible()
            expect(page.locator('.caption.candidate')).to_have_count(1)
            records(page)
            assert page.evaluate('voiceFixture.connections()') == 1
            print(f'PASS {scenario}: one record, two turns, no new voice connection',flush=True)
            page.close()
        for reason in ("expired", "handshake", "active-expiry"):
            page = browser.new_page()
            page.set_default_timeout(8000)
            page.add_init_script(FAKE)
            page.route('**/*', lambda route: route.continue_() if route.request.url.startswith(base_url + '/') else route.abort())
            prepare(page, f"{base_url}/?credential={reason}", start=reason == "active-expiry")
            identifier = page.get_by_text("Interview identifier:", exact=False)
            original_interview = identifier.inner_text()
            if reason == "active-expiry":
                page.evaluate("voiceFixture.expireClock()")
                page.get_by_text("Drop confirmation", exact=True).click()
                expect(page.get_by_text("Credential issues: 1", exact=True)).to_be_visible()
                assert page.evaluate("voiceFixture.connected()")
                assert page.evaluate("voiceFixture.connections()") == 1
                expect(page.get_by_role("button", name="换发语音凭据")).to_have_count(0)
                page.get_by_text("Drop confirmation", exact=True).click()
                page.evaluate("voiceFixture.drop()")
                records(page)
                page.get_by_text("AI 面试", exact=True).click()
                page.get_by_role("button", name="使用相同资料再面试").click()
                expect(identifier).not_to_have_text(original_interview)
                expect(page.get_by_text("Saved count: 1", exact=True)).to_be_visible()
                expect(page.get_by_text("Fixture Company", exact=True)).to_be_visible()
            else:
                if reason == "handshake":
                    page.evaluate("voiceFixture.failNext()")
                page.get_by_role("button", name="开始面试", exact=True).click()
                renew = page.get_by_role("button", name="换发语音凭据")
                expect(renew).to_be_visible()
                expect(page.get_by_text("Credential issues: 1", exact=True)).to_be_visible()
                assert page.evaluate("voiceFixture.connections()") == (0 if reason == "expired" else 1)
                renew.click()
                expect(page.get_by_text("Credential issues: 2", exact=True)).to_be_visible()
                expect(identifier).to_have_text(original_interview)
                page.get_by_role("button", name="开始面试", exact=True).click()
                expect(page.get_by_text("实时面试进行中", exact=True)).to_be_visible()
                if reason == "handshake":
                    page.evaluate("voiceFixture.replayFailure()")
                    assert page.evaluate("voiceFixture.connected()")
                expect(renew).to_have_count(0)
                expect(page.get_by_text("Saved count: 0", exact=True)).to_be_visible()
                assert page.evaluate("voiceFixture.connections()") == (1 if reason == "expired" else 2)
            print(f"PASS credential {reason}", flush=True)
            page.close()
        browser.close()


def check_room_layout(browser, url):
    from playwright.sync_api import expect

    page = browser.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
    page.add_init_script(FAKE)
    page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(url + "/") else route.abort())
    prepare(page, url, manual=True)
    room = page.locator(".voice-shell")
    for width, height in ((1440, 900), (1366, 768), (1280, 800), (1024, 768), (900, 700), (760, 700), (640, 640)):
        page.set_viewport_size({"width": width, "height": height})
        expect(page.get_by_role("heading", name="实时转写")).to_be_visible()
        expect(page.get_by_role("button", name="完成当前回答")).to_be_visible()
        geometry = room.evaluate("""room => {
          const inner = room.getBoundingClientRect();
          const stage = room.querySelector('.voice-stage').getBoundingClientRect();
          const transcript = room.querySelector('.room-transcript').getBoundingClientRect();
          return {width:inner.width, contained:stage.right <= inner.right+1 && transcript.right <= inner.right+1,
            stacked:transcript.top > stage.top+1, overflow:document.documentElement.scrollWidth > innerWidth};
        }""")
        assert geometry["contained"] and not geometry["overflow"], (width, geometry)
        assert geometry["stacked"] == (geometry["width"] <= 780), (width, geometry)
    page.get_by_role("button", name="结束面试", exact=True).click()
    expect(page.get_by_role("dialog")).to_be_visible()
    assert page.get_by_role("button", name="继续面试").evaluate("(button) => button.getRootNode().activeElement === button")
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).not_to_be_visible()
    assert page.evaluate("voiceFixture.connected()")
    assert room.evaluate("room => getComputedStyle(room.querySelector('.room-signal i')).animationName") == "none"
    page.evaluate("""() => {
      window.fixtureHoldPlayback = true;
      voiceFixture.create('room-question');
      voiceFixture.emit('response.output_audio.delta',{response_id:'room-question',delta:'AAAAAA=='});
      voiceFixture.emit('response.done',{response:{id:'room-question',status:'completed'}});
    }""")
    expect(page.get_by_text("面试官正在回答…", exact=True)).to_be_visible()
    expect(page.get_by_text("麦克风已暂停", exact=True)).to_be_visible()
    expect(page.get_by_role("button", name="完成当前回答")).to_be_disabled()
    if screenshot := os.environ.get("MOCKMATE_ROOM_SCREENSHOT"):
        page.set_viewport_size({"width": 1440, "height": 900})
        page.locator('[data-testid="stMain"]').evaluate("(main) => { main.scrollTop = 0; }")
        page.screenshot(path=screenshot, animations="disabled")
    page.evaluate("fixtureFinishPlayback()")
    expect(page.get_by_text("麦克风已开启", exact=True)).to_be_visible()
    page.evaluate("""() => {
      voiceFixture.emit('input_audio_buffer.speech_stopped');
      voiceFixture.emit('input_audio_buffer.committed', {item_id:'last'});
      voiceFixture.emit('conversation.item.input_audio_transcription.delta', {item_id:'last',delta:'Answer fragment'});
    }""")
    expect(page.get_by_text("正在转写你的回答…", exact=True)).to_be_visible()
    expect(page.locator(".caption.candidate").last).to_contain_text("转写中")
    confirm_end(page)
    expect(page.get_by_text("正在收尾最后一轮…", exact=True)).to_be_visible()
    page.evaluate("""voiceFixture.emit('conversation.item.input_audio_transcription.completed',
      {item_id:'last',transcript:'Final answer'})""")
    expect(page.get_by_text("转写已保存", exact=True)).to_be_visible()
    page.get_by_role("button", name="查看记录").click()
    expect(page.get_by_role("heading", name="面试记录")).to_be_visible()
    page.close()
    print("PASS Interview Room layout at seven desktop sizes, focus, playback, transcribing, final save and records link", flush=True)


def confirm_end(page):
    page.get_by_role("button", name="结束面试", exact=True).click()
    page.get_by_role("button", name="确认结束面试", exact=True).click()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--app-python", type=Path, default=Path(sys.executable))
    parser.add_argument("--screenshots", type=Path, help="Store acceptance screenshots rendered by the real UI.")
    args = parser.parse_args()
    if args.screenshots is not None:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    base_url = f"http://127.0.0.1:{port}"
    env = {name: value for name, value in os.environ.items() if not name.startswith(("OPENAI_", "FIRECRAWL_"))}
    env["PYTHONPATH"] = str(REPO)
    env["PYTHONUTF8"] = "1"
    env["OPENAI_REALTIME_VOICE"] = "echo"
    env["OPENAI_API_KEY"] = "offline-openai"
    env["FIRECRAWL_API_KEY"] = "offline-firecrawl"
    with TemporaryDirectory(prefix="mockmate-voice-test-") as temp:
        secrets = Path(temp) / "fixture-secrets.toml"
        secrets.write_text('OPENAI_REALTIME_VOICE = "sage"\n', encoding="utf-8")
        log = Path(temp) / "streamlit.log"
        with log.open("w") as output, subprocess.Popen(
            [str(args.app_python.absolute()), "-B", "-c",
             "from pathlib import Path; from scripts.run_app import launch; import sys; launch(Path(sys.argv[1]), sys.argv[2:])",
             str(Path(__file__).resolve()),
             "--server.address", "127.0.0.1", "--server.port", str(port), "--server.headless", "true",
             "--server.fileWatcherType", "none", "--browser.gatherUsageStats", "false", "--client.toolbarMode", "minimal",
             "--theme.base", "light", "--theme.primaryColor", "#553ec5",
             "--secrets.files", str(secrets), "--", "--fixture"],
            cwd=temp, env=env, stdout=output, stderr=subprocess.STDOUT,
        ) as server:
            try:
                deadline = time.monotonic() + 15
                while time.monotonic() < deadline and server.poll() is None:
                    try:
                        with urlopen(base_url + "/_stcore/health", timeout=0.5) as response:
                            if response.read() == b"ok":
                                break
                    except (URLError, TimeoutError):
                        time.sleep(0.1)
                else:
                    raise RuntimeError("Streamlit fixture failed to start")
                check_browser(base_url, args.screenshots)
            except Exception:
                print(log.read_text(encoding="utf-8", errors="replace"), file=sys.stderr)
                raise
            finally:
                if server.poll() is None:
                    if os.name == "nt":
                        # Stop the child interpreter owned by the Windows venv launcher.
                        subprocess.run(["taskkill", "/PID", str(server.pid), "/T", "/F"],
                                       capture_output=True, check=False)
                    else:
                        server.terminate()
                    try:
                        server.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        server.kill()


if __name__ == "__main__":
    if sys.argv[1:] == ["--fixture"]:
        render_fixture()
    else:
        main()
