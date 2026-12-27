# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

import logging
import threading
import time
from collections import Counter
from dataclasses import dataclass, field

import numpy as np

from .ocr import OCRBlock, ScreenOCR
from .screen_capture import capture_monitor
from .translator import Translator, looks_russian

log = logging.getLogger('zerkalo.screen')


@dataclass
class ScreenItem:
    original: str
    translated: str
    detected: str
    box: OCRBlock
    ok: bool = True
    error: str = ''


@dataclass
class ScreenResult:
    frame: np.ndarray
    boxes: list[OCRBlock] = field(default_factory=list)
    items: list[ScreenItem] = field(default_factory=list)
    elapsed_ms: int = 0
    timestamp: float = 0.0
    source_lang: str = ''
    skipped_ru: int = 0
    monitor: int = 0


class ScreenEngine:
    """Continuously captures a display, OCRs it locally and translates text."""

    def __init__(self, translator: Translator, ocr: ScreenOCR | None = None):
        self.translator = translator
        self.ocr = ocr or ScreenOCR()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._lock = threading.Lock()
        self._gen = 0
        self._auto = True
        self._interval = 2.5
        self._monitor = 0
        self._active = False
        self._on_result = None
        self._on_status = None
        self._on_error = None
        self._before_capture = None
        self._after_capture = None

    # --------------------------------------------------------------- controls
    @property
    def active(self) -> bool:
        return self._active

    def start(self, monitor: int, auto: bool, interval: float, *,
              on_result, on_status, on_error) -> None:
        if self._active:
            self.stop()
        log.info('screen.start monitor=%s auto=%s interval=%s', monitor, auto, interval)
        with self._lock:
            self._gen += 1
            gen = self._gen
            self._monitor = monitor
            self._auto = auto
            self._interval = max(1.0, float(interval))
            self._on_result = on_result
            self._on_status = on_status
            self._on_error = on_error
            self._stop = threading.Event()
            self._wake = threading.Event()
            self._active = True
            self._thread = threading.Thread(target=self._run, args=(gen,),
                                            name='zerkalo-screen', daemon=True)
            self._thread.start()

    def set_capture_hooks(self, before=None, after=None) -> None:
        """Hooks around the raw screenshot (used on Linux to hide our own overlay)."""
        self._before_capture = before
        self._after_capture = after

    def update_options(self, *, auto: bool | None = None, interval: float | None = None):
        with self._lock:
            if auto is not None:
                self._auto = auto
            if interval is not None:
                self._interval = max(1.0, float(interval))
            wake = self._wake
        wake.set()

    def scan_now(self) -> None:
        with self._lock:
            self._wake.set()

    def stop(self) -> None:
        with self._lock:
            was_active = self._active
            self._gen += 1
            self._active = False
            self._stop.set()
            self._wake.set()
            t = self._thread
            self._thread = None
        if t and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=0.8)
        if was_active:
            log.info('screen.stopped')

    # ----------------------------------------------------------------- worker
    def _run(self, gen: int) -> None:
        while True:
            with self._lock:
                if self._gen != gen or self._stop.is_set():
                    return
                wake = self._wake
                monitor = self._monitor
                auto = self._auto
                interval = self._interval
            self._status(gen, 'scanning')
            try:
                before_capture = self._before_capture
                if before_capture is not None:
                    before_capture()
                try:
                    frame = capture_monitor(monitor)
                finally:
                    after_capture = self._after_capture
                    if after_capture is not None:
                        after_capture()
                t0 = time.time()
                blocks = self.ocr.recognize(frame)
                with self._lock:
                    if self._gen != gen or self._stop.is_set(): return
                    curr_monitor = self._monitor
                if curr_monitor != monitor:
                    continue
                result = self._build_result(frame, blocks, t0)
                result.monitor = monitor
                with self._lock:
                    if self._gen != gen or self._stop.is_set(): return
                    cb = self._on_result
                if cb:
                    cb(result)
                self._status(gen, 'result')
            except Exception as exc:
                log.exception('screen.scan_failed')
                with self._lock:
                    if self._gen != gen or self._stop.is_set(): return
                    cb = self._on_error
                if cb:
                    cb(self._friendly_error(exc))
                self._status(gen, 'error')
                # keep waiting for manual retry: no tight error loop
                with self._lock:
                    if self._gen != gen or self._stop.is_set(): return
                    # fall through to wait logic
            with self._lock:
                if self._gen != gen or self._stop.is_set(): return
                auto = self._auto
                interval = self._interval
                wake = self._wake
            if auto:
                # wake may be set by scan_now/update_options before clear -> handle
                wake.wait(interval)
            else:
                wake.wait()
            wake.clear()

    def _status(self, gen: int, state: str) -> None:
        with self._lock:
            if self._gen != gen:
                return
            cb = self._on_status
        if cb:
            cb(state)

    # -------------------------------------------------------------- transform
    def _build_result(self, frame: np.ndarray, blocks: list[OCRBlock], t0: float) -> ScreenResult:
        result = ScreenResult(frame=frame, boxes=blocks, timestamp=time.time())
        candidates: list[OCRBlock] = []
        for b in blocks:
            if looks_russian(b.text):
                result.skipped_ru += 1
                continue
            candidates.append(b)
        result.elapsed_ms = int((time.time() - t0) * 1000)
        if not candidates:
            return result
        # translate each distinct line once even when it appears in several places
        unique: list[str] = []
        seen: set[str] = set()
        for b in candidates:
            key = b.text.casefold()
            if key in seen:
                continue
            seen.add(key); unique.append(b.text)
        # Protect the translator from an unexpectedly huge screen.
        unique_for_translation = unique[:90]
        tr = self.translator.translate_batch(unique_for_translation, 'ru', 'auto')
        by_text = {text.casefold(): item
                   for text, item in zip(unique_for_translation, tr, strict=True)}
        languages: Counter[str] = Counter()
        failures = 0
        # Re-apply each distinct translation to every OCR box where it occurs.
        # (One translation request per unique text, but no duplicate gets skipped.)
        for block in candidates:
            text = block.text
            item = by_text.get(text.casefold())
            if item is None:
                continue
            if not item.ok:
                failures += 1
                result.items.append(ScreenItem(text, '', item.detected or '', block, False, item.error))
                continue
            if item.detected == 'ru':
                result.skipped_ru += 1
                continue
            if not item.translated:
                continue
            languages[item.detected] += 1
            if item.translated.strip().casefold() == text.strip().casefold():
                continue
            result.items.append(ScreenItem(text, item.translated, item.detected, block, True))
        if languages:
            common = languages.most_common()
            result.source_lang = common[0][0] if len(common) == 1 or common[0][1] > common[1][1] else 'mixed'
        result.elapsed_ms = int((time.time() - t0) * 1000)
        return result

    @staticmethod
    def _friendly_error(exc: Exception) -> str:
        text = str(exc)
        if 'screen' in text.lower() or 'экран' in text.lower():
            return text
        return f'Не удалось прочитать экран: {text[:160]}'
