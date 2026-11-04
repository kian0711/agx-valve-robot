"""Compatibility alias; implementation is owned by valve_perception."""
import sys as _sys
from importlib import import_module as _import_module
_impl = _import_module('valve_perception.valve_detector_node')
if __name__ == "__main__":
    _impl.main()
else:
    _sys.modules[__name__] = _impl
