"""Run arm-domain tests behind the existing offline hardware isolation."""
from pathlib import Path
import sys

ROOT = next(parent for parent in Path(__file__).resolve().parents
            if (parent / 'test_support/agx_test_plugin.py').is_file())
sys.path.insert(0, str(ROOT / 'test_support'))
pytest_plugins = ('agx_test_plugin',)
