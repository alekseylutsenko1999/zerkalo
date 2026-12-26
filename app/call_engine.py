# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

import logging
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from .audio import AudioCapture
from .languages import normalize_code, whisper_code
from .speech import WhisperEngine, looks_unreliable
from .translator import Translator, looks_russian
from .vad import SpeechEvent, SpeechSegmenter

log = logging.getLogger('zerkalo.call')


@dataclass
class CallSubtitle:
    stream: str              # 'incoming' or 'outgoing'
    uid: int
    text: str                # original speech transcript
    translated: str          # what the viewer reads
    source_lang: str
    target_lang: str
    final: bool = False
    ok: bool = True
    error: str = ''
    timestamp: float = 0.0
    seconds: float = 0.0


def _norm(text: str) -> str:
    return re.sub(r'\s+', ' ', text).strip().casefold().strip(' .!?…')


class CallEngine:
    """Two-way speech translation: incoming loopback → RU, mic RU → target language."""

    def __init__(self, translator: Translator, whisper: WhisperEngine, *,
                 on_event=None, on_error=None, on_state=None,
                 capture_cls=AudioCapture):
        self.translator = translator
        self.whisper = whisper
        self.on_event = on_event
        self.on_error = on_error
        self.on_state = on_state
        self.capture_cls = capture_cls
        self.levels: dict[str, float] = {'incoming': 0.0, 'outgoing': 0.0}
        self.stats: dict[str, int] = {'incoming': 0, 'outgoing': 0}
        self._lock = threading.RLock()
        self._gen = 0
        self._active = False
        self._workers: dict[str, _DirectionWorker] = {}
        self._config: dict = {}

    @property
    def active(self) -> bool:
        return self._active

    def start(self, *, incoming_device: str = '', outgoing_device: str = '',
              target_lang: str = 'en', incoming_enabled: bool = True,
              outgoing_enabled: bool = True, incoming_language: str = 'auto',
              speech_hint: str = '') -> None:
        if not incoming_enabled and not outgoing_enabled:
            log.warning('call.start_rejected reason=no_directions')
            if self.on_error:
                self.on_error('session', 'Включите хотя бы одно направление перевода.')
            return
        if self._active:
            return
        with self._lock:
            self._gen += 1
            gen = self._gen
            self._active = True
            self._workers = {}
            self.stats = {'incoming': 0, 'outgoing': 0}
            self.levels = {'incoming': 0.0, 'outgoing': 0.0}
            self._config = {
                'incoming_device': incoming_device,
                'outgoing_device': outgoing_device,
                'target_lang': target_lang,
                'incoming_enabled': incoming_enabled,
                'outgoing_enabled': outgoing_enabled,
                'incoming_language': incoming_language or 'auto',
                'speech_hint': (speech_hint or '')[:300],
            }
        log.info('call.start incoming=%s outgoing=%s target=%s',
                 incoming_enabled, outgoing_enabled, target_lang)
        threading.Thread(target=self._bootstrap, args=(gen,), name='zerkalo-call-loader',
                         daemon=True).start()

    def _bootstrap(self, gen: int) -> None:
        self._state(gen, 'loading')
        try:
            self.whisper.load()
        except Exception as exc:
            log.exception('call.model_load_failed')
            if self._valid(gen):
                self._error(gen, 'session', f'Не удалось загрузить модель речи: {exc}')
                self._state(gen, 'error')
                with self._lock:
                    if self._gen == gen:
                        self._active = False
            return
        with self._lock:
            if self._gen != gen or not self._active:
                return
            cfg = dict(self._config)
        workers: list[_DirectionWorker] = []
        if cfg.get('incoming_enabled'):
            w = _DirectionWorker(self, gen, 'incoming', cfg.get('incoming_device', ''),
                                 'ru', cfg.get('incoming_language', 'auto'),
                                 cfg.get('speech_hint', ''))
            workers.append(w)
        if cfg.get('outgoing_enabled'):
            w = _DirectionWorker(self, gen, 'outgoing', cfg.get('outgoing_device', ''),
                                 cfg.get('target_lang', 'en'), 'ru', cfg.get('speech_hint', ''))
            workers.append(w)
        # Start the workers while holding the same lock as stop(): otherwise
        # stop() could see the registered workers, call stop() before they have
        # started, and then start() would revive the capture and leak it.
        with self._lock:
            if self._gen != gen or not self._active:
                return
            for w in workers:
                self._workers[w.kind] = w
            for w in workers:
                w.start()
        if self._valid(gen):
            log.info('call.active')
            self._state(gen, 'active')

    def stop(self) -> None:
        with self._lock:
            was_active = self._active
            self._gen += 1
            self._active = False
            workers = list(self._workers.values())
            self._workers = {}
            self.levels = {'incoming': 0.0, 'outgoing': 0.0}
        for w in workers:
            w.stop()
        close = getattr(self.whisper, 'close', None)
        if callable(close):
            try:
                close()  # remote Whisper: drop the SSH worker and free VPS RAM now
            except Exception:
                log.exception('call.whisper_close_failed')
        if was_active:
            log.info('call.stopped')
        if was_active and self.on_state:
            self.on_state('stopped')

    # --------------------------------------------------------------- callbacks
    def _valid(self, gen: int) -> bool:
        return self._active and self._gen == gen

    def _state(self, gen: int, name: str) -> None:
        if self.on_state and self._valid(gen):
            self.on_state(name)

    def _error(self, gen: int, kind: str, message: str) -> None:
        if self.on_error and self._valid(gen):
            log.warning('call.error kind=%s message=%s', kind, message)
            self.on_error(kind, message)

    def _set_level(self, gen: int, kind: str, value: float) -> None:
        if self._valid(gen):
            self.levels[kind] = value

    def _emit(self, gen: int, sub: CallSubtitle) -> None:
        if not self._valid(gen):
            return
        if sub.final:
            self.stats[sub.stream] = self.stats.get(sub.stream, 0) + 1
        log.debug('call.subtitle stream=%s final=%s chars=%d seconds=%.1f',
                  sub.stream, sub.final, len(sub.translated), sub.seconds)
        if self.on_event:
            self.on_event(sub)

    # ---------------------------------------------------------- test-friendly API
    def process_transcript(self, gen: int, kind: str, uid: int, ev: SpeechEvent,
                           incoming_language: str = 'auto', target_lang: str = 'en',
                           language_hint: str | None = None, fast: bool = False,
                           speech_hint: str = '',
                           timings: dict[str, float] | None = None,
                           should_abort: Callable[[], bool] | None = None) -> CallSubtitle | None:
        """Transcribe, translate and emit one segment. Returns the subtitle for tests."""
        incoming = kind == 'incoming'
        lang_hint = None
        if incoming:
            if language_hint:
                lang_hint = whisper_code(language_hint) or language_hint
            elif incoming_language and incoming_language != 'auto':
                lang_hint = whisper_code(incoming_language)
        else:
            lang_hint = 'ru'
        asr_started = time.perf_counter()
        # Until auto-detection confirms a language, use the user's chosen target
        # language (English by default) as the prompt/hotwords hint for incoming
        # speech. This gives the very first partial the domain vocabulary too.
        prompt_lang = lang_hint or (target_lang if incoming else 'ru')
        tr = self.whisper.transcribe(ev.audio, language=lang_hint,
                                     hotwords=WhisperEngine.hotwords_for(prompt_lang),
                                     initial_prompt=WhisperEngine.prompt_for(prompt_lang, speech_hint),
                                     fast=fast and not ev.final)
        if timings is not None:
            timings['asr_ms'] = round((time.perf_counter() - asr_started) * 1000, 1)
        text = (tr.text or '').strip()
        if not text:
            return None
        if looks_unreliable(tr):
            return None
        if incoming and looks_russian(text):
            return None
        # The ASR pass is already paid for, but if the final snapshot is waiting
        # now, skip the network translation of this obsolete partial.
        if should_abort is not None and should_abort():
            if timings is not None:
                timings['aborted'] = 1.0
            return None
        target = 'ru' if incoming else target_lang
        source = (normalize_code(tr.language) or 'auto') if incoming else 'ru'
        translate_started = time.perf_counter()
        item = self.translator.translate(text, target, source)
        if timings is not None:
            timings['translate_ms'] = round((time.perf_counter() - translate_started) * 1000, 1)
        if not item.ok:
            if ev.final:
                sub = CallSubtitle(kind, uid, text, '', item.detected or tr.language,
                                   target, True, False, item.error, time.time(), len(ev.audio) / 16000)
                return sub
            return None
        if incoming and item.detected == 'ru':
            return None
        if incoming and _norm(item.translated) == _norm(text):
            return None
        sub = CallSubtitle(kind, uid, text, item.translated.strip(),
                           item.detected or tr.language, target, ev.final, True, '',
                           time.time(), len(ev.audio) / 16000)
        return sub

class _DirectionWorker:
    def __init__(self, engine: CallEngine, gen: int, kind: str, device_name: str,
                 target_lang: str, language: str, speech_hint: str = ''):
        self.engine = engine
        self.gen = gen
        self.kind = kind
        self.target_lang = target_lang
        self.incoming_language = language
        self.speech_hint = speech_hint
        self._stop = threading.Event()
        self._pending_cv = threading.Condition()
        self._pending: dict[int, SpeechEvent] = {}
        self._finalized: set[int] = set()
        self._segmenter = SpeechSegmenter()
        self._last: dict[int, tuple[str, str, bool]] = {}
        self._lang_hint: str | None = None
        self._lang_hint_at = 0.0
        self._partials_muted_until = 0.0
        self._proc_thread: threading.Thread | None = None
        self.capture = engine.capture_cls(
            kind, device_name,
            on_audio=self._on_audio,
            on_level=lambda value: engine._set_level(gen, kind, value),
            on_error=lambda msg: engine._error(gen, kind, msg),
        )

    def start(self) -> None:
        if self._stop.is_set():
            return
        self._proc_thread = threading.Thread(target=self._process_loop,
                                             name=f'zerkalo-asr-{self.kind}', daemon=True)
        self._proc_thread.start()
        if self._stop.is_set():
            return
        self.capture.start()
        if self._stop.is_set():
            self.capture.stop()

    def stop(self) -> None:
        self._stop.set()
        self.capture.stop()
        with self._pending_cv:
            self._pending_cv.notify_all()

    def _on_audio(self, samples: np.ndarray) -> None:
        if self._stop.is_set():
            return
        try:
            events = self._segmenter.feed(samples)
        except Exception as exc:
            self.engine._error(self.gen, self.kind, f'Ошибка обработки звука: {exc}')
            return
        if not events:
            return
        with self._pending_cv:
            # One pending entry per utterance: a newer partial supersedes an older
            # snapshot of the same phrase. This bounds memory and stale work.
            for ev in events:
                self._pending[ev.uid] = ev
            self._pending_cv.notify_all()

    def _next_event(self) -> SpeechEvent | None:
        """Return the most useful pending item: a final first, else newest partial."""
        with self._pending_cv:
            while not self._stop.is_set():
                if self._pending:
                    finals = [uid for uid, item in self._pending.items() if item.final]
                    uid = finals[0] if finals else max(self._pending)
                    return self._pending.pop(uid)
                self._pending_cv.wait(0.25)
            return None

    def _has_pending_final(self, uid: int) -> bool:
        with self._pending_cv:
            item = self._pending.get(uid)
            return bool(item is not None and item.final)

    def _process_loop(self) -> None:
        while not self._stop.is_set():
            ev = self._next_event()
            if ev is None:
                break
            if not ev.final and ev.uid in self._finalized:
                continue  # a late snapshot of a phrase that was already finalized
            if not ev.final and time.monotonic() < self._partials_muted_until:
                continue  # under CPU pressure give every cycle to finals
            if (self.kind == 'incoming' and self.incoming_language == 'auto'
                    and self._lang_hint and time.monotonic() - self._lang_hint_at > 120.0):
                self._lang_hint = None
            dequeued_at = time.monotonic()
            timings: dict[str, float] = {}
            try:
                sub = self.engine.process_transcript(
                    self.gen, self.kind, ev.uid, ev,
                    incoming_language=self.incoming_language,
                    target_lang=self.target_lang,
                    language_hint=self._lang_hint,
                    fast=not ev.final,
                    speech_hint=self.speech_hint,
                    timings=timings,
                    should_abort=(None if ev.final else
                                  lambda uid=ev.uid: self._has_pending_final(uid)),
                )
                if sub is None:
                    continue
                # Do not discard a partial merely because a newer snapshot is
                # queued: the worker is single-threaded, so nothing newer has
                # been shown yet. Showing the just-computed text is faster than
                # a blank screen waiting for the next decode. Finals still win
                # in the queue and _finalized blocks any late partial.
                if self.kind == 'incoming' and self.incoming_language == 'auto' and sub.source_lang:
                    # Reuse language detection from any caption: otherwise a long first phrase
                    # repeats tiny language-ID for every partial.
                    self._lang_hint = whisper_code(sub.source_lang) or sub.source_lang
                    self._lang_hint_at = time.monotonic()
                # Avoid sending identical partial updates over and over.
                prev = self._last.get(ev.uid)
                if prev and prev == (sub.text, sub.translated, sub.final):
                    if sub.final:
                        self._finalized.add(ev.uid)
                    continue
                if prev and prev[2] and prev[:2] == (sub.text, sub.translated):
                    if sub.final:
                        self._finalized.add(ev.uid)
                    continue
                if not sub.final and hasattr(self._segmenter, 'note_partial_text'):
                    self._segmenter.note_partial_text(ev.uid, sub.text)
                self._last[ev.uid] = (sub.text, sub.translated, sub.final)
                if sub.final:
                    self._finalized.add(ev.uid)
                now = time.monotonic()
                latency = now - ev.created_at
                queue_ms = max(0.0, dequeued_at - ev.created_at) * 1000
                if sub.final:
                    if timings.get('asr_ms', 0.0) > 2500.0:
                        # Slow model under real call load: stop burning CPU on
                        # tentative tiny decodes for a few seconds so the finals
                        # (the captions the user actually needs) catch up.
                        self._partials_muted_until = time.monotonic() + 10.0
                        log.info('call.partials_muted kind=%s asr_ms=%d for_s=10',
                                 self.kind, round(timings.get('asr_ms', 0.0)))
                    log.info(
                        'call.final_latency kind=%s latency_ms=%d queue_ms=%d asr_ms=%d '
                        'translate_ms=%d audio_s=%.1f chars=%d',
                        self.kind, round(latency * 1000), round(queue_ms),
                        round(timings.get('asr_ms', 0)), round(timings.get('translate_ms', 0)),
                        len(ev.audio) / 16000, len(sub.translated),
                    )
                else:
                    log.debug('call.partial_latency kind=%s latency_ms=%d queue_ms=%d '
                              'asr_ms=%d translate_ms=%d',
                              self.kind, round(latency * 1000), round(queue_ms),
                              round(timings.get('asr_ms', 0)), round(timings.get('translate_ms', 0)))
                self.engine._emit(self.gen, sub)
                if len(self._last) > 40:
                    for key in list(self._last)[:-20]:
                        self._last.pop(key, None)
                        self._finalized.discard(key)
            except Exception as exc:
                log.exception('call.worker_failed kind=%s', self.kind)
                self.engine._error(self.gen, self.kind, f'Ошибка распознавания речи: {exc}')