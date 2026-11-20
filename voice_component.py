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
@media(max-width:600px){.voice-shell{padding:15px}.status-pill{display:none!important}.controls button{flex:1}.voice-top strong{font-size:15px}}
"""

_JS = r"""
export default function(component) {
  const { data, setStateValue, parentElement } = component;
  const start = parentElement.querySelector('#start');
  const stop = parentElement.querySelector('#stop');
  const mute = parentElement.querySelector('#mute');
  const status = parentElement.querySelector('#status');
  const dot = parentElement.querySelector('#dot');
  const captions = parentElement.querySelector('#captions');
  const remote = parentElement.querySelector('#remote');
  let pc = null, dc = null, stream = null, stopped = false, connecting = false;
  let aiPlaying = false, userMuted = false, resumeTimer = null, disconnectedTimer = null;
  const turns = Array.isArray(data?.initial_turns) ? [...data.initial_turns] : [];
  for (const turn of turns) renderTurn(turn.speaker === 'candidate' ? '你' : 'AI 面试官', turn.text, null);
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
      el = document.createElement('div'); el.className = 'caption ' + (speaker === '你' ? 'candidate' : 'interviewer');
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
    if (track) track.enabled = !blocked && !userMuted;
  }
  function onEvent(event) {
    const id = event.item_id || event.item?.id || event.response_id || 'current';
    if (event.type === 'output_audio_buffer.started') {
      aiPlaying = true; if (resumeTimer) clearTimeout(resumeTimer); gateMicrophone(true);
    } else if (event.type === 'output_audio_buffer.stopped' || event.type === 'output_audio_buffer.cleared') {
      aiPlaying = false; if (resumeTimer) clearTimeout(resumeTimer);
      resumeTimer = setTimeout(() => gateMicrophone(false), 450);
    } else if (event.type === 'response.done' || event.type === 'response.cancelled' || event.type === 'response.failed') {
      aiPlaying = false; if (resumeTimer) clearTimeout(resumeTimer);
      resumeTimer = setTimeout(() => gateMicrophone(false), 450);
    } else if (event.type === 'conversation.item.input_audio_transcription.delta') {
      const value = (partials.get('u'+id) || '') + (event.delta || ''); partials.set('u'+id, value); renderTurn('你', value, 'u'+id);
    } else if (event.type === 'conversation.item.input_audio_transcription.completed') {
      const text = event.transcript || partials.get('u'+id) || ''; renderTurn('你', text, 'u'+id); saveTurn('candidate', text, event); partials.delete('u'+id);
    } else if (event.type === 'response.output_audio_transcript.delta') {
      const value = (partials.get('a'+id) || '') + (event.delta || ''); partials.set('a'+id, value); renderTurn('AI 面试官', value, 'a'+id);
    } else if (event.type === 'response.output_audio_transcript.done') {
      const text = event.transcript || partials.get('a'+id) || ''; renderTurn('AI 面试官', text, 'a'+id); saveTurn('interviewer', text, event); partials.delete('a'+id);
    } else if (event.type === 'error') {
      const code = event.error?.code || event.error?.type || '';
      const message = event.error?.message || 'OpenAI Realtime error';
      const fatal = ['session_expired','invalid_client_secret','authentication_error'].some(x => String(code).includes(x));
      state(fatal ? 'error' : 'connected', fatal ? ('会话错误：' + message) : ('已忽略单次错误，可继续面试'));
      if (fatal) cleanup();
    }
  }
  async function connect() {
    if (connecting || pc) return;
    if (!data?.client_secret) { state('error', '缺少临时语音凭据，请返回页面重新初始化'); return; }
    connecting = true; start.disabled = true;
    try {
      state('connecting', '正在连接并请求麦克风…');
      stream = await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:{ideal:true},noiseSuppression:{ideal:true},autoGainControl:{ideal:true},channelCount:{ideal:1}}});
      const inputTrack = stream.getAudioTracks()[0];
      if (inputTrack) inputTrack.onended = () => { state('error','麦克风已断开，请重新开始面试'); cleanup(); };
      pc = new RTCPeerConnection(); stream.getTracks().forEach(track => pc.addTrack(track, stream));
      pc.ontrack = e => { remote.srcObject = e.streams[0]; remote.play().catch(()=>{}); };
      pc.onconnectionstatechange = () => {
        if (pc.connectionState === 'connected') {
          connecting = false; if (disconnectedTimer) clearTimeout(disconnectedTimer); disconnectedTimer = null;
          state('connected','实时面试进行中');
        }
        if (pc.connectionState === 'disconnected') {
          state('connecting','网络波动，正在尝试恢复…');
          if (disconnectedTimer) clearTimeout(disconnectedTimer);
          disconnectedTimer = setTimeout(() => {
            if (pc && pc.connectionState === 'disconnected') { state('error','连接恢复超时'); cleanup(); }
          }, 10000);
        }
        if (['failed','closed'].includes(pc.connectionState)) { state('error','连接已中断'); cleanup(); }
      };
      dc = pc.createDataChannel('oai-events');
      dc.onmessage = e => { try { onEvent(JSON.parse(e.data)); } catch (_) {} };
      dc.onerror = () => state('connecting','语音通道波动，正在恢复…');
      dc.onclose = () => { if (!stopped) { state('error','语音通道已关闭'); cleanup(); } };
      dc.onopen = () => {
        state('connected','实时面试进行中');
        dc.send(JSON.stringify({
          type:'response.create',
          response:{instructions:'必须且只能使用简体中文。现在用简体中文简短问候候选人，然后请候选人做自我介绍。禁止使用阿拉伯语、韩语或其他语言。'}
        }));
      };
      const offer = await pc.createOffer(); await pc.setLocalDescription(offer);
      const response = await fetch(`https://api.openai.com/v1/realtime/calls?model=${encodeURIComponent(data.model)}`, {method:'POST', body:offer.sdp, headers:{Authorization:`Bearer ${data.client_secret}`,'Content-Type':'application/sdp'}});
      if (!response.ok) throw new Error(`Realtime connection failed (${response.status})`);
      await pc.setRemoteDescription({type:'answer', sdp:await response.text()});
      start.disabled = true; stop.disabled = false; mute.disabled = false;
    } catch (error) { state('error','无法开始语音面试'); cleanup(); alert(error.message || String(error)); }
  }
  function cleanup() {
    if (stopped) return; stopped = true;
    if (dc && dc.readyState === 'open') { try { dc.send(JSON.stringify({type:'response.cancel'})); } catch (_) {} }
    if (dc) dc.close(); if (pc) pc.close(); if (stream) stream.getTracks().forEach(t=>t.stop());
    if (resumeTimer) clearTimeout(resumeTimer); if (disconnectedTimer) clearTimeout(disconnectedTimer);
    resumeTimer = null; disconnectedTimer = null; aiPlaying = false;
    remote.srcObject = null; pc = null; dc = null; stream = null; connecting = false;
    start.disabled = false; stop.disabled = true; mute.disabled = true;
  }
  start.onclick = () => { stopped = false; connect(); };
  stop.onclick = () => {
    const endedAt = new Date().toISOString(); cleanup(); state('ended','面试已结束');
    // Submit the complete transcript exactly once, after WebRTC is closed.
    setStateValue('result', {turns:[...turns], ended_at:endedAt});
  };
  mute.onclick = () => {
    if (!stream) return; userMuted = !userMuted; gateMicrophone(aiPlaying);
    mute.textContent = userMuted ? '取消静音' : '静音';
  };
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
    *, client_secret: str, model: str, initial_turns: list[dict] | None = None, key: str = "realtime_interview"
):
    return _VOICE_COMPONENT(
        data={"client_secret": client_secret, "model": model, "initial_turns": initial_turns or []},
        default={"result": None},
        key=key,
        on_result_change=lambda: None,
        height=430,
    )
