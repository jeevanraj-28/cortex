import logging
from pathlib import Path

from cortex_v1.core.logging import CortexFormatter, setup_logging


def test_formatter_formatting():
    formatter = CortexFormatter()
    record = logging.LogRecord(
        name="cortex",
        level=logging.INFO,
        pathname="test.py",
        lineno=1,
        msg="System metric recorded",
        args=(),
        exc_info=None,
    )
    formatted = formatter.format(record)
    assert "INFO" in formatted
    assert "System metric recorded" in formatted
    # Verify no double formatting (should only have one formatted time bracket)
    assert formatted.count("[20") <= 1


def test_setup_logging_console_and_file(tmp_path: Path):
    log_file = tmp_path / "test.log"
    logger = setup_logging(level=logging.DEBUG, log_file=log_file, force_reconfigure=True)

    assert logger.level == logging.DEBUG
    assert len(logger.handlers) == 2

    logger.debug("Debug event message")
    logger.info("Info event message")

    assert log_file.exists()
    content = log_file.read_text(encoding="utf-8")
    assert "Debug event message" in content
    assert "Info event message" in content


def test_setup_logging_reconfiguration():
    logger = setup_logging(level=logging.WARNING, force_reconfigure=True)
    assert logger.level == logging.WARNING

    # Reconfigure level without resetting handlers
    logger = setup_logging(level=logging.INFO, force_reconfigure=False)
    assert logger.level == logging.INFO
    for h in logger.handlers:
        assert h.level == logging.INFO
