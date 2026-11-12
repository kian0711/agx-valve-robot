"""Compatibility alias; implementation belongs to the arm domain."""
import sys as _sys
from importlib import import_module as _import_module
_sys.modules[__name__] = _import_module('agx_arm_bridge.snapshot_diagnostics')
