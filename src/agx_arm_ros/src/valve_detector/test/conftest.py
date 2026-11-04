"""Keep process-wide logging snapshots isolated between tests."""
import logging
import pytest


@pytest.fixture(autouse=True)
def restore_module_logging():
    def current():
        return {name: value for name, value in logging.Logger.manager.loggerDict.items()
                if name.startswith('valve_detector') and isinstance(value, logging.Logger)}
    before = {name: (logger.level, list(logger.handlers), logger.propagate)
              for name, logger in current().items()}
    yield
    for name, logger in current().items():
        level, handlers, propagate = before.get(name, (logging.NOTSET, [], True))
        logger.setLevel(level)
        logger.handlers[:] = handlers
        logger.propagate = propagate
