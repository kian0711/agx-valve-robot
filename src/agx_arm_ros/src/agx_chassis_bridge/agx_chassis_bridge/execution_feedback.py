"""Read-only interpretation of SDK task receipts; never proves physical motion."""

def run_feedback(expected_id, run, elapsed_s, read_error=False):
    valid_id = isinstance(expected_id, (int, str)) and not isinstance(expected_id, bool) and str(expected_id) not in ('', '0')
    run = run if isinstance(run, dict) else {}
    matched = valid_id and type(run.get('run_id')) is type(expected_id) and run.get('run_id') == expected_id
    state = run.get('state') if matched and not read_error else None
    if state == 'finished':
        phase, message = 'software_complete', '底盘任务软件执行完成；尚未确认实际姿态，请现场核对'
    elif state in ('failed', 'cancelled', 'error'):
        phase, message = 'failed', '本次底盘任务失败或取消，请检查底盘任务日志及现场状态'
    elif elapsed_s >= 20:
        phase, message = 'unconfirmed', '20 秒内未确认本次执行结果；不要重复下发，请核对现场动作和底盘任务日志'
    elif read_error:
        phase, message = 'awaiting_feedback', '执行反馈暂不可读；指令可能仍在执行，不会自动重发'
    elif not valid_id:
        phase, message = 'awaiting_feedback', '请求已接受但未返回运行编号，无法关联执行结果'
    elif not matched:
        phase, message = 'awaiting_feedback', '请求已接受，等待本次运行编号对应的执行反馈'
    elif state == 'running':
        phase, message = 'executing', '底盘任务正在执行；尚未确认实际姿态'
    else:
        phase, message = 'accepted', '请求已接受，等待底盘开始执行'
    return {'phase': phase, 'message': message, 'run_id': expected_id,
            'matched': bool(matched), 'physical_verified': False,
            'elapsed_s': round(max(0, elapsed_s), 1),
            'terminal': phase in ('software_complete', 'failed', 'unconfirmed')}


def read_posture_run(client, unwrap, expected_id):
    """Completed runs leave current; match the retained report without resending."""
    current, read_error = {}, False
    try:
        current = unwrap(client.tasks_current_run())
    except Exception:
        read_error = True
    if run_feedback(expected_id, current, 0)['matched']:
        return current, False
    try:
        report = unwrap(client.tasks_run_report_current())
        if run_feedback(expected_id, report, 0)['matched']:
            return report, False
    except Exception:
        read_error = True
    return current, read_error
