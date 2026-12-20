# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

import re
import threading
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class OCRBlock:
    text: str
    x: int
    y: int
    w: int
    h: int
    score: float

    @property
    def center(self) -> tuple[float, float]:
        return (self.x + self.w / 2, self.y + self.h / 2)


_SPACES = re.compile(r'\s+')
_WORD = re.compile(r'[A-Za-z\u00C0-\u024F\u0370-\u03FF\u0400-\u052F\u0590-\u06FF\u0900-\u097F\u0E00-\u0E7F\u3040-\u30FF\u3400-\u9FFF\uAC00-\uD7AF]')


def clean_text(text: str) -> str:
    return _SPACES.sub(' ', text or '').strip()


def has_words(text: str) -> bool:
    return len(_WORD.findall(text)) >= 2


class ScreenOCR:
    """PP-OCR v6 through RapidOCR. Everything runs locally on CPU."""

    def __init__(self, log_level: str = 'error'):
        self._ocr = None
        self._lock = threading.Lock()
        self._log_level = log_level

    def ensure(self):
        if self._ocr is None:
            from rapidocr import RapidOCR
            self._ocr = RapidOCR(params={
                'Global.log_level': self._log_level,
                'Global.max_side_len': 2000,
                'Det.limit_side_len': 736,
                'Det.limit_type': 'min',
                'Rec.rec_batch_num': 12,
            })
        return self._ocr

    def recognize(self, image: np.ndarray) -> list[OCRBlock]:
        """Return unique, reading-order text lines with their screen rectangles."""
        with self._lock:
            out = self.ensure()(image)
        txts = getattr(out, 'txts', None) or ()
        boxes = getattr(out, 'boxes', None)
        scores = getattr(out, 'scores', None) or ()
        if boxes is None:
            return []
        raw: list[OCRBlock] = []
        for i, text in enumerate(txts):
            txt = clean_text(str(text))
            if not has_words(txt):
                continue
            try:
                score = float(scores[i]) if i < len(scores) else 0.0
                pts = np.asarray(boxes[i], dtype=float)
                x0, y0 = float(pts[:, 0].min()), float(pts[:, 1].min())
                x1, y1 = float(pts[:, 0].max()), float(pts[:, 1].max())
            except Exception:
                continue
            if score < 0.45 or x1 - x0 < 4 or y1 - y0 < 4:
                continue
            raw.append(OCRBlock(txt, int(round(x0)), int(round(y0)),
                                int(round(x1 - x0)), int(round(y1 - y0)), score))
        raw.sort(key=lambda b: (round(b.y / 10), b.x))
        # identical lines (common in menus / repeated headers) are shown once
        seen: set[str] = set()
        result: list[OCRBlock] = []
        for block in raw:
            key = block.text.casefold()
            if key in seen:
                continue
            seen.add(key)
            result.append(block)
        return result