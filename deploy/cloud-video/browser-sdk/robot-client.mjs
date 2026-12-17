/** Robot HTTP + receive-only WebSocket client. Never retries task commands. */
export class RobotClient {
  constructor({baseUrl = "https://market.safeprohrs.com", deviceId, readToken, controlToken}) {
    if (typeof deviceId !== "string" || !/^[a-z0-9][a-z0-9-]{0,31}$/.test(deviceId)) throw new Error("Invalid deviceId");
    this.base = baseUrl.replace(/\/$/, "") + "/robot-api/dogs/" + deviceId;
    this.deviceId = deviceId;
    this.readToken = readToken;
    this.controlToken = controlToken;
  }
  async request(path, {method = "GET", body, requestId, signal} = {}) {
    const control = method !== "GET";
    const token = control ? this.controlToken : this.readToken;
    if (!token) throw new Error(control ? "Control token required" : "Read token required");
    const headers = {Authorization: "Bearer " + token};
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (control) {
      if (!requestId) throw new Error("Supply a stable requestId for task mutations");
      headers["Idempotency-Key"] = requestId;
    }
    const response = await fetch(this.base + path, {
      method, headers, body: body === undefined ? undefined : JSON.stringify(body),
      signal, cache: "no-store", credentials: "omit"
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const error = new Error(data.error?.message || data.data?.msg || "HTTP " + response.status);
      error.status = response.status;
      error.data = data;
      throw error;
    }
    if (data?.device_id !== this.deviceId) throw new Error("Device mismatch");
    return data;
  }
  static async devices(baseUrl = "https://market.safeprohrs.com", signal) {
    const response = await fetch(baseUrl.replace(/\/$/, "") + "/robot-api/devices",
      {signal, cache: "no-store", credentials: "omit"});
    if (!response.ok) throw new Error("HTTP " + response.status);
    const rows = await response.json();
    if (!Array.isArray(rows) || rows.some(d => typeof d?.id !== "string" ||
        !/^[a-z0-9][a-z0-9-]{0,31}$/.test(d.id) || typeof d.name !== "string"))
      throw new Error("Invalid device list");
    return rows;
  }
  capabilities(signal) { return this.request("/capabilities", {signal}); }
  health(signal) { return this.request("/health", {signal}); }
  tasks() { return this.request("/tasks"); }
  task(id) { return this.request("/tasks/" + positiveId(id)); }
  currentRun() { return this.request("/tasks/runs/current"); }
  maps() { return this.request("/maps"); }
  pointcloud(maxPoints = 5000) {
    if (!Number.isInteger(maxPoints) || maxPoints < 1 || maxPoints > 20000)
      throw new Error("maxPoints must be 1..20000");
    return this.request("/pointcloud?max_points=" + maxPoints);
  }
  async mapPointcloud(mapId, {signal, maxBytes} = {}) {
    if (!this.readToken) throw new Error("Read token required");
    if (maxBytes !== undefined && (!Number.isSafeInteger(maxBytes) || maxBytes <= 0))
      throw new Error("Invalid map size limit");
    const r = await fetch(this.base + "/maps/" + positiveId(mapId) + "/pointcloud", {
      headers: {Authorization: "Bearer " + this.readToken}, signal, credentials: "omit", cache: "no-store"
    });
    if (!r.ok) throw new Error("Map download HTTP " + r.status);
    const device = r.headers.get("X-Device-ID");
    if (device && device !== this.deviceId) throw new Error("Device mismatch");
    if (maxBytes === undefined) return r.blob();
    const reader = r.body.getReader(), chunks = [];
    let size = 0;
    while (true) {
      const {done, value} = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > maxBytes) {
        await reader.cancel();
        throw new RangeError("Map exceeds preview limit");
      }
      chunks.push(value);
    }
    return new Blob(chunks, {type: r.headers.get("Content-Type") || "application/octet-stream"});
  }
  createTask(data, requestId) {
    return this.request("/tasks", {method: "POST", body: data, requestId});
  }
  programTask(taskId, program, requestId) {
    return this.request("/tasks/" + positiveId(taskId) + "/program", {
      method: "PUT", body: {program}, requestId
    });
  }
  runTask(taskId, requestId, data = {}) {
    return this.request("/tasks/" + positiveId(taskId) + "/run", {method: "POST", body: data, requestId});
  }
  cancelTask(taskId, requestId) {
    return this.request("/tasks/" + positiveId(taskId) + "/cancel", {method: "POST", body: {}, requestId});
  }
  pauseRun(runId, requestId) {
    return this.request("/tasks/runs/" + positiveId(runId) + "/pause", {method: "POST", body: {}, requestId});
  }
  resumeRun(runId, requestId) {
    return this.request("/tasks/runs/" + positiveId(runId) + "/resume", {method: "POST", body: {}, requestId});
  }
  watchTelemetry(onMessage, {onState = () => {}} = {}) {
    return this.watch("telemetry", event => {
      const message = JSON.parse(event.data);
      if (message.type === "telemetry") onMessage(message);
    }, onState);
  }
  watchVideo(image, {onState = () => {}} = {}) {
    let objectUrl;
    const clear = () => {
      image.removeAttribute("src");
      if (objectUrl) URL.revokeObjectURL(objectUrl);
      objectUrl = undefined;
    };
    const stop = this.watch("video", event => {
      if (typeof event.data === "string") return;
      const previous = objectUrl;
      objectUrl = URL.createObjectURL(new Blob([event.data], {type: "image/jpeg"}));
      image.src = objectUrl;
      if (previous) URL.revokeObjectURL(previous);
    }, state => {
      if (state !== "ready") clear();
      onState(state);
    });
    return () => { stop(); clear(); };
  }
  watch(channel, onMessage, onState) {
    if (!this.readToken) throw new Error("Read token required");
    let stopped = false, socket, timer, attempt = 0;
    const connect = () => {
      if (stopped) return;
      const url = new URL(this.base + "/ws/" + channel);
      url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
      onState("connecting");
      socket = new WebSocket(url);
      socket.binaryType = "arraybuffer";
      let ready = false;
      socket.onopen = () => !stopped && socket.send(JSON.stringify({type: "auth", token: this.readToken}));
      socket.onmessage = event => {
        if (stopped) return;
        if (typeof event.data === "string") {
          const message = JSON.parse(event.data);
          if (message.device_id !== this.deviceId) {
            socket.close(1000, "Device mismatch");
            return;
          }
          if (message.type === "ready") { ready = true; attempt = 0; onState("ready"); return; }
        }
        if (ready) onMessage(event);
      };
      socket.onclose = event => {
        onState("offline");
        if (!stopped && ![4400,4401,4429].includes(event.code))
          timer = setTimeout(connect, Math.min(30000, 1000 * 2 ** attempt++));
      };
      socket.onerror = () => onState("offline");
    };
    connect();
    return () => {
      stopped = true;
      clearTimeout(timer);
      if (socket) { socket.onclose = null; socket.close(); }
      onState("stopped");
    };
  }
}
function positiveId(value) {
  const s = String(value);
  if (!/^[1-9][0-9]{0,9}$/.test(s)) throw new Error("Positive task/run/map ID required");
  return s;
}
