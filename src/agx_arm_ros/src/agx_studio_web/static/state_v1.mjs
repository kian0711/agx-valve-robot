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

// Timings only: never retain a payload, session or authorization across reset.
// observed_ns is compared as uint64 within the producer, never to a browser clock.
export class ObservationAges {
  constructor() {
    this.streams = new Map();
    this.tasks = new Map();
  }

  record(row, at, started = at) {
    const h = row.header;
    const task = row.path === '/robot/v1/task/state';
    const cache = task ? this.tasks : this.streams;
    const key = task ? keyOf(row) + ':' + row.data.task_id : keyOf(row);
    const old = cache.get(key);
    const stamp = BigInt(h.observed_ns);
    const age = h.age_ms + Math.max(0, at - started);
    const sample = {instance: h.instance, stamp, at, age, valid: h.valid};
    if (stamp === 0n) return {...sample, valid: false};
    if (old?.instance === h.instance) {
      if (stamp < old.stamp) return {...sample, valid: false};
      if (stamp === old.stamp) {
        old.age = Math.max(age, ageAt(old, at));
        old.at = at;
        old.valid &&= h.valid;
        return old;
      }
    }
    // StateAdapter uses MAX_AGE for unknown timing, including a future stamp.
    // Never promote that stamp to a watermark ahead of the next real sample.
    if (h.age_ms === 4294967295) return {...sample, valid: false};
    cache.delete(key);
    cache.set(key, sample);
    // Match the bounded TaskState projection. Never evict Arm timing for task churn.
    if (task && cache.size > 256) cache.delete(cache.keys().next().value);
    return sample;
  }
}

export const ageAt = (sample, now) => sample.age + Math.max(0, now - sample.at);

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
    this.instances = new Map();
    this.ages = new ObservationAges();
  }

  reset() {
    this.rows.clear();
    // Reconnect clears visible values but cannot refresh a repeated observation.
    this.onChange();
  }

  read(path, source, series = '') {
    const item = this.rows.get([path, source, series].join(':'));
    if (!item) return null;
    const {row, sample} = item;
    const age_ms = ageAt(sample, this.now());
    const limit = this.ttl(path);
    const valid = !item.uncertain && sample.valid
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

  apply(packet, {repair = false, started} = {}) {
    if (packet.version !== '1.0.0' || !Array.isArray(packet.items)) {
      throw new Error('Incompatible state packet');
    }
    packet.items.forEach(validate);
    let changed = false;
    for (const row of packet.items) {
      const key = keyOf(row);
      const h = row.header;
      const current = this.rows.get(key);
      const old = current?.row.header;
      const instance = this.instances.get(key);
      const retired = this.retired.get(key) ?? new Set();
      if (retired.has(h.instance)) continue;
      let gap = false;
      if (instance && instance !== h.instance) {
        if (repair) continue; // An HTTP response cannot replace a newer WS instance.
        retired.add(instance);
        this.retired.set(key, retired);
      } else if (old) {
        const step = BigInt(h.seq) - BigInt(old.seq);
        if (step <= 0n) {
          // HTTP may confirm the same event. Tighten its age, never replace it.
          if (repair && step === 0n && old.observed_ns === h.observed_ns
              && current.row.data.task_id === row.data.task_id) {
            current.sample = this.ages.record(row, this.now(), started);
            changed = true;
          }
          continue;
        }
        gap = events.has(row.path) && step > 1n;
      }
      this.instances.set(key, h.instance);
      const sample = this.ages.record(row, this.now(), started);
      this.rows.set(key, {row, sample, expired: false, uncertain: gap && !repair});
      changed = true;
      if (gap && !repair) this.onGap(row);
      if (!repair && !gap && row.type === 'event') {
        const event = this.read(row.path, h.source, row.series);
        if (event.header.valid) this.onEvent(event);
      }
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
    const started = this.store.now();
    const query = task ? 'task&task_id=' + encodeURIComponent(row.data.task_id) : 'arm';
    try {
      const body = await this.get('/api/v1/state?modules=' + query);
      if (!current()) return;
      let status = body.task;
      const h = row.header;
      if (task) {
        if (status?.task_id !== row.data.task_id || status.header?.source !== h.source
            || status.header.instance !== h.instance || !status.header.valid
            || BigInt(status.header.seq) < BigInt(h.seq)) throw new Error('Missing task status');
        validate({...row, header: status.header});
      }
      const match = body.items.find(item => keyOf(item) === keyOf(row));
      if (!match?.header.valid || match.header.instance !== h.instance
          || BigInt(match.header.seq) < BigInt(h.seq)
          || (match.header.seq === h.seq && (match.header.observed_ns !== h.observed_ns
            || match.data.task_id !== row.data.task_id))) throw new Error('Incomplete reconciliation');
      const original = this.store.rows.get(keyOf(row)).sample;
      this.store.apply(body, {repair: true, started});
      const at = this.store.now(), limit = this.store.ttl(row.path);
      if (task) {
        const sample = this.store.ages.record({...row, header: status.header}, at, started);
        const age_ms = ageAt(sample, at);
        if (!sample.valid || age_ms >= limit) throw new Error('Stale task status');
        status = {...status, header: {...status.header, age_ms}};
      }
      const age_ms = ageAt(original, at);
      if (!original.valid || age_ms >= limit) throw new Error('Stale event');
      this.store.confirm(row);
      const latest = this.store.read(row.path, h.source, row.series);
      if (!latest?.header.valid) throw new Error('Stale reconciliation');
      this.onReconciled({...row, header: {...h, age_ms}}, status);
    } catch (error) {
      if (current()) this.onError(error);
    }
  }
}
