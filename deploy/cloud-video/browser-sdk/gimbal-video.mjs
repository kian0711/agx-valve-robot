/**
 * Browser-only, receive-only client for the chassis WebRTC /offer protocol.
 * No Python, camera permissions, or robot motion APIs.
 */
export class GimbalVideoError extends Error {
  constructor(code, message) { super(message); this.name = 'GimbalVideoError'; this.code = code; }
}
const error = (code, message) => new GimbalVideoError(code, message);

function waitFor(target, event, ready, signal) {
  return new Promise((resolve, reject) => {
    const cleanup = () => {
      target.removeEventListener(event, check);
      signal.removeEventListener('abort', aborted);
    };
    const check = () => { if (ready()) { cleanup(); resolve(); } };
    const aborted = () => { cleanup(); reject(signal.reason); };
    target.addEventListener(event, check);
    signal.addEventListener('abort', aborted, { once: true });
    if (signal.aborted) aborted(); else check();
  });
}

function abortable(promise, signal) {
  return new Promise((resolve, reject) => {
    const aborted = () => reject(signal.reason);
    signal.addEventListener('abort', aborted, { once: true });
    Promise.resolve(promise).then(resolve, reject).finally(() => {
      signal.removeEventListener('abort', aborted);
    });
    if (signal.aborted) aborted();
  });
}

export class GimbalVideoClient {
  constructor({
    host = '192.168.123.100', stream = 'raw', offerUrl,
    iceServers = [], timeoutMs = 40000, onState = () => {},
  } = {}) {
    if (!['raw', 'ir'].includes(stream)) throw error('CONFIG', 'stream 必须为 raw 或 ir');
    const url = new URL(offerUrl || `http://${host}:${stream === 'ir' ? 9012 : 9011}/offer`);
    if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password || url.hash)
      throw error('CONFIG', '请提供不含凭据的 HTTP/HTTPS 协商地址');
    if (!Number.isFinite(timeoutMs) || timeoutMs <= 0) throw error('CONFIG', 'timeoutMs 必须大于零');
    this.offerUrl = url.href;
    this.iceServers = iceServers;
    this.timeoutMs = timeoutMs;
    this.onState = onState;
    this.state = 'idle';
    this.session = null;
  }

  notify(state, detail = '') {
    this.state = state;
    try { this.onState({ state, detail }); } catch (err) { console.warn('onState callback:', err); }
  }

  dispose(session, reason) {
    clearTimeout(session.timer);
    session.controller.abort(reason);
    session.pc.ontrack = null;
    session.pc.onconnectionstatechange = null;
    session.video.removeEventListener('error', session.videoError);
    session.pc.close();
    if (session.video.srcObject === session.media) {
      session.video.pause();
      session.video.srcObject = null;
    }
  }

  stop() {
    const old = this.session;
    this.session = null;
    if (old) this.dispose(old, error('STOPPED', '已停止连接'));
    this.notify('stopped');
  }

  async connect(video) {
    if (!video || typeof video.play !== 'function') throw error('CONFIG', '需要 HTMLVideoElement');
    if (typeof RTCPeerConnection === 'undefined') throw error('UNSUPPORTED', '浏览器不支持 WebRTC');
    this.stop();
    const pc = new RTCPeerConnection({ iceServers: this.iceServers });
    const controller = new AbortController();
    const session = { pc, controller, video, media: null, timer: null, videoError: null };
    this.session = session;
    const signal = controller.signal;
    const fail = (reason) => {
      if (this.session !== session) return;
      this.session = null;
      this.dispose(session, reason);
      this.notify('error', reason.message);
    };
    session.timer = setTimeout(() => fail(error('TIMEOUT', '取流超时，请检查底盘网络、媒体通道和视频源')), this.timeoutMs);
    session.videoError = () => fail(error('VIDEO', '浏览器播放视频失败'));
    video.addEventListener('error', session.videoError);
    video.muted = true;
    video.autoplay = true;
    video.playsInline = true;
    pc.ontrack = ({ track }) => {
      if (this.session !== session || track.kind !== 'video') return;
      session.media = new MediaStream([track]);
      video.srcObject = session.media;
    };
    pc.onconnectionstatechange = () => {
      if (this.session !== session) return;
      const state = pc.connectionState;
      if (state === 'failed' || state === 'closed') {
        fail(error('CONNECTION', '视频连接已断开，请重新连接'));
      } else if (state === 'disconnected') {
        this.notify('disconnected', '媒体连接暂时中断');
      } else if (state === 'connected' && video.readyState >= 2) {
        this.notify('playing');
      }
    };
    try {
      this.notify('connecting');
      pc.addTransceiver('video', { direction: 'recvonly' });
      await abortable(pc.setLocalDescription(await abortable(pc.createOffer(), signal)), signal);
      await waitFor(pc, 'icegatheringstatechange', () => pc.iceGatheringState === 'complete', signal);
      const response = await fetch(this.offerUrl, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ sdp: pc.localDescription.sdp, type: pc.localDescription.type }),
        signal, credentials: 'omit', cache: 'no-store',
      });
      if (!response.ok) throw error('HTTP', `视频协商失败：HTTP ${response.status}`);
      const answer = await response.json();
      if (answer?.type !== 'answer' || typeof answer.sdp !== 'string' || !answer.sdp.trim())
        throw error('PROTOCOL', '底盘返回的 SDP answer 无效');
      await abortable(pc.setRemoteDescription(answer), signal);
      await waitFor(pc, 'connectionstatechange', () => pc.connectionState === 'connected', signal);
      await waitFor(video, 'loadeddata', () => video.srcObject === session.media && session.media !== null && video.readyState >= 2, signal);
      try { await abortable(video.play(), signal); }
      catch (err) {
        if (signal.aborted) throw signal.reason;
        throw error('PLAYBACK', '浏览器禁止自动播放，请通过点击按钮重新连接');
      }
      if (signal.aborted) throw signal.reason;
      clearTimeout(session.timer);
      this.notify('playing');
      return this;
    } catch (cause) {
      const reason = signal.aborted ? signal.reason :
        cause instanceof GimbalVideoError ? cause :
          error('CONNECT', '连接失败：' + cause.message + '；请检查网络、CORS 和页面 HTTP/HTTPS 配置');
      fail(reason);
      throw reason;
    }
  }

  async getStats() {
    return this.session ? this.session.pc.getStats() : null;
  }
}
