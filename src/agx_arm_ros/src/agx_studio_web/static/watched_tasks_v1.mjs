// Task events share one source sequence. Status replies are per task, and may
// legitimately be older than the latest event for another task.
const path = '/robot/v1/task/state';
const integer = value => typeof value === 'string' && /^(0|[1-9]\d{0,19})$/.test(value)
  && BigInt(value) <= 18446744073709551615n;
const phases = new Set(['ready', 'accepted', 'running', 'canceling', 'succeeded',
  'failed', 'stopped', 'unknown']);

export class WatchedTasks {
  constructor(ids, {now, ttl, get, change, error}) {
    if (!Array.isArray(ids) || ids.length > 8 || ids.some(id =>
      typeof id !== 'string' || !/^[A-Za-z0-9_.-]{1,100}$/.test(id))) {
      throw new Error('Invalid task selection');
    }
    this.ids = new Set(ids);
    Object.assign(this, {now, ttl, get, change, error});
    this.followLatest = false;
    this.entries = new Map();
    this.reset();
  }

  reset() {
    this.latestId = null;
    this.instance = null;
    this.cursor = -1n;
    for (const entry of this.entries.values()) entry.abort?.abort();
    this.entries.clear();
  }

  accept(row, gap = false) {
    if (!row || row.series !== '' || row.path !== path || row.header.source !== 'dog_ops') return;
    const {header: h, data} = row;
    const first = h.instance !== this.instance;
    if (first) {
      this.reset();
      this.instance = h.instance;
    }
    const seq = BigInt(h.seq);
    if (seq <= this.cursor) return;
    gap ||= !first && seq > this.cursor + 1n;
    this.cursor = seq;
    const gathering = this.entries.get(this.latestId)?.gathering;
    if (this.followLatest && this.latestId !== data.task_id) {
      // Keep one global summary, never a growing cache of previously seen IDs.
      this.entries.get(this.latestId)?.abort?.abort();
      this.entries.clear();
      this.latestId = data.task_id;
    }
    if (this.followLatest || this.ids.has(data.task_id)) {
      const old = this.entries.get(data.task_id);
      if (!old || seq >= old.seq) {
        old?.abort?.abort();
        this.entries.set(data.task_id, {seq, header: h, phase: data.phase, reason: data.reason, at: this.now()});
      }
    }
    // The missed event may belong to any watched task, not the one that
    // exposed the gap. Initial snapshots also only carry the last global row.
    if (this.followLatest) {
      if (gap || gathering) this.lookup(this.latestId);
      return;
    }
    for (const id of this.ids) {
      if (gap || (first && id !== data.task_id)) this.lookup(id);
    }
  }

  async lookup(id) {
    const old = this.entries.get(id);
    old?.abort?.abort();
    const pending = {seq: old?.seq ?? -1n, abort: new AbortController()};
    this.entries.set(id, pending);
    const started = this.now(), cursor = this.cursor;
    try {
      if (this.followLatest) {
        // Coalesce a batch of retained events into one query for its final ID.
        pending.gathering = true;
        await Promise.resolve();
        pending.gathering = false;
        if (this.entries.get(id) !== pending) return;
      }
      const body = await this.get('/api/v1/state?modules=task&task_id=' + encodeURIComponent(id),
        pending.abort.signal);
      if (this.entries.get(id) !== pending) return;
      const task = body.task, h = task?.header;
      const global = body.items?.find(row => row.path === path && row.series === ''
        && row.header?.source === 'dog_ops');
      const latest = global?.header;
      // A per-ID reply can be current for that ID and no longer be the latest
      // global event. Only a confirmed match may restore the automatic summary.
      if (this.followLatest && (global?.data?.task_id !== id || latest?.seq !== h?.seq
          || latest?.valid !== true || latest.observed_ns !== h.observed_ns
          || h.seq !== cursor.toString() || !Number.isInteger(latest.age_ms)
          || latest.age_ms < 0 || latest.age_ms >= this.ttl(path)
          || global.data.phase !== task.phase || global.data.reason !== task.reason)) {
        throw new Error('Task summary moved');
      }
      if (latest?.instance !== this.instance || !integer(latest.seq)
          || BigInt(latest.seq) < cursor || task?.task_id !== id || h?.source !== 'dog_ops' || h.instance !== this.instance
          || !integer(h.seq) || BigInt(h.seq) < pending.seq || BigInt(h.seq) > BigInt(latest.seq)
          || !integer(h.observed_ns)
          || !Number.isInteger(h.age_ms) || h.age_ms < 0 || h.valid !== true) {
        throw new Error('Unverified task status');
      }
      // Never merge body.items into the live stream: those may describe
      // a completely different task. Count the full HTTP wait conservatively.
      this.entries.set(id, {seq: BigInt(h.seq), header: h, phase: task.phase, reason: task.reason, at: started});
      this.change();
    } catch (err) {
      if (this.entries.get(id) === pending) this.error(err);
    }
  }

  get gap() {
    return this.followLatest && Boolean(this.entries.get(this.latestId)?.abort);
  }

  read(id) {
    const entry = this.entries.get(id);
    const h = entry?.header;
    if (!h?.valid || h.observed_ns === '0' || !phases.has(entry.phase)) return null;
    const age = h.age_ms + Math.max(0, this.now() - entry.at);
    return age < this.ttl(path) ? {phase: entry.phase, reason: entry.reason, age} : null;
  }
}
