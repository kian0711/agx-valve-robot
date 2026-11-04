"""Strict acceptance accounting with synthetic events and no hardware access."""
import ast
import copy
import json
from pathlib import Path
from unittest.mock import Mock
import pytest
from agx_studio_common.snapshot_acceptance import ALLOWLIST, SnapshotReview
from test_snapshot_diagnostics import snapshot_arm
from source_layout import source_file


def motion(event, t):
    return {'record_type':'motion', 'event':event, 'monotonic_s':t}


def event(t=2., identity=1, key=0):
    return dict(copy.deepcopy(ALLOWLIST[key]), record_type='snapshot', stream_id='test',
                event_id=identity, monotonic_s=t, wall_ns=int(t*1e9),
                action_stage='executing', trace_required=True)


def finish(state, total):
    state.ingest({'record_type':'checkpoint','stream_id':'test','event_total':total,'recording_failed':False})
    return state.finish()


def add(state, data):
    state.ingest(data)
    state.ingest({'record_type':'trace','stream_id':'test','event_id':data['event_id'],
                  'complete_traceback':True})


def test_outside_exception_is_always_recorded_and_blocks():
    arm,snap,logger=snapshot_arm('none');arm.joints.velocity[0]=.11
    snap();arm.joints.velocity=[0.]*7;snap();arm.joints.velocity[0]=.11;snap()
    events=[json.loads(c.args[0].split('SNAPSHOT_EVENT ',1)[1]) for c in logger.error.call_args_list if c.args[0].startswith('SNAPSHOT_EVENT ')]
    assert [e['event_id'] for e in events]==[1,2]
    state=SnapshotReview();add(state,dict(events[1],record_type='snapshot'))
    assert not finish(state,2)['passed']
    assert 'snapshot exception outside motion window' in state.failures


@pytest.mark.parametrize('change',[{'reason':'different ValueError'}, {'exception_module':'foreign'},
    {'location':{'file':'agx_arm_bridge/arm_bridge.py','function':'other','line':446}}])
def test_non_allowlisted_valueerror_blocks(change):
    state=SnapshotReview();state.ingest(motion('driver_execution_started',1.));data=event();data.update(change);add(state,data);state.ingest(motion('feedback_standstill',3.))
    assert not finish(state,1)['passed']
    assert 'non-allowlisted snapshot exception inside motion window' in state.failures


def test_exact_gate_is_counted_and_deceleration_remains_inside():
    state=SnapshotReview();state.ingest(motion('driver_execution_started',1.));add(state,event())
    data=event(3.,2,1);data['action_stage']='decelerating';add(state,data)
    # A release/driver-closed/service-ack is deliberately not a window boundary.
    state.ingest(motion('driver_halt_complete',2.5))
    state.ingest(motion('feedback_standstill',4.));result=finish(state,2)
    assert result['passed'] and result['counted_gate_rejections']==2
    assert result['windows'][0]['end']==4.


@pytest.mark.parametrize('problem',['lost_event','lost_trace','lost_checkpoint','lost_standstill','recording_failed'])
def test_incomplete_evidence_fails_closed(problem):
    state=SnapshotReview();state.ingest(motion('driver_execution_started',1.));data=event(identity=2 if problem=='lost_event' else 1);state.ingest(data)
    if problem!='lost_trace':state.ingest({'record_type':'trace','stream_id':'test','event_id':data['event_id'],'complete_traceback':True})
    if problem!='lost_standstill':state.ingest(motion('feedback_standstill',3.))
    if problem!='lost_checkpoint':state.ingest({'record_type':'checkpoint','stream_id':'test','event_total':data['event_id'],'recording_failed':problem=='recording_failed'})
    assert not state.finish()['passed']


def test_allowlist_exact_throw_sites_match_current_source():
    for item in ALLOWLIST:
        file=item['location']['file'];path=source_file('arm_bridge' if file.startswith('agx_arm_bridge/') else 'web_arm')
        tree=ast.parse(path.read_text());function=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name==item['location']['function'])
        node=next(n for n in ast.walk(function) if isinstance(n,ast.Raise) and n.lineno==item['location']['line'])
        assert node.exc.func.id=='ValueError' and node.exc.args[0].value==item['reason']


def test_uncaught_snapshot_error_is_recorded_and_rethrown():
    arm,snap,logger=snapshot_arm('none')
    def broken():raise RuntimeError('geometry invalid')
    arm.geometry=broken
    with pytest.raises(RuntimeError,match='geometry invalid'):snap()
    assert arm._snapshot_event_total==1
    assert any(c.args[0].startswith('SNAPSHOT_EVENT ') and 'geometry invalid' in c.args[0] for c in logger.error.call_args_list)


def test_missing_last_event_detected_by_checkpoint():
    state=SnapshotReview();state.ingest(motion('driver_execution_started',1.));add(state,event());state.ingest(motion('feedback_standstill',3.))
    assert not finish(state,2)['passed']
    assert 'snapshot events missing from journal' in state.failures


def test_open_deceleration_window_only_blocks_at_final_review():
    state=SnapshotReview();state.ingest(motion('driver_execution_started',1.));data=event(key=1);data['action_stage']='decelerating';add(state,data)
    state.ingest({'record_type':'checkpoint','stream_id':'test','event_total':1,'recording_failed':False})
    assert state.finish(final=False)['passed']
    assert not state.finish(final=True)['passed']


def test_collector_requires_trace_and_watcher_dispatches_only_rollback(tmp_path,monkeypatch):
    import runpy
    import sys
    root=source_file('arm_bridge').parents[5]
    monkeypatch.syspath_prepend(str(root/'tools'))
    import field_snapshot_watch as watch
    base=tmp_path/'prepared';base.mkdir();(base/'field-session.json').write_text(json.dumps({'phase':'S1'}))
    calls=[]
    def fake_run(argv,**kwargs):
        calls.append(argv)
        return type('Result',(),{'returncode':0})()
    monkeypatch.setattr(watch.subprocess,'run',fake_run)
    result=watch.rollback(base,'non-allowlisted exception',execute=True)
    assert result['rollback_exit']==0
    assert calls==[['bash',str(base/'rollback.sh'),'--execute','--field-ready']]
    assert json.loads((base/'field-session.json').read_text())['phase']=='rollback'


def test_motion_start_is_after_sdk_call_not_driver_gate_open():
    from agx_studio_common.stop_trace import stamp_target
    log=Mock();node=type('Node',(),{'get_logger':lambda self:log})()
    diagnostics={'sdk_frames':0,'started_at':1.}
    stamp_target(diagnostics,node=node)
    assert 'driver_execution_started' in log.info.call_args.args[0]
    assert diagnostics['last_sdk_target_monotonic_ns']>0
    diagnostics['sdk_frames']=1;stamp_target(diagnostics,node=node)
    assert log.info.call_count==1


def test_existing_stop_fault_flag_still_blocks_even_with_whitelisted_gate():
    state=SnapshotReview();state.ingest(motion('driver_execution_started',1.));add(state,event(key=1));state.ingest(motion('feedback_standstill',3.))
    state.ingest({'record_type':'checkpoint','stream_id':'test','event_total':1,'recording_failed':False,'stop_fault_reported':True})
    assert not state.finish()['passed']
    assert 'existing stop confirmation fault' in state.failures
