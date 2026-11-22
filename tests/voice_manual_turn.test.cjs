// Run the embedded component against the Realtime wire protocol, without an API key.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {test} = require('node:test');
const js = fs.readFileSync(path.join(__dirname, '..', 'voice_component.py'), 'utf8')
  .split('_JS = r"""')[1].split('"""')[0]
  .replace('export default function(component)', 'return function(component)');
let nextAttempt = 0;
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));

class Element {
  constructor() { this.classList = {toggle() {}}; }
  appendChild(child) { this.lastChild = child; }
  remove() {}
  querySelectorAll() { return []; }
}
async function setup(manual, language = 'zh', {preconnect=false, expiresAt, deviceError, failWorkletOnce=false, waitForPermission} = {}) {
  const els = new Map();
  const parentElement = {querySelector: q => {
    if (!els.has(q)) els.set(q, new Element());
    return els.get(q);
  }};
  const el = name => parentElement.querySelector('#' + name);
  const document = {createElement: () => new Element(), createTextNode: text => ({textContent:text})};
  let channel, port, playing, lastCaptureId, micCalls = 0;
  const sent = [], results = [], failures = [], tracks = [], nodes = [];
  const clock = {now:Date.now()};
  async function getUserMedia() {
    micCalls += 1;
    if (deviceError && micCalls === 1) throw new DOMException('device error', deviceError);
    if (waitForPermission) await waitForPermission;
    const track = {enabled:true, stopped:false, stop() { this.stopped = true; }};
    tracks.push(track);
    return {getTracks: () => [track], getAudioTracks: () => [track]};
  }
  class Socket {
    static OPEN = 1;
    constructor(url, protocols) {
      assert.match(url, /model=gpt-realtime-2.1-mini$/);
      assert.deepEqual(protocols, ['realtime', 'openai-insecure-api-key.temp']);
      channel = this; this.readyState = 1;
    }
    send(v) { sent.push(JSON.parse(v)); }
    close() { this.readyState = 3; }
  }
  class AudioContext {
    constructor() {
      this.audioWorklet = {addModule: async () => {
        if (failWorkletOnce && micCalls === 1) throw new Error('fixture worklet initialization failure');
      }};
      this.currentTime = 0;
    }
    async resume() {}
    async close() {}
    createMediaStreamSource() { return {connect() {}, disconnect() {}}; }
    createBuffer(_, count, rate) {return {duration: count/rate, getChannelData: () => new Float32Array(count)};}
    createBufferSource() {
      playing = {connect() {}, start() {}, stop() { this.stopped = true; }, disconnect() {}};
      nodes.push(playing);
      return playing;
    }
  }
  class Mic {
    constructor() {
      port = this.port = {close() {}, postMessage(state) {
        if (state.type === 'start') lastCaptureId = state.captureId;
        if (state.type === 'flush') queueMicrotask(() => this.onmessage({data:{type:'flushed',captureId:state.captureId}}));
      }};
    }
    connect() {} disconnect() {}
  }
  class ClockDate extends Date { static now() { return clock.now; } }
  const component = new Function('document','navigator','WebSocket','AudioContext','AudioWorkletNode','Date',js)(
    document, {mediaDevices:{getUserMedia}}, Socket, AudioContext, Mic, ClockDate);
  const cleanup = component({data:{language, client_secret:'temp', model:'gpt-realtime-2.1-mini',
    interview_id:'test-interview', attempt_id:'test-attempt-' + (++nextAttempt), expires_at:expiresAt, push_to_talk:manual},
    parentElement, setStateValue:(key,v) => {
      if (key === 'result') results.push(v);
      else { assert.equal(key,'connection_failure'); failures.push(v); }
    }});
  const event = (type, fields = {}) => channel.onmessage({data:JSON.stringify({type, ...fields})});
  const audio = (count, id=lastCaptureId) => port.onmessage({data:{type:'pcm',captureId:id,pcm:new Int16Array(count).fill(1200)}});
  const ui = {el,event,sent,results,audio,cleanup,clock,nodes,failures,
    get channel() { return channel; }, get track() { return tracks.at(-1); },
    get captureId() { return lastCaptureId; }, get micCalls() { return micCalls; }};
  if (preconnect) return ui;
  await el('start').onclick();
  event('session.created'); assert.equal(ui.track.enabled,false);
  assert.match(sent[0].response.instructions, language === 'en' ? /Speak only English/ : /简体中文/);
  event('response.created');
  event('response.output_audio_transcript.done',{item_id:'a1',transcript:'Question'});
  event('response.output_audio.delta',{delta:'AAAAAA=='});
  event('response.done',{response:{status:'completed'}});
  await wait(370); assert.equal(ui.track.enabled,false,'do not capture during local playback');
  playing.onended(); await wait(370);
  assert.equal(ui.track.enabled,true);
  return ui;
}

test('manual submit waits for a commit, stores turns in conversation order, and drains ASR on end', async () => {
  const ui = await setup(true);
  try {
    await ui.el('talk').onclick();
    assert.equal(ui.sent.at(-1).type,'input_audio_buffer.clear','empty answer is skipped');
    await wait(370);
    ui.audio(3000); await ui.el('talk').onclick();
    assert.equal(ui.sent.at(-1).type,'input_audio_buffer.commit');
    assert.equal(ui.track.enabled,false);
    ui.event('input_audio_buffer.committed',{item_id:'u1'});
    assert.equal(ui.sent.at(-1).type,'response.create');
    ui.event('response.output_audio_transcript.done',{item_id:'a2',transcript:'Follow-up'});
    await ui.el('stop').onclick(); assert.equal(ui.results.length,0);
    ui.event('conversation.item.input_audio_transcription.completed',{item_id:'u1',transcript:'My answer'});
    assert.deepEqual(ui.results[0].turns.map(t => t.text),['Question','My answer','Follow-up']);
    assert.equal(ui.results[0].incomplete,false);
    assert.equal(ui.track.stopped,true);
    await ui.el('stop').onclick(); assert.equal(ui.results.length,1);
  } finally { ui.cleanup(); }
});

test('automatic mode allows VAD to respond and preserves a mid-answer stop', async () => {
  const ui = await setup(false,'en');
  try {
    ui.audio(3000); ui.event('input_audio_buffer.speech_started',{item_id:'u1'});
    ui.event('input_audio_buffer.speech_stopped',{item_id:'u1'});
    ui.event('input_audio_buffer.committed',{item_id:'u1'});
    assert.equal(ui.sent.filter(x => x.type === 'response.create').length,1);
    ui.event('conversation.item.input_audio_transcription.completed',{item_id:'u1',transcript:'First answer'});
    ui.event('response.done'); await wait(370);
    ui.audio(3000); ui.event('input_audio_buffer.speech_started',{item_id:'u2'});
    await ui.el('stop').onclick();
    assert.equal(ui.sent.at(-1).type,'input_audio_buffer.commit');
    ui.event('input_audio_buffer.committed',{item_id:'u2'}); assert.equal(ui.results.length,0);
    ui.event('conversation.item.input_audio_transcription.completed',{item_id:'u2',transcript:'Last answer'});
    assert.deepEqual(ui.results[0].turns.map(t => t.text),['Question','First answer','Last answer']);
  } finally { ui.cleanup(); }
});

test('network loss preserves completed dialogue and marks the transcript incomplete', async () => {
  const ui = await setup(false);
  ui.channel.onclose();
  assert.equal(ui.results[0].incomplete, true);
  assert.equal(ui.results[0].turns[0].text, 'Question');
});

test('empty final preserves partial transcript and duplicate event IDs are ignored', async () => {
  const ui = await setup(false);
  try {
    ui.event('input_audio_buffer.committed', {item_id:'u1'});
    ui.event('conversation.item.input_audio_transcription.delta', {item_id:'u1',event_id:'e1',delta:'one'});
    ui.event('conversation.item.input_audio_transcription.delta', {item_id:'u1',event_id:'e1',delta:'one'});
    ui.event('conversation.item.input_audio_transcription.delta', {item_id:'u1',event_id:'e2',delta:'one'});
    ui.event('conversation.item.input_audio_transcription.completed', {item_id:'u1',transcript:''});
    ui.event('response.output_audio_transcript.delta', {item_id:'q2',event_id:'e3',delta:'Follow'});
    ui.event('response.output_audio_transcript.delta', {item_id:'q2',event_id:'e3',delta:'Follow'});
    ui.event('response.output_audio_transcript.done', {item_id:'q2',transcript:''});
    await ui.el('stop').onclick();
    assert.equal(ui.results[0].turns[1].text, 'oneone');
    assert.equal(ui.results[0].turns[2].text, 'Follow');
    assert.equal(ui.results[0].turns[2].final, false);
    assert.equal(ui.results[0].turns[1].final, false);
    assert.equal(ui.results[0].incomplete, true);
  } finally { ui.cleanup(); }
});

test('muting stops capture and drops queued mic frames', async () => {
  const ui = await setup(false);
  try {
    const before = ui.sent.length;
    ui.el('mute').onclick();
    ui.audio(3000);
    assert.equal(ui.track.enabled, false);
    assert.equal(ui.sent.length, before, 'queued speech must not be sent while muted');
    ui.event('response.done');
    await wait(370);
    assert.equal(ui.track.enabled, false);
  } finally { ui.cleanup(); }
});

test('late response completion cannot open mic for a newer response', async () => {
  const ui = await setup(false);
  try {
    ui.event('response.created', {response:{id:'new'}});
    ui.event('response.done', {response:{id:'old',status:'completed'}});
    await wait(370);
    assert.equal(ui.track.enabled, false);
    ui.event('response.done', {response:{id:'new',status:'completed'}});
    await wait(370);
    assert.equal(ui.track.enabled, true);
  } finally { ui.cleanup(); }
});

test('every playback buffer must end and stale callbacks cannot resume capture', async () => {
  const ui = await setup(false);
  try {
    ui.event('response.created', {response:{id:'play'}});
    for (let i = 0; i < 2; i++) {
      ui.event('response.output_audio.delta', {response_id:'play',event_id:'audio-'+i,delta:'AAAAAA=='});
    }
    const [first, second] = ui.nodes.slice(-2);
    const finishFirst = first.onended;
    ui.event('response.done', {response:{id:'play',status:'completed'}});
    finishFirst(); finishFirst();
    await wait(370);
    assert.equal(ui.track.enabled, false);
    assert.equal(ui.el('stop-playback').hidden, false);
    ui.el('stop-playback').onclick();
    assert.equal(second.stopped, true);
    ui.el('mute').onclick();
    await wait(370);
    assert.equal(ui.track.enabled, false);
  } finally { ui.cleanup(); }
});

test('frames from a prior capture stay dropped after unmute', async () => {
  const ui = await setup(false);
  try {
    const oldCapture = ui.captureId;
    ui.el('mute').onclick();
    ui.el('mute').onclick();
    await wait(370);
    assert.equal(ui.track.enabled, true);
    assert.notEqual(ui.captureId, oldCapture);
    const before = ui.sent.length;
    ui.audio(960, oldCapture);
    assert.equal(ui.sent.length, before);
    ui.audio(960);
    assert.equal(ui.sent.at(-1).type, 'input_audio_buffer.append');
  } finally { ui.cleanup(); }
});

test('expired credential is detected before starting or asking for audio', async () => {
  const ui = await setup(false, 'en', {preconnect:true, expiresAt:1});
  try {
    await ui.el('start').onclick();
    assert.equal(ui.micCalls, 0);
    assert.equal(ui.channel, undefined);
    assert.equal(ui.failures[0].reason, 'expired');
    assert.equal(ui.el('start').disabled, true);
    assert.equal(ui.results.length, 0);
  } finally { ui.cleanup(); }
});

test('permission retry reuses its credential, handshake failure requests renewal once', async () => {
  const ui = await setup(false, 'en', {preconnect:true, deviceError:'NotAllowedError'});
  try {
    await ui.el('start').onclick();
    assert.match(ui.el('status').textContent, /microphone permission/);
    assert.equal(ui.failures.length, 0);
    assert.equal(ui.el('start').disabled, false);
    await ui.el('start').onclick();
    const lateError = ui.channel.onerror;
    const lateClose = ui.channel.onclose;
    lateError(); lateClose();
    assert.deepEqual(ui.failures.map(failure => failure.reason), ['handshake']);
    assert.equal(ui.track.stopped, true);
    assert.equal(ui.results.length, 0);
  } finally { ui.cleanup(); }
});

test('credential expiring during device permission releases the granted mic without a handshake', async () => {
  let grant;
  const waitForPermission = new Promise(resolve => { grant = resolve; });
  const expiresAt = Math.ceil(Date.now()/1000) + 30;
  const ui = await setup(false, 'en', {preconnect:true, expiresAt, waitForPermission});
  try {
    const connecting = ui.el('start').onclick();
    await Promise.resolve();
    assert.equal(ui.micCalls, 1);
    ui.clock.now = expiresAt * 1000;
    grant();
    await connecting;
    assert.equal(ui.channel, undefined);
    assert.equal(ui.track.stopped, true);
    assert.equal(ui.failures[0].reason, 'expired');
  } finally { ui.cleanup(); }
});

test('audio worklet sends PCM with capture identity and acknowledges only the specified flush', () => {
  const processor = js.split('const processor = `')[1].split('`')[0];
  const messages = [];
  class AudioWorkletProcessor {
    constructor() { this.port = {postMessage: event => messages.push(event)}; }
  }
  let Worklet;
  new Function('AudioWorkletProcessor','registerProcessor','sampleRate',processor)(
    AudioWorkletProcessor, (_, ctor) => { Worklet = ctor; }, 48000);
  const worklet = new Worklet();
  const command = (type, captureId) => worklet.port.onmessage({data:{type,captureId}});
  const sample = () => worklet.process([[new Float32Array(480).fill(0.5)]]);
  command('start', 7);
  sample();
  command('pause', 8);
  sample();
  command('flush', 7);
  assert.deepEqual(messages.map(event => [event.type,event.captureId]), [['pcm',7], ['flushed',7]]);
  assert.equal(messages[0].pcm.length, 240);
  command('start', 9);
  for (let i=0; i<4; i++) sample();
  assert.equal(messages.at(-1).captureId, 9);
  assert.equal(messages.at(-1).pcm.length, 960);
});

test('occupied microphone and failed worklet retry locally without renewing credentials', async () => {
  for (const [options, expected] of [
    [{deviceError:'NotReadableError'}, /microphone permission or device/],
    [{failWorkletOnce:true}, /Local audio setup failed/],
  ]) {
    const ui = await setup(false, 'en', {preconnect:true, ...options});
    try {
      await ui.el('start').onclick();
      assert.match(ui.el('status').textContent, expected);
      assert.equal(ui.channel, undefined);
      assert.equal(ui.failures.length, 0);
      if (options.failWorkletOnce) assert.equal(ui.track.stopped, true);
      await ui.el('start').onclick();
      ui.event('session.created');
      assert.match(ui.el('status').textContent, /Interview in progress/);
      assert.equal(ui.failures.length, 0);
    } finally { ui.cleanup(); }
  }
});
