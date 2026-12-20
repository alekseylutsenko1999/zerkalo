# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations


def warmup() -> None:
    """Import large optional stacks on the main thread before any workers start.

    PySide6 installs an import hook that performs source inspection. On Windows
    that inspection can be extremely slow when first triggered from a background
    thread while the Qt event loop is running. Pre-importing on the main thread
    keeps first use responsive and avoids surprising multi-second stalls.
    """
    try:
        from rapidocr import RapidOCR  # noqa: F401
    except Exception:
        pass
    try:
        from faster_whisper import WhisperModel  # noqa: F401
    except Exception:
        pass