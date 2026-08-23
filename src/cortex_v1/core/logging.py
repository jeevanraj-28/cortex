from __future__ import annotations

import logging
import sys
from pathlib import Path


class CortexFormatter(logging.Formatter):
    """Custom formatter with severity colors for terminal output."""

    COLORS = {
        "DEBUG": "\033[36m",    # cyan
        "INFO": "\033[32m",     # green
        "WARNING": "\033[33m",  # yellow
        "ERROR": "\033[31m",    # red
        "CRITICAL": "\033[1;31m",  # bold red
        "RESET": "\033[0m",
    }

    def format(self, record: logging.LogRecord) -> str:
        color = self.COLORS.get(record.levelname, self.COLORS["RESET"])
        reset = self.COLORS["RESET"]
        timestamp = self.formatTime(record, "%Y-%m-%d %H:%M:%S")
        level = f"{color}{record.levelname:8s}{reset}"
        
        msg = record.getMessage()
        if record.exc_info:
            if not record.exc_text:
                record.exc_text = self.formatException(record.exc_info)
        if record.exc_text:
            if msg and not msg.endswith("\n"):
                msg += "\n"
            msg += record.exc_text
        if record.stack_info:
            if msg and not msg.endswith("\n"):
                msg += "\n"
            msg += self.formatStack(record.stack_info)
            
        return f"[{timestamp}] {level} | {msg}"


def setup_logging(
    level: int = logging.INFO,
    log_file: Path | None = None,
    force_reconfigure: bool = False,
) -> logging.Logger:
    """Initialize or update Cortex logging configuration.

    Args:
        level: Minimum log level.
        log_file: Optional path to log file.
        force_reconfigure: If True, clear and rebuild handlers.

    Returns:
        Configured logger instance.
    """
    logger = logging.getLogger("cortex")
    logger.setLevel(level)

    if force_reconfigure or not logger.handlers:
        logger.handlers.clear()

        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(level)
        console_handler.setFormatter(CortexFormatter())
        logger.addHandler(console_handler)

        if log_file is not None:
            log_file.parent.mkdir(parents=True, exist_ok=True)
            file_handler = logging.FileHandler(log_file, encoding="utf-8")
            file_handler.setLevel(level)
            file_handler.setFormatter(logging.Formatter(
                "[{asctime}] {levelname:8s} | {message}",
                datefmt="%Y-%m-%d %H:%M:%S",
                style="{",
            ))
            logger.addHandler(file_handler)
    else:
        for handler in logger.handlers:
            handler.setLevel(level)

    return logger


# Default module-level logger
cortex_logger = setup_logging()