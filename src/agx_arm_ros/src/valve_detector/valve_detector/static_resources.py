"""Compatibility alias; implementation is owned by agx_studio_common."""
import sys as _sys
from importlib import import_module as _import_module
_impl = _import_module('agx_studio_common.static_resources')
if __name__ == "__main__":
    _impl.main()
else:
    _sys.modules[__name__] = _impl
