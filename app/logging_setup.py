# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from .paths import DATA

ROOT_LOGGER = 'zerkalo'


def configure_logging(level: int = logging.INFO) -> logging.Logger:
    """Configure a small rotating diagnostics log in data/zerkalo.log.

    Log messages contain operational metadata only (state changes, counts and
    exception tracebacks) — never recognized speech, screen text or audio.
    """
    logger = logging.getLogger(ROOT_LOGGER)
    if getattr(logger, '_zerkalo_configured', False):
        return logger
    logger.setLevel(level)
    logger.propagate = False
    try:
        DATA.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(DATA / 'zerkalo.log', maxBytes=1_000_000,
                                      backupCount=3, encoding='utf-8')
        handler.setFormatter(logging.Formatter(
            '%(asctime)s %(levelname)-7s %(name)s | %(message)s'))
        logger.addHandler(handler)
    except OSError:
        logger.addHandler(logging.NullHandler())
    logger._zerkalo_configured = True
    return logger


def get_logger(name: str = '') -> logging.Logger:
    return logging.getLogger(f'{ROOT_LOGGER}.{name}' if name else ROOT_LOGGER)