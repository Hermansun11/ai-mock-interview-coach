"""Streamlit v2 component for OpenAI Realtime WebSocket voice interviews."""

import streamlit as st

_HTML = """
<div class="voice-shell">
  <div class="voice-top">
    <div class="orb"><span></span><span></span><span></span></div>
    <div><div class="eyebrow">REALTIME INTERVIEW</div><strong id="status">准备就绪</strong></div>
    <div class="status-pill"><i id="dot"></i><span>语音连接</span></div>
  </div>
  <div class="controls">
    <button id="start">开始面试</button>
    <button id="mute" class="ghost" disabled>静音</button>
    <button id="talk" class="talk" disabled hidden>完成回答</button>
    <button id="stop" class="danger" disabled>结束</button>
    <button id="stop-playback" class="ghost" hidden>停止播放</button>
  </div>
  <div id="recovery" hidden>
    <button id="retry" class="ghost">重投转写</button>
    <button id="download" class="ghost">下载本地转写</button>
  </div>
  <div id="hint">开始时浏览器会请求麦克风权限。使用外放时，AI 说话期间会自动暂停麦克风，避免回声触发重复回答。</div>
  <div id="captions" aria-live="polite"><div class="empty">对话字幕将在这里实时出现</div></div>
</div>
"""

_CSS = """
.voice-shell{font-family:Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;border:1px solid #e7eaf0;border-radius:18px;padding:20px;background:linear-gradient(145deg,#fff,#fafaff);box-shadow:0 16px 38px rgba(31,38,57,.06);color:#172033}
.voice-top{display:flex;align-items:center;gap:12px}.voice-top>div:nth-child(2){flex:1}.eyebrow{font-size:10px;letter-spacing:.14em;color:#8b91a2;font-weight:750;margin-bottom:3px}.voice-top strong{font-size:17px;letter-spacing:-.02em}
.orb{display:flex;align-items:center;justify-content:center;gap:3px;width:44px;height:44px;border-radius:14px;background:linear-gradient(145deg,#635bff,#8b5cf6);box-shadow:0 9px 20px rgba(99,91,255,.25)}.orb span{width:3px;border-radius:3px;background:#fff}.orb span:nth-child(1){height:9px}.orb span:nth-child(2){height:18px}.orb span:nth-child(3){height:12px}
.status-pill{display:flex!important;flex:none!important;align-items:center;gap:7px;padding:7px 10px;border:1px solid #e7eaf0;border-radius:999px;color:#777f91;font-size:11px;background:#fff}#dot{display:block;width:7px;height:7px;border-radius:50%;background:#aab0bd}#dot.live{background:#20b26b;box-shadow:0 0 0 4px rgba(32,178,107,.12)}
.controls{display:flex;gap:9px;flex-wrap:wrap;margin-top:18px}button{border:0;border-radius:10px;padding:10px 17px;font-weight:680;cursor:pointer;background:linear-gradient(135deg,#635bff,#7568ff);color:#fff;transition:.18s ease;box-shadow:0 6px 14px rgba(99,91,255,.16)}button:hover:not(:disabled){transform:translateY(-1px)}button.ghost{background:#fff;color:#4c556b;border:1px solid #dfe3eb;box-shadow:none}button.danger{background:#fff;color:#d04444;border:1px solid #f0dada;box-shadow:none}button:disabled{opacity:.42;cursor:not-allowed;transform:none}
#hint{color:#8a91a1;font-size:12px;margin-top:11px}#captions{white-space:pre-wrap;min-height:105px;max-height:245px;overflow:auto;margin-top:17px;padding:4px 14px;border:1px solid #eceef3;border-radius:13px;background:#f9fafc;font-size:13px;line-height:1.6}.empty{text-align:center;color:#a1a7b3;padding:36px 8px}.caption{width:fit-content;max-width:84%;margin:10px 0;padding:9px 12px;border:1px solid #e9ebf1;border-radius:12px;background:#fff}.caption.candidate{margin-left:auto;background:#eeefff;border-color:#e1e2ff}.caption b{display:block;color:#554de5;margin-bottom:2px;font-size:11px}.caption.candidate b{color:#635bff}
button.talk{touch-action:none;user-select:none;-webkit-user-select:none}button.talk.recording{background:#c53030;box-shadow:0 0 0 4px rgba(197,48,48,.15)}[hidden]{display:none!important}
@media(max-width:600px){.voice-shell{padding:15px}.status-pill{display:none!important}.controls button{flex:1}.voice-top strong{font-size:15px}}
"""

_JS = r"""
export default function(component) {
  const { data, setStateValue, parentElement } = component;
  const start = parentElement.querySelector('#start');
  const stop = parentElement.querySelector('#stop');
  const stopPlayback = parentElement.querySelector('#stop-playback');
  const mute = parentElement.querySelector('#mute');
  const talk = parentElement.querySelector('#talk');
  const hint = parentElement.querySelector('#hint');
  const status = parentElement.querySelector('#status');
  const dot = parentElement.querySelector('#dot');
  const captions = parentElement.querySelector('#captions');
  const recovery = parentElement.querySelector('#recovery');
  const retry = parentElement.querySelector('#retry');
  const download = parentElement.querySelector('#download');
  // Keep unacknowledged terminal snapshots across mounts in this page only.
  const outbox = globalThis[Symbol.for('mockmate.voice.outbox')] ??= new Map();
  const attemptId = data.attempt_id;
  let terminal = attemptId ? outbox.get(attemptId) : null;
  const english = data?.language === 'en';
  const t = (zh, en) => english ? en : zh;
  start.textContent = t('开始面试', 'Start interview');
  stop.textContent = t('取消语音准备', 'Cancel voice setup');
  stopPlayback.textContent = t('停止播放', 'Stop playback');
  stopPlayback.hidden = true;
  retry.textContent = t('重投转写', 'Retry transcript delivery');
  download.textContent = t('下载本地转写', 'Download local transcript');
  stop.disabled = false;
  mute.textContent = t('静音', 'Mute');
  talk.textContent = t('完成回答', 'Finish answer');
  status.textContent = t('准备就绪', 'Ready');
  const emptyCaption = parentElement.querySelector('.empty');
  if (emptyCaption) emptyCaption.textContent = t('对话字幕将在这里实时出现', 'Live captions will appear here');
  const statusLabel = parentElement.querySelector('.status-pill span');
  if (statusLabel) statusLabel.textContent = t('语音连接', 'Voice connection');
  hint.textContent = t('开始时浏览器会请求麦克风权限。使用外放时，AI 说话期间会自动暂停麦克风，避免回声触发重复回答。', 'Your browser will request microphone access. The microphone is paused while the interviewer speaks to reduce echo.');
  let socket, stream, context, mic, microphone, timer, connectTimer, finishTimer, commitTimer;
  let busy = false, listening = false, muted = false, committing = false;
  let ending = false, closed = false, speechDetected = false, voiced = false, sessionStarted = false;
  let flushing = null, captureId = 0, audioSamples = 0, playbackEnd = 0, incomplete = false;
  let responseId = null;
  const completedResponses = new Set();
  const playing = new Set(), pending = new Set(), seenCommits = new Set(), byId = new Map();
  const transcriptEvents = new Set();
  const turns = (terminal?.snapshot.turns || data.initial_turns || []).map(turn => ({...turn}));
  const manual = Boolean(data.push_to_talk);
  talk.hidden = !manual; mute.hidden = manual;
  hint.textContent = manual
    ? t('面试官说完后自动聆听。点击“完成回答”后显示本轮转写。', 'Listening starts after the interviewer finishes. Click Finish answer to transcribe your turn.')
    : t('回答结束后显示本轮文字。面试官说话期间麦克风会暂停。', 'Your transcript appears after each answer. The microphone pauses while the interviewer speaks.');

  function state(live, label) {
    status.textContent = label;
    dot.classList.toggle('live', live);
  }
  function send(type, fields = {}) {
    if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({type, ...fields}));
  }
  function turnFor(id, speaker) {
    if (byId.has(id)) return byId.get(id);
    const turn = {speaker, item_id:id, text:'', final:false, timestamp:new Date().toISOString()};
    turns.push(turn); byId.set(id, turn);
    return turn;
  }
  const rows = new Map();
  function render(turn) {
    let row = rows.get(turn);
    if (!row) {
      parentElement.querySelector('.empty')?.remove();
      row = document.createElement('div'); row.className = 'caption ' + turn.speaker;
      const label = document.createElement('b');
      label.textContent = turn.speaker === 'candidate' ? t('你', 'You') : t('AI 面试官', 'AI interviewer');
      row.appendChild(label); row.appendChild(document.createTextNode(''));
      captions.appendChild(row); rows.set(turn, row);
    }
    row.lastChild.textContent = turn.text
      ? turn.text + (!turn.final && terminal ? t('（转写未完成）',' (partial transcript)') : '')
      : t('正在转写…','Transcribing…');
    captions.scrollTop = captions.scrollHeight;
  }
  function finishTranscript(turn, value) {
    const transcript = (value || '').trim();
    if (transcript) { turn.text = transcript; turn.final = true; }
    else incomplete = true;
    if (turn.text) render(turn); else rows.get(turn)?.remove();
  }
  for (const row of captions.querySelectorAll('.caption')) row.remove();
  for (const turn of turns) render(turn);

  function canListen() {
    return sessionStarted && !ending && !closed && !busy && !committing && !playing.size && !muted;
  }
  function updateMic(requested) {
    const enabled = requested && canListen();
    if (listening !== enabled) {
      listening = enabled;
      captureId += 1;
      mic?.port.postMessage({type:enabled ? 'start' : 'pause', captureId});
    }
    const track = stream?.getAudioTracks()[0];
    if (track) track.enabled = enabled;
    talk.disabled = !manual || !enabled;
    talk.classList.toggle('recording', manual && enabled);
  }
  function beginListening() {
    clearTimeout(timer);
    if (!canListen()) return;
    const owner = socket;
    timer = setTimeout(() => {
      if (socket !== owner || !canListen()) return;
      updateMic(true);
      state(true, t('正在聆听','Listening'));
    }, 350);
  }
  function pauseAndFlush() {
    if (!listening || !mic) { updateMic(false); return Promise.resolve(); }
    const drainId = captureId;
    return new Promise(resolve => {
      flushing = {captureId:drainId, resolve};
      updateMic(false);
      mic.port.postMessage({type:'flush', captureId:drainId});
    });
  }
  function stopOutput() {
    for (const node of playing) { node.onended = null; node.stop(); node.disconnect(); }
    playing.clear();
    playbackEnd = context?.currentTime || 0;
    stopPlayback.hidden = true;
  }
  stopPlayback.onclick = () => {
    if (closed || busy || !playing.size) return;
    stopOutput();
    beginListening();
  };
  function commitAudio() {
    send('input_audio_buffer.commit');
    clearTimeout(commitTimer);
    commitTimer = setTimeout(() => fail(t('回答提交超时','Answer submission timed out')), 10000);
  }
  async function finishAnswer() {
    if (!manual || !listening || committing || ending) return;
    committing = true;
    await pauseAndFlush();
    if (closed) return;
    if (audioSamples < 2400 || !voiced) {
      send('input_audio_buffer.clear'); audioSamples = 0; voiced = false; committing = false;
      state(true, t('未收到清晰回答，请重新回答','No speech received. Please try again.'));
      if (ending) maybeFinish(); else beginListening();
      return;
    }
    state(true, t('正在提交回答…','Submitting answer…'));
    commitAudio();
  }
  // Capture the device at its native rate and send mono PCM16 in 40 ms frames.
  const processor = `
    class InterviewMic extends AudioWorkletProcessor {
      constructor() {
        super();
        this.active = false; this.frame = new Int16Array(960); this.count = 0;
        this.weight = 0; this.sum = 0;
        this.port.onmessage = ({data}) => {
          if (data.type === 'start') {
            this.captureId = data.captureId;
            this.active = true;
            return;
          }
          this.active = false;
          this.emit(); this.weight = 0; this.sum = 0;
          if (data.type === 'flush') this.port.postMessage({type:'flushed', captureId:data.captureId});
        };
      }
      emit() {
        if (!this.count) return;
        const pcm = this.frame.slice(0, this.count);
        this.port.postMessage({type:'pcm', captureId:this.captureId, pcm}, [pcm.buffer]); this.count = 0;
      }
      process(inputs) {
        const input = inputs[0]?.[0];
        if (this.active && input) {
          const width = sampleRate / 24000;
          for (const value of input) {
            let remaining = 1;
            while (remaining > 1e-8) {
              const part = Math.min(remaining, width - this.weight);
              this.sum += value * part; this.weight += part; remaining -= part;
              if (this.weight >= width - 1e-8) {
                this.frame[this.count++] = Math.round(Math.max(-1, Math.min(1, this.sum / width)) * 32767);
                this.weight = 0; this.sum = 0;
                if (this.count === this.frame.length) this.emit();
              }
            }
          }
        }
        return true;
      }
    }
    registerProcessor('interview-mic', InterviewMic);
  `;
  function receiveMic({data: frame}) {
    if (frame.type === 'flushed') {
      if (flushing && frame.captureId === flushing.captureId) {
        const {resolve} = flushing; flushing = null; resolve();
      }
      return;
    }
    if (frame.type !== 'pcm' || closed || muted || socket?.readyState !== WebSocket.OPEN) return;
    const currentCapture = listening && canListen() && frame.captureId === captureId;
    const drainingCapture = flushing && frame.captureId === flushing.captureId;
    if (!currentCapture && !drainingCapture) return;
    const chunk = frame.pcm;
    if (socket.bufferedAmount > 512 * 1024) {
      fail(t('网络发送过慢','Audio upload could not keep up')); return;
    }
    audioSamples += chunk.length;
    if (!voiced) voiced = chunk.some(sample => Math.abs(sample) > 128);
    const bytes = new Uint8Array(chunk.buffer, chunk.byteOffset, chunk.byteLength);
    send('input_audio_buffer.append', {audio:btoa(String.fromCharCode(...bytes))});
  }
  function play(base64) {
    if (ending || !base64) return;
    if (!playing.size) { clearTimeout(timer); updateMic(false); }
    const raw = atob(base64);
    const pcm = context.createBuffer(1, raw.length / 2, 24000);
    const output = pcm.getChannelData(0);
    for (let i = 0; i < output.length; i++) {
      const value = raw.charCodeAt(i * 2) | (raw.charCodeAt(i * 2 + 1) << 8);
      output[i] = (value >= 32768 ? value - 65536 : value) / 32768;
    }
    const node = context.createBufferSource(); node.buffer = pcm; node.connect(context.destination);
    playing.add(node);
    stopPlayback.hidden = busy;
    const owner = context;
    playbackEnd = Math.max(context.currentTime, playbackEnd);
    node.onended = () => {
      if (closed || context !== owner || !playing.delete(node)) return;
      node.disconnect();
      if (!playing.size) { stopPlayback.hidden = true; beginListening(); }
    };
    node.start(playbackEnd); playbackEnd += pcm.duration;
  }
  function onEvent(event) {
    const id = event.item_id || event.item?.id;
    const eventResponseId = event.response_id || event.response?.id;
    if (event.event_id && (event.type === 'conversation.item.input_audio_transcription.delta'
      || event.type === 'response.output_audio_transcript.delta' || event.type === 'response.output_audio.delta')) {
      if (transcriptEvents.has(event.event_id)) return;
      transcriptEvents.add(event.event_id);
    }
    switch (event.type) {
      case 'session.created':
        if (sessionStarted || ending) break;
        sessionStarted = true;
        stop.textContent = t('结束','End interview');
        clearTimeout(connectTimer); busy = true; stop.disabled = false; mute.disabled = false;
        state(true,t('实时面试进行中','Interview in progress'));
        send('response.create', {response:{instructions:t('用简体中文简短问候候选人，请候选人做自我介绍。','Speak only English. Briefly greet the candidate and ask them to introduce themselves.')}});
        break;
      case 'input_audio_buffer.speech_started':
        speechDetected = true; break;
      case 'input_audio_buffer.speech_stopped':
        speechDetected = false; committing = true; updateMic(false); break;
      case 'input_audio_buffer.committed':
        if (!id || seenCommits.has(id)) break;
        seenCommits.add(id);
        clearTimeout(commitTimer);
        speechDetected = false; audioSamples = 0; voiced = false; committing = false;
        if (!byId.get(id)?.final) pending.add(id);
        render(turnFor(id, 'candidate'));
        if (!ending) {
          clearTimeout(timer); updateMic(false); busy = true;
          state(true,t('面试官正在思考…','The interviewer is thinking…'));
          if (manual) send('response.create');
        }
        maybeFinish(); break;
      case 'conversation.item.input_audio_transcription.delta': {
        if (!id) break;
        const turn = turnFor(id, 'candidate');
        if (turn.final) break;
        pending.add(id); turn.text += event.delta || '';
        if (turn.text) render(turn);
        break;
      }
      case 'conversation.item.input_audio_transcription.completed': {
        if (!id) break;
        const turn = turnFor(id, 'candidate');
        if (turn.final) break;
        finishTranscript(turn, event.transcript);
        pending.delete(id); maybeFinish(); break;
      }
      case 'conversation.item.input_audio_transcription.failed':
        if (!id || byId.get(id)?.final) break;
        pending.delete(id); incomplete = true;
        if (!byId.get(id)?.text) rows.get(byId.get(id))?.remove();
        hint.textContent = t('有一轮回答转写失败。','One answer could not be transcribed.');
        maybeFinish(); break;
      case 'response.created':
        if (ending) { send('response.cancel'); break; }
        if (eventResponseId && completedResponses.has(eventResponseId)) break;
        responseId = eventResponseId || responseId;
        busy = true; stopPlayback.hidden = true; clearTimeout(timer); updateMic(false); break;
      case 'response.output_audio.delta':
        if (eventResponseId && (completedResponses.has(eventResponseId) || (responseId && responseId !== eventResponseId))) break;
        play(event.delta); break;
      case 'response.output_audio_transcript.delta':
      case 'response.output_audio_transcript.done': {
        if (!id || (ending && !byId.has(id))) break;
        const turn = turnFor(id, 'interviewer');
        if (turn.final) break;
        if (event.type.endsWith('.done')) finishTranscript(turn, event.transcript);
        else {
          turn.text += event.delta || '';
          if (turn.text) render(turn);
        }
        break;
      }
      case 'response.done':
        if (eventResponseId) {
          if (completedResponses.has(eventResponseId)) break;
          completedResponses.add(eventResponseId);
          if (responseId && responseId !== eventResponseId) break;
        }
        responseId = null;
        busy = false; stopPlayback.hidden = !playing.size;
        if (event.response?.status === 'failed') { fail(t('语音回复失败','Voice response failed')); break; }
        beginListening(); break;
      case 'error':
        if (ending && event.error?.code === 'response_cancel_not_active') break;
        if (ending && event.error?.code === 'input_audio_buffer_commit_empty') {
          clearTimeout(commitTimer);
          committing = false; speechDetected = false; maybeFinish(); break;
        }
        fail(t('语音服务出错','Voice service error'), !sessionStarted ? 'handshake' : undefined);
        break;
    }
  }
  async function connect() {
    if (start.disabled || closed) return;
    start.disabled = true;
    if (credentialExpired()) {
      fail(t('语音凭据已过期','Voice credential expired'), 'expired');
      return;
    }
    let audioContext;
    let connectingSocket = false;
    try {
      if (!data.client_secret) throw new Error(t('请重新初始化语音连接','Initialize a new voice connection.'));
      state(false, t('正在连接麦克风…','Connecting microphone…'));
      audioContext = context = new AudioContext();
      await audioContext.resume();
      if (closed || context !== audioContext) return;
      const requested = await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true,autoGainControl:true}});
      if (closed || context !== audioContext) { requested.getTracks().forEach(track => track.stop()); return; }
      stream = requested;
      const inputTrack = stream.getAudioTracks()[0]; inputTrack.enabled = false;
      inputTrack.onended = () => {
        if (context === audioContext) fail(t('麦克风已断开','Microphone disconnected'));
      };
      const moduleUrl = URL.createObjectURL(new Blob([processor], {type:'text/javascript'}));
      try { await audioContext.audioWorklet.addModule(moduleUrl); } finally { URL.revokeObjectURL(moduleUrl); }
      if (closed || context !== audioContext) return;
      if (credentialExpired()) {
        fail(t('语音凭据已过期','Voice credential expired'), 'expired');
        return;
      }
      const worklet = mic = new AudioWorkletNode(context,'interview-mic');
      worklet.port.onmessage = event => { if (mic === worklet) receiveMic(event); };
      microphone = context.createMediaStreamSource(stream); microphone.connect(mic); mic.connect(context.destination);
      connectingSocket = true;
      const connection = socket = new WebSocket('wss://api.openai.com/v1/realtime?model=' + encodeURIComponent(data.model),
        ['realtime', 'openai-insecure-api-key.' + data.client_secret]);
      connection.onmessage = event => {
        if (closed || socket !== connection) return;
        try { onEvent(JSON.parse(event.data)); }
        catch { fail(t('语音服务出错','Voice service error'), 'handshake'); }
      };
      const disconnected = () => {
        if (socket === connection) fail(t('语音连接已关闭','Voice connection closed'), 'handshake');
      };
      connection.onclose = connection.onerror = disconnected;
      connectTimer = setTimeout(() => {
        if (!sessionStarted && socket === connection) fail(t('语音连接超时','Voice connection timed out'), 'handshake');
      }, 15000);
    } catch (err) {
      if (!closed && (!audioContext || context === audioContext)) {
        if (connectingSocket) {
          fail(t('无法建立语音连接','Could not establish voice connection'), 'handshake');
        } else if (['NotAllowedError', 'NotFoundError', 'NotReadableError', 'OverconstrainedError'].includes(err.name)) {
          fail(t('请检查麦克风权限或设备，再开始面试。','Check your microphone permission or device and try again.'));
        } else {
          fail(t('本地音频初始化失败，可重试。','Local audio setup failed. Try again.'));
        }
      }
    }
  }
  function credentialExpired() {
    return Number.isFinite(data.expires_at) && Date.now() >= data.expires_at * 1000;
  }
  function cleanup() {
    if (closed) return;
    closed = true; updateMic(false); clearTimeout(timer); clearTimeout(connectTimer); clearTimeout(finishTimer); clearTimeout(commitTimer);
    stream?.getTracks().forEach(track => { track.onended = null; track.stop(); });
    microphone?.disconnect(); mic?.disconnect(); mic?.port.close();
    stopOutput(); context?.close().catch(() => {});
    if (socket) { socket.onclose = socket.onerror = socket.onmessage = null; socket.close(); }
    flushing?.resolve(); flushing = null;
    stream = socket = context = microphone = mic = null;
    talk.disabled = mute.disabled = stop.disabled = true;
  }
  function deliver() {
    // Streamlit can suppress an identical widget value. Only delivery changes on retry.
    setStateValue('result', {...terminal.snapshot, delivery:++terminal.delivery});
  }
  function showTerminal() {
    const ack = data.acknowledgement;
    const confirmed = ['saved', 'cancelled'].includes(ack?.status) && (!terminal || ack.snapshot_id === terminal.snapshot.snapshot_id);
    start.disabled = stop.disabled = mute.disabled = talk.disabled = true;
    recovery.hidden = confirmed || !terminal;
    if (confirmed) {
      outbox.delete(attemptId);
      state(false, ack.status === 'cancelled' ? t('已取消语音准备','Voice setup cancelled') : t('转写已保存','Transcript saved'));
    } else {
      state(false, ack?.status === 'conflict'
        ? t('已有保存记录，请下载本地副本','A record already exists. Download the local copy.')
        : t('等待保存确认','Waiting for transcript confirmation'));
    }
  }
  function submit(reason = 'ended', sendNow = true) {
    if (closed || terminal) return;
    terminal = {
      delivery:0,
      snapshot:{
        interview_id:data.interview_id, attempt_id:attemptId, snapshot_id:attemptId,
        reason, turns:turns.filter(turn => turn.text.trim()).map(turn => ({...turn})),
        incomplete:incomplete || turns.some(turn => !turn.final), ended_at:new Date().toISOString()
      }
    };
    if (attemptId) outbox.set(attemptId, terminal);
    try { cleanup(); } finally {
      showTerminal();
      for (const turn of turns) if (turn.text) render(turn);
      if (sendNow) deliver();
    }
  }
  function fail(message, reason) {
    if (closed) return;
    incomplete = true;
    if (turns.length || ending || sessionStarted) submit('interrupted');
    else {
      cleanup();
      start.disabled = Boolean(reason);
      stop.disabled = false;
      state(false, message);
      if (reason) setStateValue('connection_failure', {
        interview_id:data.interview_id, attempt_id:attemptId, reason,
      });
    }
  }
  function maybeFinish() {
    if (ending && !closed && !flushing && !committing && !speechDetected && !pending.size) submit(sessionStarted || turns.length ? 'ended' : 'cancelled');
  }
  retry.onclick = () => { if (terminal) deliver(); };
  download.onclick = () => {
    if (!terminal) return;
    const text = terminal.snapshot.turns.map(turn => {
      const speaker = turn.speaker === 'candidate' ? t('你','You') : t('AI 面试官','AI interviewer');
      return speaker + (turn.final ? '' : t('（转写未完成）',' (partial transcript)')) + '\n' + turn.text;
    }).join('\n\n');
    const url = URL.createObjectURL(new Blob([text], {type:'text/plain;charset=utf-8'}));
    const link = document.createElement('a');
    link.href = url; link.download = 'interview-transcript.txt'; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  if (terminal || ['saved', 'cancelled'].includes(data.acknowledgement?.status)) {
    showTerminal();
    if (terminal && !data.acknowledgement && terminal.delivery === 0) queueMicrotask(deliver);
    return;
  }
  if (data.connection_failure) {
    start.disabled = true;
    state(false, t('请换发凭据后重试连接','Renew the credential to retry the connection'));
  } else start.disabled = false;
  start.onclick = () => {
    if (start.disabled) return;
    closed = false; incomplete = false; busy = false; playbackEnd = 0;
    return connect();
  };
  stop.onclick = async () => {
    if (ending || terminal) return;
    if (closed) closed = false;
    ending = true; stop.disabled = true; clearTimeout(timer);
    state(true,t('正在保存最后一轮转写…','Saving the final transcript…'));
    finishTimer = setTimeout(() => { incomplete = true; submit(); }, 2000);
    if (busy) send('response.cancel');
    if (listening) await pauseAndFlush();
    if (closed) return;
    if (!committing && (speechDetected || (voiced && audioSamples >= 2400))) {
      committing = true; commitAudio();
    }
    maybeFinish();
  };
  mute.onclick = () => {
    muted = !muted;
    if (muted) {
      clearTimeout(timer);
      updateMic(false);
      state(true, t('已静音','Muted'));
    } else beginListening();
    mute.textContent = muted ? t('取消静音','Unmute') : t('静音','Mute');
  };
  talk.onclick = finishAnswer;
  return () => {
    if (!closed && (sessionStarted || turns.length || ending)) {
      incomplete = true;
      submit('component_unmounted', false);
    } else cleanup();
  };
}
"""

_VOICE_COMPONENT = st.components.v2.component(
    "ai_mock_interview_realtime",
    html=_HTML,
    css=_CSS,
    js=_JS,
)


def realtime_voice_component(
    *, client_secret: str, model: str, interview_id: str, attempt_id: str,
    expires_at: int | None = None, connection_failure: str | None = None,
    acknowledgement: dict | None = None, push_to_talk: bool = False, language: str = "zh",
    initial_turns: list[dict] | None = None, key: str = "realtime_interview",
):
    return _VOICE_COMPONENT(
        data={
            "client_secret": client_secret, "model": model, "interview_id": interview_id, "attempt_id": attempt_id,
            "acknowledgement": acknowledgement, "expires_at": expires_at,
            "connection_failure": connection_failure, "push_to_talk": push_to_talk, "language": language,
            "initial_turns": initial_turns or [],
        },
        default={"result": None, "connection_failure": None},
        key=key,
        on_result_change=lambda: None,
        on_connection_failure_change=lambda: None,
        height=430,
    )
