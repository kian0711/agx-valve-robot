"""Compatibility alias; implementation is owned by agx_task_workflow."""
import sys as _sys
from importlib import import_module as _import_module
_impl = _import_module('agx_task_workflow.handle_motor_pair')
if __name__ == "__main__":
    _impl.main()
else:
    _sys.modules[__name__] = _impl
