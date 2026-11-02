// Same API and POST semantics; only readonly GETs are bounded and coalesced.
const pendingReads = new Map();
async function api(path, data) {
  const readonly = data === undefined;
  if (readonly && pendingReads.has(path)) return pendingReads.get(path);
  async function request() {
    const controller = readonly ? new AbortController() : null;
    const timer = readonly ? setTimeout(() => controller.abort(), 6000) : null;
    const options = readonly ? {cache:'no-store',credentials:'same-origin',signal:controller.signal} : {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)};
    try {
      const response = await fetch('/api/dog-ops/'+path, options);
      if (response.status === 401 || response.redirected) throw new Error('登录已失效，请刷新并重新登录');
      const type = response.headers.get('Content-Type') || '';
      if (!type.includes('application/json')) throw new Error('服务器未返回有效状态（HTTP '+response.status+'）');
      const body = await response.json();
      if (!response.ok || body.ok === false) throw new Error(body.error || body.message || '请求失败');
      return body.data;
    } catch (error) {
      if (readonly && path === 'state') {
        document.getElementById('chassisState').textContent='状态暂不可用：网页连接中断或请求超时，不能据此判断底盘已断开';
        document.getElementById('localizationAlarm').textContent='定位状态未更新，请等待连接恢复';
      }
      if (error.name === 'AbortError') throw new Error('状态读取超过6秒，下一轮将重新读取');
      throw error;
    } finally { if (timer !== null) clearTimeout(timer); }
  }
  const promise = request();
  if (!readonly) return promise;
  pendingReads.set(path, promise);
  try { return await promise; }
  finally { if (pendingReads.get(path) === promise) pendingReads.delete(path); }
}
