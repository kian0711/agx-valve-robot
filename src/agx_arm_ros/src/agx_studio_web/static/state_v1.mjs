// Offline, dependency-injected display client. Importing this module opens no socket.
const paths = new Set([
  'arm/state', 'arm/feedback', 'arm/events', 'gripper/state', 'chassis/state',
  'vision/valves', 'task/state', 'media/status', 'diagnostics'
].map(name => '/robot/v1/' + name));
const modules = new Set([...paths].map(p => p.split('/')[3]));
const events = new Set(['/robot/v1/arm/events', '/robot/v1/task/state']);
const id = x => typeof x === 'string' && /^[A-Za-z0-9_.-]{1,100}$/.test(x);
const u64 = x => typeof x === 'string' && /^(0|[1-9]\d{0,19})$/.test(x)
  && BigInt(x) <= 18446744073709551615n;
const keyOf = row => [row.path, row.header.source, row.series].join(':');

function validate(row) {
  const h = row.header;
  if (!paths.has(row.path) || !h || !id(h.source) || !id(h.instance)
      || !u64(h.seq) || !u64(h.observed_ns) || typeof h.valid !== 'boolean'
      || !Number.isInteger(h.age_ms) || h.age_ms < 0 || h.age_ms > 4294967295
      || typeof row.series !== 'string' || row.series.includes(':')
      || !row.data || typeof row.data !== 'object' || Array.isArray(row.data)
      || (row.path === '/robot/v1/task/state' && !id(row.data.task_id))) {
    throw new Error('Malformed state row');
  }
}

// Age thresholds are display policy supplied by the host, never control thresholds.
export class StateStore {
  constructor({now = () => performance.now(), ttl, onChange = () => {},
               onEvent = () => {}, onGap = () => {}}) {
    this.now = now;
    this.ttl = ttl;
    this.onChange = onChange;
    this.onEvent = onEvent;
    this.onGap = onGap;
    this.rows = new Map();
    this.retired = new Map();
  }

  reset() {
    this.rows.clear();
    this.retired.clear();
    this.onChange();
  }

  read(path, source, series = '') {
    const item = this.rows.get([path, source, series].join(':'));
    if (!item) return null;
    const {row, at} = item;
    const age_ms = row.header.age_ms + Math.max(0, this.now() - at);
    const limit = this.ttl(path);
    const valid = !item.uncertain && row.header.valid && row.header.observed_ns !== '0'
      && Number.isFinite(limit) && age_ms < limit;
    return { ...row, header: {...row.header, age_ms, valid} };
  }

  // Called from the display tick, including while the source is silent.
  expire() {
    let changed = false;
    for (const item of this.rows.values()) {
      if (!item.expired && !this.read(item.row.path, item.row.header.source, item.row.series).header.valid) {
        item.expired = true;
        changed = true;
      }
    }
    if (changed) this.onChange();
  }

  apply(packet, {repair = false} = {}) {
    if (packet.version !== '1.0.0' || !Array.isArray(packet.items)) {
      throw new Error('Incompatible state packet');
    }
    packet.items.forEach(validate);
    let changed = false;
    for (const row of packet.items) {
      const key = keyOf(row);
      const h = row.header;
      const old = this.rows.get(key)?.row.header;
      const retired = this.retired.get(key) ?? new Set();
      if (retired.has(h.instance)) continue;
      let gap = false;
      if (old && old.instance !== h.instance) {
        if (repair) continue; // An HTTP response cannot replace a newer WS instance.
        retired.add(old.instance);
        this.retired.set(key, retired);
      } else if (old) {
        const step = BigInt(h.seq) - BigInt(old.seq);
        if (step <= 0n) continue;
        gap = events.has(row.path) && step > 1n;
      }
      this.rows.set(key, {row, at: this.now(), expired: false, uncertain: gap && !repair});
      changed = true;
      if (gap && !repair) this.onGap(row);
      if (!repair && !gap && row.type === 'event'
          && this.read(row.path, h.source, row.series).header.valid) this.onEvent(row);
    }
    if (changed) this.onChange();
  }

  confirm(row) {
    const item = this.rows.get(keyOf(row));
    if (item?.row === row && item.uncertain) {
      item.uncertain = false;
      item.expired = false;
      this.onChange();
    }
  }
}

// Only the supplied authenticated, same-origin transports are used. Reconnection
// requires an explicit connect() by the host. No heartbeat or command replay.
export class StateClient {
  constructor({open, get, onError, onReconciled = () => {}, ...display}) {
    this.open = open;
    this.get = get;
    this.onError = onError ?? (() => {});
    this.onReconciled = onReconciled;
    this.epoch = 0;
    this.store = new StateStore({...display, onGap: row => this.reconcile(row)});
  }

  disconnect() {
    ++this.epoch;
    const socket = this.socket;
    this.socket = null;
    socket?.close();
    this.store.reset();
  }

  connect(selected) {
    if (!Array.isArray(selected) || !selected.length || selected.some(x => !modules.has(x))) {
      throw new Error('Invalid module selection');
    }
    this.disconnect();
    const epoch = this.epoch;
    selected = [...selected];
    const socket = this.socket = this.open('/ws/v1/state');
    let initial = true;
    socket.onopen = () => {
      if (epoch === this.epoch) socket.send(JSON.stringify({type: 'subscribe', modules: selected}));
    };
    socket.onmessage = ({data}) => {
      if (epoch !== this.epoch) return;
      try {
        const packet = JSON.parse(data);
        if (packet.type !== (initial ? 'snapshot' : 'update')
            || packet.items.some(row => !selected.includes(row.path.split('/')[3]))) {
          throw new Error('Unexpected state packet');
        }
        this.store.apply(packet);
        initial = false;
      } catch (error) {
        this.disconnect();
        this.onError(error);
      }
    };
    socket.onclose = () => {
      if (epoch === this.epoch) {
        this.disconnect();
        this.onError(new Error('State connection closed'));
      }
    };
  }

  async reconcile(row) {
    const epoch = this.epoch;
    const current = () => epoch === this.epoch
      && this.store.rows.get(keyOf(row))?.row === row;
    const task = row.path === '/robot/v1/task/state';
    const query = task ? 'task&task_id=' + encodeURIComponent(row.data.task_id) : 'arm';
    try {
      const body = await this.get('/api/v1/state?modules=' + query);
      if (!current()) return;
      if (task && (body.task?.task_id !== row.data.task_id || !body.task.header?.valid
          || body.task.header.instance !== row.header.instance
          || body.task.header.age_ms >= this.store.ttl(row.path))) {
        throw new Error('Missing or stale task status');
      }
      if (!body.items.some(item => keyOf(item) === keyOf(row)
          && item.header.instance === row.header.instance && item.header.valid
          && item.header.age_ms < this.store.ttl(row.path)
          && BigInt(item.header.seq) >= BigInt(row.header.seq))) {
        throw new Error('Incomplete reconciliation');
      }
      this.store.apply(body, {repair: true});
      this.store.confirm(row);
      this.onReconciled(row, body.task);
    } catch (error) {
      if (current()) this.onError(error);
    }
  }
}
