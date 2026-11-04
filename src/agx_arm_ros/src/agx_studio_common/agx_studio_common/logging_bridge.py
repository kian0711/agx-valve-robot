"""Mode-aware module logging, with a separate always-visible safety channel."""
import logging
import threading

_lock = threading.RLock()
_fallback = logging.getLogger('agx.logging_fallback')


class RosLogHandler(logging.Handler):
    """Forward static module context to ROS; never propagate sink failures."""

    def __init__(self, sink):
        super().__init__()
        self.sink = sink
        self.safety_sink = sink.get_child('safety')
        self.safety_sink.set_level(logging.ERROR)

    def emit(self, record):
        try:
            level = ('fatal' if record.levelno >= logging.CRITICAL else
                     'error' if record.levelno >= logging.ERROR else
                     'warning' if record.levelno >= logging.WARNING else
                     'info' if record.levelno >= logging.INFO else 'debug')
            sink = self.safety_sink if record.name.startswith('valve_detector.safety.') else self.sink
            # No exception repr or request body is appended by this adapter.
            getattr(sink, level)(record.getMessage())
        except Exception:
            _fallback.error('ROS logging bridge failed; module record dropped')


def configure_module_logging(mode, ros_logger=None):
    """Apply a process startup snapshot; do not read configuration or touch hardware."""
    level = logging.INFO if mode.mode == 'production' else getattr(logging, mode.log_level.upper())
    with _lock:
        parent = logging.getLogger('valve_detector')
        parent.setLevel(level)
        logging.getLogger('valve_detector.safety').setLevel(logging.ERROR)
        if ros_logger is not None:
            handler = RosLogHandler(ros_logger)
            for current in tuple(parent.handlers):
                if isinstance(current, RosLogHandler):
                    parent.removeHandler(current)
            parent.addHandler(handler)
        # Root handlers remain available to CLI/test consumers; no basicConfig overwrite.
        parent.debug('Python module logging configured for debug mode')
