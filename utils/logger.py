"""
JARVIS Agent — Logging Utility
Provides beautiful, colored logging via the Rich library.
"""

import logging
import sys
import os
try:
    from rich.logging import RichHandler
    from rich.console import Console
    HAS_RICH = True
except ImportError:
    HAS_RICH = False

# Force UTF-8 on Windows
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# Shared console instance
if HAS_RICH:
    console = Console(force_terminal=True, force_jupyter=False)
else:
    console = None


def get_logger(name: str, level: int = logging.DEBUG) -> logging.Logger:
    """
    Create a logger. Uses Rich formatting if available, otherwise standard logging.

    Args:
        name: Logger name (usually __name__)
        level: Logging level

    Returns:
        Configured logger instance
    """
    logger = logging.getLogger(name)

    # Avoid adding duplicate handlers
    if not logger.handlers:
        logger.setLevel(level)

        if HAS_RICH:
            # Rich handler for beautiful console output
            rich_handler = RichHandler(
                console=console,
                show_time=True,
                show_path=False,
                markup=True,
                rich_tracebacks=True,
                tracebacks_show_locals=True,
            )
            rich_handler.setLevel(level)
            fmt = "%(message)s"
            rich_handler.setFormatter(logging.Formatter(fmt))
            logger.addHandler(rich_handler)
        else:
            # Standard fallback handler
            handler = logging.StreamHandler(sys.stdout)
            handler.setLevel(level)
            fmt = "[%(asctime)s] %(levelname)s: %(message)s"
            handler.setFormatter(logging.Formatter(fmt))
            logger.addHandler(handler)

        # Prevent propagation to root logger
        logger.propagate = False

    return logger
