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

async function endInterview(ui) {
  await ui.el('stop').onclick();
  if (ui.el('end-dialog').open) await ui.el('confirm-end').onclick();
}

class Element {
  constructor() { this.classList = {toggle() {}}; this.dataset = {}; }
  appendChild(child) { this.lastChild = child; }
  remove() {}
  showModal() { this.open = true; }
  close() { this.open = false; }
  querySelectorAll() { return []; }
}
async function setup(manual, language = 'zh', {
  preconnect=false, expiresAt, deviceError, failWorkletOnce=false, waitForPermission, controlDeadlines=false,
  controlAllTimers=false, targetMinutes, training=false,
} = {}) {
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
  const deadlines = new Map();
  const logs = [];
  function schedule(callback, delay) {
    if (!controlAllTimers && (!controlDeadlines || delay < 1000)) return setTimeout(callback, delay);
    const timer = Symbol();
    deadlines.set(timer, {at:clock.now + delay, callback});
    return timer;
  }
  function cancel(timer) {
    if (typeof timer === 'symbol') deadlines.delete(timer);
    else clearTimeout(timer);
  }
  function advance(ms) {
    if (controlAllTimers) {
      const until = clock.now + ms;
      while (true) {
        const next = [...deadlines].filter(([, deadline]) => deadline.at <= until)
          .sort(([, first], [, second]) => first.at - second.at)[0];
        if (!next) break;
        const [timer, deadline] = next;
        clock.now = deadline.at;
        deadlines.delete(timer);
        deadline.callback();
      }
      clock.now = until;
      return;
    }
    clock.now += ms;
    for (const [timer, deadline] of [...deadlines]) {
      if (deadline.at <= clock.now && deadlines.delete(timer)) deadline.callback();
    }
  }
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
  const component = new Function('document','navigator','WebSocket','AudioContext','AudioWorkletNode','Date','performance',
    'setTimeout','clearTimeout','console',js)(
    document, {mediaDevices:{getUserMedia}}, Socket, AudioContext, Mic, ClockDate, {now:() => clock.now},
    schedule, cancel, {info:(_, data) => logs.push(data)});
  const cleanup = component({data:{language, client_secret:'temp', model:'gpt-realtime-2.1-mini',
    interview_id:'test-interview', attempt_id:'test-attempt-' + (++nextAttempt), expires_at:expiresAt, push_to_talk:manual,
    target_minutes:targetMinutes, training},
    parentElement, setStateValue:(key,v) => {
      if (key === 'result') results.push(v);
      else { assert.equal(key,'connection_failure'); failures.push(v); }
    }});
  const event = (type, fields = {}) => channel.onmessage({data:JSON.stringify({type, ...fields})});
  function created(id) {
    const request = sent.findLast(message => message.type === 'response.create');
    event('response.created', {response:{id,metadata:request.response.metadata}});
  }
  const audio = (count, id=lastCaptureId) => port.onmessage({data:{type:'pcm',captureId:id,pcm:new Int16Array(count).fill(1200)}});
  const ui = {el,event,created,sent,results,audio,cleanup,clock,nodes,failures,advance,logs,
    get channel() { return channel; }, get track() { return tracks.at(-1); },
    get captureId() { return lastCaptureId; }, get micCalls() { return micCalls; }};
  if (preconnect) return ui;
  await el('start').onclick();
  event('session.created'); assert.equal(ui.track.enabled,false);
  assert.match(sent[0].response.instructions, language === 'en' ? /Speak only English/ : /简体中文/);
  created('greeting');
  event('response.output_audio_transcript.done',{response_id:'greeting',item_id:'a1',transcript:'Question'});
  event('response.output_audio.delta',{response_id:'greeting',delta:'AAAAAA=='});
  event('response.done',{response:{id:'greeting',status:'completed'}});
  await wait(370); assert.equal(ui.track.enabled,false,'do not capture during local playback');
  playing.onended(); await wait(370);
  assert.equal(ui.track.enabled,true);
  return ui;
}

test('silent reply times out and retry cancels the original without replaying candidate audio', async () => {
  const ui = await setup(false, 'zh', {controlDeadlines:true});
  const requests = () => ui.sent.filter(event => event.type === 'response.create');
  try {
    ui.event('input_audio_buffer.committed', {item_id:'u1'});
    ui.event('input_audio_buffer.committed', {item_id:'u1'});
    ui.event('conversation.item.input_audio_transcription.completed', {item_id:'u1',transcript:'Preserve this answer'});
    ui.advance(15001);
    assert.equal(ui.el('status').textContent, '等待面试官回复超时');
    assert.equal(requests().length, 2);
    assert.equal(ui.track.enabled, false);
    const original = requests().at(-1);
    ui.el('retry-reply').onclick();
    ui.el('retry-reply').onclick();
    const cancels = ui.sent.filter(event => event.type === 'response.cancel');
    assert.equal(cancels.length, 1);
    assert.equal(requests().length, 2);
    ui.event('error', {error:{code:'response_cancel_not_active',event_id:cancels[0].event_id}});
    const retry = requests().at(-1);
    assert.equal(requests().length, 3);
    assert.notEqual(retry.event_id, original.event_id);
    ui.event('response.created', {response:{id:'original',metadata:original.response.metadata}});
    ui.event('response.output_audio.delta', {response_id:'original',delta:'AAAAAA=='});
    ui.event('response.output_audio_transcript.done', {response_id:'original',item_id:'old',transcript:'Late stale answer'});
    ui.event('response.done', {response:{id:'original',metadata:original.response.metadata,status:'completed',
      output:[{type:'message',role:'assistant',id:'old'}]}});
    ui.event('response.output_audio_transcript.done', {response_id:'greeting',item_id:'stale-greeting',transcript:'Late greeting'});
    assert.equal(ui.nodes.length, 1, 'the old reply was silent on the client');
    assert.equal(ui.track.enabled, false);
    assert.ok(ui.sent.some(event => event.type === 'conversation.item.delete' && event.item_id === 'old'));
    ui.event('response.created', {response:{id:'retry',metadata:retry.response.metadata}});
    ui.event('response.output_audio.delta', {response_id:'retry',event_id:'audio-retry',delta:'AAAAAA=='});
    ui.event('response.output_audio.delta', {response_id:'retry',event_id:'audio-retry',delta:'AAAAAA=='});
    ui.event('response.output_audio_transcript.done', {response_id:'retry',item_id:'new',transcript:'Accepted reply'});
    ui.event('response.done', {response:{id:'retry',status:'completed'}});
    ui.nodes.at(-1).onended();
    assert.equal(ui.nodes.length, 2);
    assert.ok(ui.logs.some(log => log.phase === 'wait_timeout' && log.stage === 'creation'));
    const phases = ui.logs.filter(log => log.attempt === 2 && log.round === 1).map(log => log.phase);
    assert.deepEqual(phases, ['requested','created','first_audio_received','playback_scheduled','response_finished','playback_ended']);
    await endInterview(ui);
    assert.deepEqual(ui.results[0].turns.map(turn => turn.text), ['Question','Preserve this answer','Accepted reply']);
    assert.equal(ui.sent.filter(event => event.type === 'input_audio_buffer.commit').length, 0);
  } finally { ui.cleanup(); }
});

test('an unconfirmed cancellation blocks a new reply, and ending invalidates a late cancellation', async () => {
  const ui = await setup(false, 'zh', {controlDeadlines:true});
  const countRequests = () => ui.sent.filter(event => event.type === 'response.create').length;
  try {
    ui.event('input_audio_buffer.committed', {item_id:'u1'});
    ui.created('slow');
    ui.advance(15001);
    ui.el('retry-reply').onclick();
    ui.advance(5001);
    assert.equal(ui.el('status').textContent, '未能确认上一条回复已停止');
    assert.equal(ui.el('retry-reply').disabled, false);
    assert.equal(countRequests(), 2);
    const firstCancel = ui.sent.at(-1);
    ui.el('retry-reply').onclick();
    const secondCancel = ui.sent.at(-1);
    assert.notEqual(firstCancel.event_id, secondCancel.event_id);
    ui.event('error', {error:{code:'response_cancel_not_active',event_id:firstCancel.event_id}});
    assert.equal(countRequests(), 2);
    ui.event('conversation.item.input_audio_transcription.completed', {item_id:'u1',transcript:'Late candidate transcript'});
    const deliverLate = ui.channel.onmessage;
    await endInterview(ui);
    deliverLate({data:JSON.stringify({type:'response.done',response:{id:'slow',status:'cancelled'}})});
    assert.equal(countRequests(), 2);
    assert.equal(ui.results[0].turns.at(-1).text, 'Late candidate transcript');
  } finally { ui.cleanup(); }
});

test('a completed response with no audio can be retried without cancelling', async () => {
  const ui = await setup(false, 'en', {controlDeadlines:true});
  try {
    ui.event('input_audio_buffer.committed', {item_id:'u1'});
    ui.created('empty');
    ui.event('response.done', {response:{id:'empty',status:'completed'}});
    assert.equal(ui.el('status').textContent, 'No voice reply was received for this turn');
    ui.el('retry-reply').onclick();
    assert.equal(ui.sent.filter(event => event.type === 'response.create').length, 3);
    assert.equal(ui.sent.filter(event => event.type === 'response.cancel').length, 0);
  } finally { ui.cleanup(); }
});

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
    ui.created('follow-up');
    ui.event('response.output_audio.delta',{response_id:'follow-up',delta:'AAAAAA=='});
    ui.event('response.output_audio_transcript.done',{response_id:'follow-up',item_id:'a2',transcript:'Follow-up'});
    await endInterview(ui); assert.equal(ui.results.length,0);
    ui.event('conversation.item.input_audio_transcription.completed',{item_id:'u1',transcript:'My answer'});
    assert.deepEqual(ui.results[0].turns.map(t => t.text),['Question','My answer','Follow-up']);
    assert.equal(ui.results[0].incomplete,false);
    assert.equal(ui.track.stopped,true);
    await endInterview(ui); assert.equal(ui.results.length,1);
  } finally { ui.cleanup(); }
});

test('automatic mode requests one reply after VAD commit and preserves a mid-answer stop', async () => {
  const ui = await setup(false,'en');
  try {
    ui.audio(3000); ui.event('input_audio_buffer.speech_started',{item_id:'u1'});
    ui.event('input_audio_buffer.speech_stopped',{item_id:'u1'});
    ui.event('input_audio_buffer.committed',{item_id:'u1'});
    assert.equal(ui.sent.filter(x => x.type === 'response.create').length,2);
    ui.event('conversation.item.input_audio_transcription.completed',{item_id:'u1',transcript:'First answer'});
    ui.created('follow-up');
    ui.event('response.output_audio.delta',{response_id:'follow-up',delta:'AAAAAA=='});
    ui.event('response.done',{response:{id:'follow-up',status:'completed'}});
    ui.nodes.at(-1).onended(); await wait(370);
    ui.audio(3000); ui.event('input_audio_buffer.speech_started',{item_id:'u2'});
    await endInterview(ui);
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
    ui.created('follow-up');
    ui.event('response.output_audio.delta',{response_id:'follow-up',delta:'AAAAAA=='});
    ui.event('response.output_audio_transcript.delta', {response_id:'follow-up',item_id:'q2',event_id:'e3',delta:'Follow'});
    ui.event('response.output_audio_transcript.delta', {response_id:'follow-up',item_id:'q2',event_id:'e3',delta:'Follow'});
    ui.event('response.output_audio_transcript.done', {response_id:'follow-up',item_id:'q2',transcript:''});
    await endInterview(ui);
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
    ui.event('response.done',{response:{id:'greeting',status:'completed'}});
    await wait(370);
    assert.equal(ui.track.enabled, false);
  } finally { ui.cleanup(); }
});

test('late response completion cannot open mic for a newer response', async () => {
  const ui = await setup(false);
  try {
    ui.event('input_audio_buffer.committed', {item_id:'u1'});
    ui.created('new');
    ui.event('response.done', {response:{id:'greeting',status:'completed'}});
    await wait(370);
    assert.equal(ui.track.enabled, false);
    ui.event('response.output_audio.delta',{response_id:'new',delta:'AAAAAA=='});
    ui.event('response.done', {response:{id:'new',status:'completed'}});
    ui.nodes.at(-1).onended();
    await wait(370);
    assert.equal(ui.track.enabled, true);
  } finally { ui.cleanup(); }
});

test('every playback buffer must end and stale callbacks cannot resume capture', async () => {
  const ui = await setup(false);
  try {
    ui.event('input_audio_buffer.committed', {item_id:'u1'});
    ui.created('play');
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

const MINUTE = 60000;
const replies = ui => ui.sent.filter(event => event.response?.metadata?.interview_reply);
const qaRoutes = ui => ui.sent.filter(event => event.response?.metadata?.interview_qa_route);
const commit = (ui, id) => ui.event('input_audio_buffer.committed', {item_id:id});
const transcribe = (ui, id, transcript) => ui.event('conversation.item.input_audio_transcription.completed', {item_id:id, transcript});

function speak(ui, id, transcript) {
  ui.created(id);
  ui.event('response.output_audio.delta', {response_id:id, delta:'AAAAAA=='});
  ui.event('response.output_audio_transcript.done', {response_id:id, item_id:id, transcript});
  ui.event('response.done', {response:{id,status:'completed'}});
  return ui.nodes.at(-1);
}

function classify(ui, id, label) {
  const metadata = qaRoutes(ui).at(-1).response.metadata;
  ui.event('response.created', {response:{id,metadata}});
  ui.event('response.output_text.done', {response_id:id,text:label});
  ui.event('response.done', {response:{id,status:'completed'}});
}

async function openTimedRoom(ui, connectionDelay = 0) {
  await ui.el('start').onclick();
  ui.advance(connectionDelay);
  assert.equal(replies(ui).length, 0);
  ui.event('session.created', {session:{instructions:'Use the actual role context.'}});
  speak(ui, 'timed-opening', 'Please introduce yourself.').onended();
  ui.advance(350);
  assert.equal(ui.track.enabled, true);
}

for (const [length, buffer] of [[10,2], [20,3], [30,3], [40,3]]) {
  test(`${length}-minute simulation uses the RTC clock and completes the in-flight question and answer before Q&A`, async () => {
    const ui = await setup(false, 'en', {preconnect:true,controlAllTimers:true,targetMinutes:length});
    try {
      await openTimedRoom(ui, 9000);
      const cutoff = (length - buffer) * MINUTE;
      ui.advance(cutoff - 850);
      commit(ui, 'introduction');
      transcribe(ui, 'introduction', 'I am the candidate.');
      assert.equal(replies(ui).at(-1).response.metadata.interview_phase, 'interview');
      const question = speak(ui, 'followup', 'What did you learn?');
      ui.advance(600);
      assert.equal(replies(ui).length, 2, 'cutoff must not interrupt the current interviewer audio');
      question.onended(); ui.advance(350);
      assert.equal(ui.track.enabled, true, 'candidate can still answer the in-flight question');
      ui.event('input_audio_buffer.speech_started', {item_id:'answer'});
      ui.audio(3000); ui.advance(12000);
      assert.equal(replies(ui).length, 2, 'cutoff must not interrupt the candidate');
      ui.event('input_audio_buffer.speech_stopped', {item_id:'answer'});
      commit(ui, 'answer');
      assert.equal(replies(ui).at(-1).response.metadata.interview_phase, 'candidate_questions');
      assert.match(replies(ui).at(-1).response.instructions, /Transition naturally into candidate Q&A/);
      transcribe(ui, 'answer', 'I learned how to validate my work.');
      speak(ui, 'invite', 'What would you like to ask?').onended();
      ui.advance(350);
      await endInterview(ui);
      assert.deepEqual(ui.results[0].turns.map(turn => turn.phase), [
        'interview','interview','interview','interview','candidate_questions',
      ]);
      assert.equal(ui.results[0].target_minutes, length);
      assert.equal(ui.results[0].duration_seconds, Math.floor((cutoff + 12800) / 1000));
    } finally { ui.cleanup(); }
  });
}

test('simulation answers candidate questions and ends early after goodbye playback and late ASR', async () => {
  const ui = await setup(false, 'en', {preconnect:true,controlAllTimers:true,targetMinutes:10});
  try {
    await openTimedRoom(ui);
    ui.advance(8 * MINUTE - 350);
    commit(ui, 'final-interview-answer');
    speak(ui, 'invite', 'What would you like to ask?').onended();
    ui.advance(350);
    commit(ui, 'candidate-question');
    assert.equal(replies(ui).length, 2, 'wait for candidate ASR before routing Q&A');
    transcribe(ui, 'candidate-question', 'No, but could you tell me what the team does?');
    assert.equal(qaRoutes(ui).at(-1).response.conversation, 'none');
    assert.match(qaRoutes(ui).at(-1).response.input[0].content[0].text, /what the team does/);
    classify(ui, 'question-route', 'QUESTION');
    assert.match(replies(ui).at(-1).response.instructions, /questions the candidate actually asked/);
    assert.match(replies(ui).at(-1).response.instructions, /actual role context/);
    speak(ui, 'candidate-reply', 'The role context does not specify what this team does.').onended();
    ui.advance(350);
    commit(ui, 'candidate-done');
    transcribe(ui, 'candidate-done', 'I have no more questions, thank you.');
    classify(ui, 'finished-route', 'FINISHED');
    assert.equal(replies(ui).at(-1).response.metadata.interview_phase, 'closing');
    ui.created('goodbye');
    ui.event('response.output_item.added', {response_id:'goodbye',item:{id:'goodbye-item',type:'message',role:'assistant'}});
    ui.event('response.output_audio.delta', {response_id:'goodbye',item_id:'goodbye-item',delta:'AAAAAA=='});
    ui.event('response.done', {response:{id:'goodbye',status:'completed'}});
    assert.equal(ui.el('stop-playback').hidden,true);
    assert.equal(ui.track.enabled,false);
    assert.equal(ui.results.length,0);
    ui.nodes.at(-1).onended();
    assert.equal(ui.results.length,0,'wait for the final interview ASR after playing the goodbye');
    ui.advance(1000);
    transcribe(ui, 'final-interview-answer', 'The delayed transcript.');
    assert.equal(ui.results.length,0,'wait for the known farewell transcript after late candidate ASR');
    ui.event('response.output_audio_transcript.done', {response_id:'goodbye',item_id:'goodbye-item',
      transcript:'Thanks for taking part. The mock interview is complete.'});
    assert.equal(ui.results[0].incomplete,false);
    assert.equal(ui.results[0].reason,'ended');
    assert.equal(ui.results[0].duration_seconds,480,'transcription drain is outside spoken duration');
    assert.deepEqual(ui.results[0].turns.map(turn => turn.phase), [
      'interview','interview','candidate_questions','candidate_questions','candidate_questions','candidate_questions','closing',
    ]);
    assert.equal(replies(ui).filter(reply => /Transition naturally/.test(reply.response.instructions || '')).length,1);
    assert.equal(ui.track.stopped,true);
    ui.advance(10 * MINUTE);
    assert.equal(ui.results.length,1);
  } finally { ui.cleanup(); }
});

for (const [language, invitation] of [
  ['en', 'Before we wrap up, what questions do you have for me?'],
  ['zh', '我的问题问完了，你有什么想了解的吗？'],
]) {
  test(`the clock honours an early ${language} invitation already heard by the candidate`, async () => {
    const ui = await setup(false, language, {preconnect:true,controlAllTimers:true,targetMinutes:10});
    try {
      await openTimedRoom(ui);
      commit(ui, 'intro');
      transcribe(ui, 'intro', 'I look forward to speaking with you.');
      ui.created('early-invitation');
      ui.event('response.output_audio.delta', {response_id:'early-invitation',item_id:'early-invite-item',delta:'AAAAAA=='});
      ui.event('response.done', {response:{id:'early-invitation',status:'completed',output:[{
        id:'early-invite-item',type:'message',role:'assistant',content:[{type:'output_audio',transcript:invitation}],
      }]}});
      ui.nodes.at(-1).onended();
      ui.advance(8 * MINUTE + 12000);
      assert.equal(replies(ui).length,2,'do not send a second invitation at the reserved Q&A time');
      commit(ui, 'candidate-done');
      transcribe(ui, 'candidate-done', 'I have no questions, thank you.');
      classify(ui, 'early-finish-route', 'FINISHED');
      speak(ui, 'goodbye', 'The mock interview is complete.').onended();
      assert.equal(ui.results[0].incomplete,false);
      assert.deepEqual(ui.results[0].turns.map(turn => turn.phase), [
        'interview','interview','candidate_questions','candidate_questions','closing',
      ]);
    } finally { ui.cleanup(); }
  });
}

test('deadline waits for live manual speech, answers the last question, and closes without reopening the mic', async () => {
  const ui = await setup(true, 'en', {preconnect:true,controlAllTimers:true,targetMinutes:10});
  try {
    await openTimedRoom(ui);
    ui.advance(8 * MINUTE - 350);
    commit(ui, 'introduction');
    transcribe(ui, 'introduction', 'I am the candidate.');
    speak(ui, 'invite', 'What would you like to ask?').onended();
    ui.advance(2 * MINUTE - 500);
    for (let i = 0; i < 8; i++) {
      ui.audio(3000); ui.advance(4000);
    }
    assert.equal(ui.el('talk').disabled,false);
    assert.equal(replies(ui).length,2,'continued speech extends the silence grace');
    await ui.el('talk').onclick();
    assert.equal(ui.sent.at(-1).type,'input_audio_buffer.commit');
    commit(ui, 'last-question');
    transcribe(ui, 'last-question', 'How are projects assigned?');
    classify(ui, 'last-route', 'QUESTION');
    const answer = speak(ui, 'last-reply', 'I do not have the project assignment details.');
    assert.equal(replies(ui).length,3);
    answer.onended();
    assert.equal(ui.el('talk').disabled,true);
    assert.equal(replies(ui).at(-1).response.metadata.interview_phase,'closing');
    speak(ui, 'goodbye', 'The mock interview is complete.').onended();
    assert.equal(ui.results[0].reason,'ended');
    assert.ok(ui.results[0].duration_seconds > 630);
    assert.equal(ui.track.stopped,true);
  } finally { ui.cleanup(); }
});

test('Q&A keeps listening through a hesitation and answers a stated final question before an early close', async () => {
  const ui = await setup(false, 'en', {preconnect:true,controlAllTimers:true,targetMinutes:10});
  try {
    await openTimedRoom(ui);
    ui.advance(8 * MINUTE - 350);
    commit(ui, 'introduction');
    transcribe(ui, 'introduction', 'I am the candidate.');
    speak(ui, 'invite', 'What would you like to ask?').onended();
    ui.advance(350);
    commit(ui, 'hesitation');
    transcribe(ui, 'hesitation', 'Let me think for a second.');
    classify(ui, 'hesitation-route', 'CONTINUE');
    ui.advance(350);
    assert.equal(ui.track.enabled,true);
    assert.equal(replies(ui).length,2);
    commit(ui, 'final-qa');
    transcribe(ui, 'final-qa', 'One last question: how does the team work with designers?');
    classify(ui, 'last-question-route', 'QUESTION_AND_FINISHED');
    assert.equal(replies(ui).at(-1).response.metadata.interview_phase,'candidate_questions');
    speak(ui, 'last-qa-reply', 'The role context does not specify how design collaboration is handled.').onended();
    assert.equal(replies(ui).at(-1).response.metadata.interview_phase,'closing');
    speak(ui, 'goodbye', 'The mock interview is complete.').onended();
    assert.equal(ui.results[0].reason,'ended');
    assert.ok(ui.results[0].duration_seconds < 600);
  } finally { ui.cleanup(); }
});

test('silence transitions into Q&A, then triggers a spoken close after the deadline grace', async () => {
  const ui = await setup(false, 'en', {preconnect:true,controlAllTimers:true,targetMinutes:10});
  try {
    assert.equal(ui.el('interview-countdown').hidden,true);
    await openTimedRoom(ui);
    assert.equal(ui.el('interview-countdown').hidden,false);
    assert.equal(ui.el('interview-countdown').textContent,'Time left 10:00');
    ui.advance(1000);
    assert.equal(ui.el('interview-countdown').textContent,'Time left 09:59');
    assert.equal(ui.el('interview-timing-note').hidden,true);
    ui.advance(8 * MINUTE + 10000 - 1350);
    await Promise.resolve(); await Promise.resolve();
    speak(ui, 'invite', 'What would you like to ask?').onended();
    ui.advance(2 * MINUTE - 10000 + 9999);
    assert.equal(replies(ui).length,2);
    assert.equal(ui.el('interview-countdown').textContent,'Time left 00:00');
    assert.equal(ui.el('interview-timing-note').hidden,false);
    assert.match(ui.el('interview-timing-note').textContent,/Finishing the current turn/);
    ui.advance(1); await Promise.resolve(); await Promise.resolve();
    assert.equal(replies(ui).at(-1).response.metadata.interview_phase,'closing');
    assert.equal(ui.sent.filter(event => event.type === 'input_audio_buffer.commit').length,0);
    speak(ui, 'goodbye', 'The mock interview is complete.').onended();
    assert.equal(ui.results[0].duration_seconds,610);
    assert.equal(ui.results[0].incomplete,false);
    assert.equal(ui.el('interview-countdown').hidden,true);
  } finally { ui.cleanup(); }
});

test('Q&A classification timeout and voice retry preserve the candidate question without duplicate commits', async () => {
  const ui = await setup(false, 'en', {preconnect:true,controlAllTimers:true,targetMinutes:10});
  try {
    await openTimedRoom(ui);
    ui.advance(8 * MINUTE - 350);
    commit(ui, 'intro');
    transcribe(ui, 'intro', 'I look forward to speaking with you.');
    speak(ui, 'invite', 'What would you like to ask?').onended();
    ui.advance(350);
    commit(ui, 'question');
    transcribe(ui, 'question', 'What is the reporting structure?');
    ui.advance(8000);
    assert.equal(replies(ui).length,3);
    classify(ui, 'late-classifier', 'FINISHED');
    assert.equal(replies(ui).length,3,'ignore a delayed classifier after fallback');
    ui.created('failed-reply');
    ui.event('response.done', {response:{id:'failed-reply',status:'completed'}});
    ui.el('retry-reply').onclick();
    assert.equal(replies(ui).length,4);
    assert.equal(replies(ui).at(-1).response.instructions, replies(ui).at(-2).response.instructions);
    speak(ui, 'retried-reply', 'I do not have details on the reporting structure.').onended();
    await endInterview(ui);
    assert.ok(ui.results[0].turns.some(turn => turn.text === 'What is the reporting structure?'));
    assert.equal(ui.sent.filter(event => event.type === 'input_audio_buffer.commit').length,0);
  } finally { ui.cleanup(); }
});

for (const disruption of ['manual end', 'disconnect', 'stalled playback']) {
  test(`timed closing after ${disruption} preserves one snapshot`, async () => {
    const ui = await setup(false, 'en', {preconnect:true,controlAllTimers:true,targetMinutes:10});
    try {
      await openTimedRoom(ui);
      ui.advance(8 * MINUTE - 350);
      commit(ui, 'last-interview-answer');
      ui.event('conversation.item.input_audio_transcription.delta',
        {item_id:'last-interview-answer', delta:'I validated the available batches'});
      speak(ui, 'invite', 'What would you like to ask?').onended();
      ui.advance(350);
      commit(ui, 'finish-request');
      transcribe(ui, 'finish-request', 'No more questions, thank you.');
      // Exercise failure of the out-of-band routing response too.
      ui.event('error', {error:{event_id:qaRoutes(ui).at(-1).event_id}});
      assert.equal(replies(ui).at(-1).response.metadata.interview_phase, 'closing');
      const delayedPlayback = speak(ui, 'goodbye', 'The mock interview is complete.').onended;
      assert.equal(ui.results.length, 0);
      if (disruption === 'manual end') {
        await endInterview(ui);
        assert.equal(ui.results.length, 0);
        ui.advance(3000);
        transcribe(ui, 'last-interview-answer', 'I validated the available batches against the control group.');
        assert.equal(ui.results[0].incomplete, false);
        assert.equal(ui.results[0].reason, 'ended');
      } else {
        if (disruption === 'disconnect') ui.channel.onclose();
        else ui.advance(31000);
        assert.equal(ui.results[0].incomplete, true);
        assert.equal(ui.results[0].reason, 'interrupted');
        assert.equal(ui.results[0].turns.find(turn => turn.item_id === 'last-interview-answer').final, false);
      }
      assert.match(ui.results[0].turns[1].text, /validated the available batches/);
      delayedPlayback();
      await endInterview(ui);
      ui.advance(10 * MINUTE);
      assert.equal(ui.results.length, 1);
    } finally { ui.cleanup(); }
  });
}

test('training ignores an injected simulation clock and keeps its existing terminal shape', async () => {
  const ui = await setup(true, 'en', {preconnect:true,controlAllTimers:true,targetMinutes:10,training:true});
  try {
    await openTimedRoom(ui);
    ui.advance(40 * MINUTE);
    assert.equal(replies(ui).length,1);
    assert.equal(ui.track.enabled,true);
    assert.equal(ui.results.length,0);
    assert.equal(ui.el('interview-countdown').hidden,true);
    await endInterview(ui);
    assert.equal(ui.results[0].duration_seconds,undefined);
    assert.equal(ui.results[0].target_minutes,undefined);
    assert.equal(ui.results[0].turns[0].phase,undefined);
  } finally { ui.cleanup(); }
});

for (const [code, reason, zh, en] of [
  ['credit_balance_exhausted','quota','额度不足','insufficient quota'],
  ['insufficient_quota','quota','额度不足','insufficient quota'],
  ['rate_limit_exceeded','rate_limit','请求较多','Too many voice requests'],
  ['model_not_found','access','服务权限','check access'],
  ['server_error','service','暂时不可用','temporarily unavailable'],
  ['invalid_api_key','expired','失效','no longer valid'],
]) {
  for (const language of ['zh','en']) test(`voice failure ${code} is actionable in ${language} and releases the mic`, async () => {
    const ui = await setup(false, language, {preconnect:true});
    try {
      await ui.el('start').onclick();
      ui.event('error',{error:{code,message:'private data must never be displayed'}});
      assert.equal(ui.failures[0].reason,reason);
      assert.ok(ui.el('status').textContent.includes(language === 'zh' ? zh : en));
      assert.ok(!ui.el('status').textContent.includes('private data'));
      assert.equal(ui.track.stopped,true);
      assert.equal(ui.el('start').disabled,true);
      assert.equal(ui.results.length,0);
      assert.equal(ui.sent.length,0,'do not send automatic response retries');
      await endInterview(ui);
      assert.equal(ui.results[0].reason,'cancelled');
    } finally { ui.cleanup(); }
  });
}

test('quota failure inside a response preserves existing answers and releases the mic', async () => {
  const ui = await setup(false,'en');
  try {
    ui.event('conversation.item.input_audio_transcription.completed',{item_id:'quota-answer',transcript:'Preserve my answer'});
    ui.event('response.done',{response:{id:'quota-reply',status:'failed',status_details:{error:{code:'credit_balance_exhausted'}}}});
    assert.equal(ui.failures[0].reason,'quota');
    assert.equal(ui.results[0].reason,'interrupted');
    assert.ok(ui.results[0].turns.some(turn=>turn.text==='Preserve my answer'));
    assert.equal(ui.track.stopped,true);
  } finally { ui.cleanup(); }
});
