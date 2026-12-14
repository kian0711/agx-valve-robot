"""Optional task-only Studio page and listener sharing a single login policy."""
import inspect
import logging

from .gateway_login_v1 import GatewayLogin
from .studio_display_v1 import StudioDisplay
from .task_display_host_v1 import TaskDisplayHost

_LOG = logging.getLogger(__name__)


class TaskDisplayBinding:
    def __init__(self, security, workflow_type, environment, reserved_ports):
        if "report_tasks" not in inspect.signature(workflow_type).parameters:
            raise ValueError("reporting workflow required")
        origin = environment["AGX_TASK_DISPLAY_ORIGIN"]
        port = environment["AGX_TASK_DISPLAY_PORT"]
        if (not port.isascii() or not port.isdecimal() or not 1024 <= int(port) <= 65535
                or int(port) in (*reserved_ports, 8098)):
            raise ValueError("dedicated display port required")
        self.port = int(port)
        self.login = GatewayLogin(security, origin, {"task"})
        # Resolve the optional imports before the host constructs its one
        # workflow owner. Never retry construction after a worker may exist.
        from agx_task_workflow.task_feed import ReportingDogOps
        if not callable(ReportingDogOps):
            raise ValueError("reporting owner required")
        StudioDisplay.check_assets()
        self._page = StudioDisplay(security, self._verify)
        self.host = None

    def start(self, workflow):
        if self.host is not None:
            return
        try:
            self.host = TaskDisplayHost(workflow, self.login, port=self.port)
            self.host.start()
        except Exception:
            _LOG.warning("Task display startup failed. Keeping legacy Studio.")

    def _ready(self):
        return self.host is not None and self.host.diagnostics()["state"] == "running"

    def _verify(self, headers):
        return self._ready() and self.login.verify_login(headers)

    def attach(self, raw):
        return self._page.attach(raw) if self._ready() else raw

    def serve(self, handler):
        return self._page.serve(handler)

    def request_close(self):
        if self.host is not None:
            self.host.request_close()

    def close(self):
        if self.host is not None and not self.host.close(timeout=2):
            _LOG.warning("Task display shutdown timed out.")
