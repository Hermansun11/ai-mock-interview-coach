"""Streamlit v2 component for OpenAI Realtime WebRTC voice interviews."""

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
  </div>
  <div id="hint">开始时浏览器会请求麦克风权限。使用外放时，AI 说话期间会自动暂停麦克风，避免回声触发重复回答。</div>
  <div id="captions" aria-live="polite"><div class="empty">对话字幕将在这里实时出现</div></div>
  <audio id="remote" autoplay></audio>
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
  const mute = parentElement.querySelector('#mute');
  const talk = parentElement.querySelector('#talk');
  const hint = parentElement.querySelector('#hint');
  const status = parentElement.querySelector('#status');
  const dot = parentElement.querySelector('#dot');
  const captions = parentElement.querySelector('#captions');
  const remote = parentElement.querySelector('#remote');
  const english = data?.language === 'en';
  const t = (zh, en) => english ? en : zh;
  start.textContent = t('开始面试', 'Start interview');
  stop.textContent = t('结束', 'End interview');
  mute.textContent = t('静音', 'Mute');
  talk.textContent = t('完成回答', 'Finish answer');
  status.textContent = t('准备就绪', 'Ready');
  const emptyCaption = parentElement.querySelector('.empty');
  if (emptyCaption) emptyCaption.textContent = t('对话字幕将在这里实时出现', 'Live captions will appear here');
  const statusLabel = parentElement.querySelector('.status-pill span');
  if (statusLabel) statusLabel.textContent = t('语音连接', 'Voice connection');
  hint.textContent = t('开始时浏览器会请求麦克风权限。使用外放时，AI 说话期间会自动暂停麦克风，避免回声触发重复回答。', 'Your browser will request microphone access. The microphone is paused while the interviewer speaks to reduce echo.');
  let pc = null, dc = null, stream = null, stopped = false, connecting = false;
  let aiPlaying = false, userMuted = false, resumeTimer = null, disconnectedTimer = null;
  const pushToTalk = Boolean(data?.push_to_talk);
  let pressing = false, pressReady = false, pressStarted = 0, awaitingClear = false;
  let awaitingCommit = false, assistantBusy = false, commitTimer = null, commitTimeout = null, listenTimer = null;
  talk.hidden = !pushToTalk; mute.hidden = pushToTalk;
  if (pushToTalk) hint.textContent = t('面试官说完后会自动开始聆听；请完整回答，然后点击“完成回答”。', 'Listening starts when the interviewer finishes. Give your full answer, then click Finish answer.');
  const turns = Array.isArray(data?.initial_turns) ? [...data.initial_turns] : [];
  for (const turn of turns) renderTurn(turn.speaker === 'candidate' ? t('你', 'You') : t('AI 面试官', 'AI interviewer'), turn.text, null);
  const partials = new Map();

  function state(value, text) {
    status.textContent = text;
    dot.classList.toggle('live', value === 'connected');
  }
  function renderTurn(speaker, text, key) {
    if (!text || !text.trim()) return;
    let el = key ? parentElement.querySelector(`[data-key="${CSS.escape(key)}"]`) : null;
    if (!el) {
      parentElement.querySelector('.empty')?.remove();
      el = document.createElement('div'); el.className = 'caption ' + (speaker === t('你', 'You') ? 'candidate' : 'interviewer');
      if (key) el.dataset.key = key;
      captions.appendChild(el);
    }
    el.textContent = '';
    const b = document.createElement('b'); b.textContent = speaker + '：'; el.appendChild(b);
    el.appendChild(document.createTextNode(text)); captions.scrollTop = captions.scrollHeight;
  }
  function saveTurn(speaker, text, event) {
    if (!text || !text.trim()) return;
    const turn = {speaker, text:text.trim(), timestamp:new Date().toISOString(), item_id:event.item_id || event.item?.id || ''};
    // Keep live turns inside the component. Sending every turn to Streamlit
    // reruns the Python script and unmounts this WebRTC connection.
    turns.push(turn);
  }
  function microphoneTrack() { return stream?.getAudioTracks?.()[0] || null; }
  function gateMicrophone(blocked) {
    const track = microphoneTrack();
    if (track) track.enabled = !blocked && !userMuted && (!pushToTalk || (pressing && pressReady));
  }
  function refreshTalk() {
    if (!pushToTalk) return;
    talk.disabled = !dc || dc.readyState !== 'open' || assistantBusy || aiPlaying || awaitingCommit || !pressReady;
    talk.classList.toggle('recording', pressing && pressReady);
    talk.textContent = pressing && !pressReady ? t('正在准备…', 'Preparing…') : t('完成回答', 'Finish answer');
  }
  function sendEvent(type) { if (dc?.readyState === 'open') dc.send(JSON.stringify({type})); }
  function cancelPress() {
    if (!pressing && !awaitingClear) return;
    pressing = false; pressReady = false; awaitingClear = false; gateMicrophone(true);
    sendEvent('input_audio_buffer.clear'); refreshTalk();
  }
  function scheduleListening() {
    if (!pushToTalk) return;
    if (listenTimer) clearTimeout(listenTimer);
    // Let loudspeaker playback finish before enabling the microphone.
    listenTimer = setTimeout(() => { listenTimer = null; beginPress(); }, 500);
  }
  function beginPress() {
    if (!pushToTalk || pressing || awaitingCommit || assistantBusy || aiPlaying || dc?.readyState !== 'open') return;
    pressing = true; pressReady = false; awaitingClear = true; gateMicrophone(true);
    sendEvent('input_audio_buffer.clear'); state('connected', t('正在准备聆听…', 'Preparing to listen…')); refreshTalk();
  }
  function endPress() {
    if (!pressing) return;
    const duration = pressReady ? Date.now() - pressStarted : 0;
    pressing = false; gateMicrophone(true); pressReady = false; awaitingClear = false;
    if (duration < 400) {
      sendEvent('input_audio_buffer.clear'); state('connected', t('回答时间太短，请重新回答', 'Answer was too short. Please try again.')); refreshTalk(); scheduleListening(); return;
    }
    awaitingCommit = true; state('connected', t('正在发送回答…', 'Sending answer…')); refreshTalk();
    // RTP audio and data events travel separately. Allow trailing audio packets
    // to arrive after disabling the track, then wait for the commit acknowledgement.
    commitTimer = setTimeout(() => {
      commitTimer = null; sendEvent('input_audio_buffer.commit');
      commitTimeout = setTimeout(() => {
        if (awaitingCommit) { awaitingCommit = false; state('connected', t('发送超时，请重新回答', 'Sending timed out. Please answer again.')); refreshTalk(); scheduleListening(); }
      }, 10000);
    }, 350);
  }
  function onEvent(event) {
    const id = event.item_id || event.item?.id || event.response_id || 'current';
    if (pushToTalk && event.type === 'input_audio_buffer.cleared' && awaitingClear && pressing) {
      awaitingClear = false; pressReady = true; pressStarted = Date.now(); gateMicrophone(false);
      state('connected', t('正在聆听，请说完后点击完成回答', 'Listening. Click Finish answer when you are done.')); refreshTalk();
    } else if (pushToTalk && event.type === 'input_audio_buffer.committed' && awaitingCommit) {
      awaitingCommit = false; if (commitTimeout) clearTimeout(commitTimeout); commitTimeout = null;
      assistantBusy = true; state('connected', t('面试官正在思考…', 'The interviewer is thinking…')); sendEvent('response.create'); refreshTalk();
    } else if (event.type === 'response.created') {
      assistantBusy = true; refreshTalk();
    } else if (event.type === 'output_audio_buffer.started') {
      if (listenTimer) clearTimeout(listenTimer); listenTimer = null;
      if (pushToTalk && pressing) cancelPress();
      aiPlaying = true; if (resumeTimer) clearTimeout(resumeTimer); gateMicrophone(true);
      refreshTalk();
    } else if (event.type === 'output_audio_buffer.stopped' || event.type === 'output_audio_buffer.cleared') {
      aiPlaying = false; if (resumeTimer) clearTimeout(resumeTimer);
      resumeTimer = setTimeout(() => gateMicrophone(false), 450);
      refreshTalk();
      if (pushToTalk && !assistantBusy) scheduleListening();
    } else if (event.type === 'response.done' || event.type === 'response.cancelled' || event.type === 'response.failed') {
      assistantBusy = false;
      if (!pushToTalk) { aiPlaying = false; if (resumeTimer) clearTimeout(resumeTimer); resumeTimer = setTimeout(() => gateMicrophone(false), 450); }
      refreshTalk();
      if (pushToTalk && !aiPlaying) scheduleListening();
    } else if (event.type === 'conversation.item.input_audio_transcription.delta') {
      const value = (partials.get('u'+id) || '') + (event.delta || ''); partials.set('u'+id, value); renderTurn(t('你','You'), value, 'u'+id);
    } else if (event.type === 'conversation.item.input_audio_transcription.completed') {
      const text = event.transcript || partials.get('u'+id) || ''; renderTurn(t('你','You'), text, 'u'+id); saveTurn('candidate', text, event); partials.delete('u'+id);
    } else if (event.type === 'response.output_audio_transcript.delta') {
      const value = (partials.get('a'+id) || '') + (event.delta || ''); partials.set('a'+id, value); renderTurn(t('AI 面试官','AI interviewer'), value, 'a'+id);
    } else if (event.type === 'response.output_audio_transcript.done') {
      const text = event.transcript || partials.get('a'+id) || ''; renderTurn(t('AI 面试官','AI interviewer'), text, 'a'+id); saveTurn('interviewer', text, event); partials.delete('a'+id);
    } else if (event.type === 'error') {
      const code = event.error?.code || event.error?.type || '';
      const message = event.error?.message || 'OpenAI Realtime error';
      const fatal = ['session_expired','invalid_client_secret','authentication_error'].some(x => String(code).includes(x));
      if (pushToTalk && awaitingClear) { pressing = false; pressReady = false; awaitingClear = false; gateMicrophone(true); }
      if (pushToTalk && awaitingCommit) { awaitingCommit = false; if (commitTimeout) clearTimeout(commitTimeout); commitTimeout = null; }
      state(fatal ? 'error' : 'connected', fatal ? (t('会话错误：','Session error: ') + message) : t('已忽略单次错误，可继续面试','A temporary error occurred. You may continue.'));
      if (fatal) cleanup(); else { refreshTalk(); if (pushToTalk && !assistantBusy && !aiPlaying) scheduleListening(); }
    }
  }
  async function connect() {
    if (connecting || pc) return;
    if (!data?.client_secret) { state('error', t('缺少临时语音凭据，请返回页面重新初始化','Missing voice session credentials. Reinitialize the connection.')); return; }
    connecting = true; start.disabled = true;
    try {
      state('connecting', t('正在连接并请求麦克风…','Connecting and requesting microphone access…'));
      stream = await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:{ideal:true},noiseSuppression:{ideal:true},autoGainControl:{ideal:true},channelCount:{ideal:1}}});
      const inputTrack = stream.getAudioTracks()[0];
      if (pushToTalk && inputTrack) inputTrack.enabled = false;
      if (inputTrack) inputTrack.onended = () => { state('error',t('麦克风已断开，请重新开始面试','Microphone disconnected. Please restart the interview.')); cleanup(); };
      pc = new RTCPeerConnection(); stream.getTracks().forEach(track => pc.addTrack(track, stream));
      pc.ontrack = e => { remote.srcObject = e.streams[0]; remote.play().catch(()=>{}); };
      pc.onconnectionstatechange = () => {
        if (pc.connectionState === 'connected') {
          connecting = false; if (disconnectedTimer) clearTimeout(disconnectedTimer); disconnectedTimer = null;
          state('connected',t('实时面试进行中','Interview in progress'));
        }
        if (pc.connectionState === 'disconnected') {
          state('connecting',t('网络波动，正在尝试恢复…','Connection interrupted. Reconnecting…'));
          if (disconnectedTimer) clearTimeout(disconnectedTimer);
          disconnectedTimer = setTimeout(() => {
            if (pc && pc.connectionState === 'disconnected') { state('error',t('连接恢复超时','Reconnection timed out')); cleanup(); }
          }, 10000);
        }
        if (['failed','closed'].includes(pc.connectionState)) { state('error',t('连接已中断','Connection closed')); cleanup(); }
      };
      dc = pc.createDataChannel('oai-events');
      dc.onmessage = e => { try { onEvent(JSON.parse(e.data)); } catch (_) {} };
      dc.onerror = () => state('connecting',t('语音通道波动，正在恢复…','Voice channel interrupted. Reconnecting…'));
      dc.onclose = () => { if (!stopped) { state('error',t('语音通道已关闭','Voice channel closed')); cleanup(); } };
      dc.onopen = () => {
        state('connected',t('实时面试进行中','Interview in progress'));
        assistantBusy = true; refreshTalk();
        dc.send(JSON.stringify({
          type:'response.create',
          response:{instructions:t('必须且只能使用简体中文。现在用简体中文简短问候候选人，然后请候选人做自我介绍。禁止使用阿拉伯语、韩语或其他语言。','Speak only English. Briefly greet the candidate in English and ask them to introduce themselves.')}
        }));
      };
      const offer = await pc.createOffer(); await pc.setLocalDescription(offer);
      const response = await fetch(`https://api.openai.com/v1/realtime/calls?model=${encodeURIComponent(data.model)}`, {method:'POST', body:offer.sdp, headers:{Authorization:`Bearer ${data.client_secret}`,'Content-Type':'application/sdp'}});
      if (!response.ok) throw new Error(`Realtime connection failed (${response.status})`);
      await pc.setRemoteDescription({type:'answer', sdp:await response.text()});
      start.disabled = true; stop.disabled = false; mute.disabled = false;
    } catch (error) { state('error',t('无法开始语音面试','Unable to start the voice interview')); cleanup(); alert(error.message || String(error)); }
  }
  function cleanup() {
    if (stopped) return; stopped = true;
    if (dc && dc.readyState === 'open') { try { dc.send(JSON.stringify({type:'response.cancel'})); } catch (_) {} }
    if (dc) dc.close(); if (pc) pc.close(); if (stream) stream.getTracks().forEach(t=>t.stop());
    if (resumeTimer) clearTimeout(resumeTimer); if (disconnectedTimer) clearTimeout(disconnectedTimer);
    if (commitTimer) clearTimeout(commitTimer); if (commitTimeout) clearTimeout(commitTimeout);
    if (listenTimer) clearTimeout(listenTimer); listenTimer = null;
    commitTimer = null; commitTimeout = null; pressing = false; pressReady = false; awaitingClear = false; awaitingCommit = false; assistantBusy = false;
    resumeTimer = null; disconnectedTimer = null; aiPlaying = false;
    remote.srcObject = null; pc = null; dc = null; stream = null; connecting = false;
    start.disabled = false; stop.disabled = true; mute.disabled = true; talk.disabled = true; refreshTalk();
  }
  start.onclick = () => { stopped = false; connect(); };
  stop.onclick = () => {
    const endedAt = new Date().toISOString(); cleanup(); state('ended',t('面试已结束','Interview ended'));
    // Submit the complete transcript exactly once, after WebRTC is closed.
    setStateValue('result', {turns:[...turns], ended_at:endedAt});
  };
  mute.onclick = () => {
    if (!stream) return; userMuted = !userMuted; gateMicrophone(aiPlaying);
    mute.textContent = userMuted ? t('取消静音','Unmute') : t('静音','Mute');
  };
  talk.onclick = () => endPress();
  return cleanup;
}
"""

_VOICE_COMPONENT = st.components.v2.component(
    "ai_mock_interview_realtime",
    html=_HTML,
    css=_CSS,
    js=_JS,
)


def realtime_voice_component(
    *, client_secret: str, model: str, push_to_talk: bool = False, language: str = "zh", initial_turns: list[dict] | None = None, key: str = "realtime_interview"
):
    return _VOICE_COMPONENT(
        data={"client_secret": client_secret, "model": model, "push_to_talk": push_to_talk, "language": language, "initial_turns": initial_turns or []},
        default={"result": None},
        key=key,
        on_result_change=lambda: None,
        height=430,
    )
