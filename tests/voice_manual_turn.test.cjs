// Run with node tests/voice_manual_turn.test.cjs. Exercise the actual embedded JS.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const source = fs.readFileSync(path.join(__dirname, '..', 'voice_component.py'), 'utf8');
const js = source.split('_JS = r"""')[1].split('"""')[0]
  .replace('export default function(component)', 'return function(component)');

class Element {
  constructor() { this.children = []; this.dataset = {}; this.classList = {toggle() {}}; }
  appendChild(child) { this.children.push(child); }
  remove() { this.removed = true; }
  setPointerCapture() {}
  querySelector(query) {
    if (query === '.empty') return this.empty && !this.empty.removed ? this.empty : null;
    if (query.startsWith('[data-key=')) return this.children.find(c => c.dataset?.key === query.slice(11, -2)) || null;
    return null;
  }
}

async function main() {
  const els = Object.fromEntries(['start', 'stop', 'mute', 'talk', 'hint', 'status', 'dot', 'captions', 'remote']
    .map(name => [name, new Element()]));
  els.captions.empty = new Element();
  els.remote.play = () => Promise.resolve();
  const parent = {querySelector(query) {
    if (query === '.empty' || query.startsWith('[data-key=')) return els.captions.querySelector(query);
    return els[query.slice(1)];
  }};
  const document = {createElement: () => new Element(), createTextNode: text => ({text})};
  const sent = []; let channel;
  const track = {enabled: true, stop() {}};
  const navigator = {mediaDevices: {async getUserMedia() { return {getTracks: () => [track], getAudioTracks: () => [track]}; }}};
  class PC {
    addTrack() {}
    createDataChannel() { channel = {readyState:'open', send: value => sent.push(JSON.parse(value)), close() {}}; return channel; }
    async createOffer() { return {sdp:'offer'}; }
    async setLocalDescription() {}
    async setRemoteDescription() {}
    close() {}
  }
  const factory = new Function('document', 'navigator', 'RTCPeerConnection', 'fetch', 'CSS', js)(
    document, navigator, PC, async () => ({ok:true, text:async () => 'answer'}), {escape: s => s}
  );
  let result;
  factory({data:{client_secret:'test', model:'test', push_to_talk:true}, parentElement:parent,
    setStateValue:(key, value) => { if (key === 'result') result = value; }});
  assert.equal(els.talk.hidden, false);
  assert.equal(els.talk.textContent, '完成回答');
  els.start.onclick();
  await new Promise(resolve => setTimeout(resolve, 10));
  assert.equal(track.enabled, false, 'microphone must be off before the interviewer finishes');
  channel.onopen();
  assert.equal(els.talk.disabled, true, 'cannot speak while opening is being generated');
  const event = value => channel.onmessage({data:JSON.stringify(value)});
  event({type:'response.created'});
  event({type:'output_audio_buffer.started'});
  event({type:'response.done'});
  assert.equal(els.talk.disabled, true, 'cannot speak while the audio is still playing');
  event({type:'output_audio_buffer.stopped'});
  assert.equal(els.talk.disabled, true, 'wait for the listening state');
  await new Promise(resolve => setTimeout(resolve, 550));
  assert.equal(sent.at(-1).type, 'input_audio_buffer.clear');
  assert.equal(track.enabled, false, 'wait for clear acknowledgement before opening microphone');
  event({type:'input_audio_buffer.cleared'});
  assert.equal(track.enabled, true, 'microphone opens automatically after playback');
  assert.equal(els.talk.disabled, false);
  await new Promise(resolve => setTimeout(resolve, 450));
  els.talk.onclick();
  assert.equal(track.enabled, false, 'clicking complete immediately closes microphone');
  assert.equal(els.talk.disabled, true, 'cannot begin another answer while committing');
  await new Promise(resolve => setTimeout(resolve, 400));
  assert.equal(sent.at(-1).type, 'input_audio_buffer.commit');
  event({type:'input_audio_buffer.committed'});
  assert.equal(sent.at(-1).type, 'response.create', 'respond only after commit succeeds');
  event({type:'response.created'});
  event({type:'output_audio_buffer.started'});
  event({type:'response.done'});
  event({type:'output_audio_buffer.stopped'});
  await new Promise(resolve => setTimeout(resolve, 550));
  event({type:'input_audio_buffer.cleared'});
  assert.equal(els.talk.disabled, false);

  const sentBeforeShort = sent.filter(x => x.type === 'input_audio_buffer.commit').length;
  els.talk.onclick();
  await new Promise(resolve => setTimeout(resolve, 400));
  assert.equal(sent.filter(x => x.type === 'input_audio_buffer.commit').length, sentBeforeShort, 'short presses are not submitted');
  assert.equal(track.enabled, false);
  els.stop.onclick();
  assert.ok(result && Array.isArray(result.turns), 'ending still submits the transcript');
  const englishSent = []; let englishChannel;
  const englishEls = Object.fromEntries(['start', 'stop', 'mute', 'talk', 'hint', 'status', 'dot', 'captions', 'remote'].map(name => [name, new Element()]));
  englishEls.captions.empty = new Element(); englishEls.remote.play = () => Promise.resolve();
  const englishParent = {querySelector(query) { return query === '.empty' ? englishEls.captions.querySelector(query) : englishEls[query.slice(1)]; }};
  class EnglishPC extends PC { createDataChannel() { englishChannel = {readyState:'open', send: value => englishSent.push(JSON.parse(value)), close() {}}; return englishChannel; } }
  const englishFactory = new Function('document', 'navigator', 'RTCPeerConnection', 'fetch', 'CSS', js)(document, navigator, EnglishPC, async () => ({ok:true, text:async () => 'answer'}), {escape: s => s});
  englishFactory({data:{client_secret:'test', model:'test', language:'en', push_to_talk:true}, parentElement:englishParent, setStateValue() {}});
  assert.equal(englishEls.start.textContent, 'Start interview');
  assert.equal(englishEls.talk.textContent, 'Finish answer');
  englishEls.start.onclick();
  await new Promise(resolve => setTimeout(resolve, 10));
  englishChannel.onopen();
  assert.match(englishSent.at(-1).response.instructions, /Speak only English/);
  englishEls.stop.onclick();
  console.log('Manual end-of-answer and English opening behavior passed.');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
