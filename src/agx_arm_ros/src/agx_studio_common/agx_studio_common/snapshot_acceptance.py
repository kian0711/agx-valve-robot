"""Pure acceptance evidence accounting; never grants motion permissions."""

# Populated from the reviewed throw sites; tests pin text/function/line exactly.
ALLOWLIST = [{'exception_type': 'ValueError',
  'exception_module': 'builtins',
  'reason': '机械臂正在运动，请停稳后重试',
  'location': {'file': 'agx_arm_bridge/arm_bridge.py',
               'function': '_healthy',
               'line': 452}},
 {'exception_type': 'ValueError',
  'exception_module': 'builtins',
  'reason': '停止尚未确认，请等待停稳；仍移动请使用实体急停',
  'location': {'file': 'agx_arm_bridge/arm_state.py',
               'function': 'snapshot',
               'line': 17}}]


class SnapshotReview:
    """Fail closed on unobserved transitions, event loss and unapproved exceptions."""
    def __init__(self):
        self.windows = []
        self.active = None
        self.events = []
        self.failures = []
        self.ignored = 0
        self.stream = None
        self.last_id = 0
        self.checkpoints = 0
        self.trace_required = set()
        self.traces = set()
        self.last_checkpoint_total = None

    def fail(self, reason):
        if reason not in self.failures:
            self.failures.append(reason)

    def ingest(self, record):
        kind = record.get('record_type')
        if kind == 'trace':
            if not record.get('complete_traceback'):
                self.fail('missing complete traceback')
            self.traces.add((record.get('stream_id'), record.get('event_id')))
            return
        if kind == 'checkpoint':
            self.checkpoints += 1
            if record.get('stop_fault_reported'):
                self.fail('existing stop confirmation fault')
            if record.get('recording_failed'):
                self.fail('snapshot recording failure')
            stream = record.get('stream_id')
            total = record.get('event_total')
            if not stream or type(total) is not int or total < 0:
                self.fail('invalid checkpoint')
                return
            if self.stream is None:
                self.stream = stream
            if self.stream != stream:
                self.fail('snapshot process changed')
            # Collector must read the journal through this checkpoint first.
            self.last_checkpoint_total = total
            if total != self.last_id:
                self.fail('snapshot events missing from journal')
            return
        if kind == 'motion':
            event = record.get('event')
            stamp = record.get('monotonic_s')
            if not isinstance(stamp, (int, float)):
                self.fail('missing motion timestamp')
                return
            if event in ('driver_execution_started', 'planning_execution_started'):
                if self.active is not None:
                    self.fail('overlapping motion starts')
                self.active = {'start': stamp, 'end': None, 'kind': event}
                self.windows.append(self.active)
            elif event == 'feedback_standstill':
                if self.active is None:
                    self.fail('standstill without observed execution start')
                elif stamp < self.active['start']:
                    self.fail('reversed motion timestamps')
                else:
                    self.active['end'] = stamp
                    self.active = None
            return
        if kind != 'snapshot':
            self.fail('unrecognized evidence record')
            return
        self.events.append(record)
        required = ('stream_id', 'event_id', 'exception_type', 'exception_module', 'reason', 'location',
                    'action_stage', 'monotonic_s', 'wall_ns')
        if any(record.get(k) is None for k in required):
            self.fail('incomplete snapshot event')
            return
        if self.stream is None:
            self.stream = record['stream_id']
        if record['stream_id'] != self.stream or record['event_id'] != self.last_id + 1:
            self.fail('snapshot event stream gap or process change')
        self.last_id = record['event_id']
        if record.get('trace_required'):
            self.trace_required.add((record['stream_id'], record['event_id']))
        stamp = record['monotonic_s']
        inside = self.active is not None and stamp >= self.active['start']
        key = (record['exception_type'], record['exception_module'], record['reason'], record['location'])
        allowed = any(key == (x['exception_type'], x['exception_module'], x['reason'], x['location']) for x in ALLOWLIST)
        if not inside:
            self.fail('snapshot exception outside motion window')
        elif not allowed:
            self.fail('non-allowlisted snapshot exception inside motion window')
        elif record['action_stage'] not in ('executing', 'decelerating'):
            self.fail('snapshot action stage inconsistent with motion window')
        else:
            self.ignored += 1

    def finish(self, final=True):
        if self.last_checkpoint_total != self.last_id:
            self.fail('missing final snapshot checkpoint')
        if not self.trace_required <= self.traces:
            self.fail('required full traceback missing')
        if not self.checkpoints:
            self.fail('missing snapshot checkpoint')
        if final and not self.windows:
            self.fail('no actual execution window observed')
        if final and self.active is not None:
            self.fail('missing feedback standstill confirmation')
        return {'passed': not self.failures, 'failures': list(self.failures),
                'counted_gate_rejections': self.ignored, 'snapshot_events': len(self.events),
                'windows': self.windows, 'last_event_id': self.last_id}
