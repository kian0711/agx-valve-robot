"""Shared pytest mode fixture and mandatory offline isolation."""
import os
from pathlib import Path
import tempfile
import unittest
import pytest
from agx_test_guard import install


def pytest_addoption(parser):
    """Select a matrix leg or parameterize ordinary pytest functions by default."""
    parser.addoption('--agx-startup-mode', choices=['production', 'debug'], default=None)
    parser.addoption('--agx-isolation-log', default='/tmp/agx-test-isolation.jsonl')


def pytest_configure(config):
    """Install isolation before importing test modules and register markers."""
    install(config.getoption('--agx-isolation-log'))
    home = Path(tempfile.mkdtemp(prefix='agx-pytest-home-', dir='/tmp'))
    os.environ.update(HOME=str(home), XDG_CONFIG_HOME=str(home / '.config'),
                      XDG_STATE_HOME=str(home / '.local/state'))
    for marker in ['hardware: manual operator-only verification, excluded offline',
                   'copyright: license check', 'linter: static quality check',
                   'flake8: Python style check', 'pep257: docstring check']:
        config.addinivalue_line('markers', marker)


def pytest_generate_tests(metafunc):
    """Parameterize pytest functions; unittest cases use separate process matrix legs."""
    if 'agx_startup_mode' not in metafunc.fixturenames:
        return
    if metafunc.cls is not None and issubclass(metafunc.cls, unittest.TestCase):
        return
    selected = metafunc.config.getoption('--agx-startup-mode')
    modes = [selected] if selected else ['production', 'debug']
    metafunc.parametrize('agx_startup_mode', modes, indirect=True)


@pytest.fixture(autouse=True)
def agx_startup_mode(request, monkeypatch):
    """Start every case in the selected mode, including unittest autouse fixtures."""
    mode = getattr(request, 'param', None) or request.config.getoption('--agx-startup-mode')
    mode = mode or 'production'
    monkeypatch.setenv('AGX_MODE', mode)
    return mode


def pytest_collection_modifyitems(items):
    """Never execute physical operator procedures in the offline suite."""
    for item in items:
        if item.get_closest_marker('hardware'):
            item.add_marker(pytest.mark.skip(reason='manual hardware procedure; never run offline'))
