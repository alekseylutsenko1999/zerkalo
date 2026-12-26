# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

import os
import re
import threading
from dataclasses import dataclass

import numpy as np

from .paths import MODELS


@dataclass(frozen=True)
class Transcription:
    text: str
    language: str = ''
    language_probability: float = 0.0
    duration: float = 0.0
    min_logprob: float = 0.0
    max_no_speech: float = 0.0
    max_compression: float = 0.0


_SPACE = re.compile(r'\s+')
_TAG = re.compile(r'^\s*[\[\(\<].*?[\]\)\>]\s*$')
_BAD = {
    'продолжение следует...', 'продолжение следует', 'спасибо за просмотр',
    'спасибо за просмотр!', 'подпишитесь на канал', 'субтитры сделал dimatorzok',
}


def normalize_audio_level(audio: np.ndarray) -> np.ndarray:
    """Remove DC and peak-normalize each speech segment for Whisper."""
    arr = np.ascontiguousarray(np.asarray(audio, dtype=np.float32).reshape(-1))
    if arr.size == 0:
        return arr
    peak = float(np.max(np.abs(arr)))
    if peak <= 1e-5:
        return arr
    arr = arr - float(np.mean(arr))
    peak = float(np.max(np.abs(arr)))
    if peak > 1e-5:
        arr = arr * (0.9 / peak)
    return arr


def clean_transcript(text: str) -> str:
    t = _SPACE.sub(' ', text or '').strip()
    if not t or _TAG.match(t):
        return ''
    if t.casefold().strip(' .!') in _BAD:
        return ''
    return t


def has_repetition_loop(text: str) -> bool:
    """Detect Whisper's typical "same phrase many times" failure mode."""
    words = re.findall(r"[\w’'-]+", (text or '').lower())
    n_words = len(words)
    for n in range(1, min(9, n_words // 3) + 1):
        for i in range(0, n_words - 3 * n + 1):
            seq = words[i:i + n]
            count = 1
            while words[i + count * n:i + (count + 1) * n] == seq:
                count += 1
            if count >= 3:
                return True
    return False


def looks_unreliable(tr: Transcription) -> bool:
    """Post-filter for rare Whisper hallucination loops and noise-only decodes."""
    if tr.min_logprob < -0.95:
        return True
    if tr.max_compression > 2.3:
        return True
    if has_repetition_loop(tr.text):
        return True
    if tr.max_no_speech > 0.75 and tr.min_logprob < -0.35:
        return True
    return False
def model_dir_for(key: str = 'base'):
    key = (key or 'base').lower()
    candidate = MODELS / f'whisper-{key}'
    if (candidate / 'model.bin').exists():
        return candidate
    return MODELS / 'whisper-base'


class WhisperEngine:
    """Local faster-whisper wrapper. One instance can be shared by both streams."""

    HOTWORDS = ('Python, FastAPI, Django, Docker, Kubernetes, backend, frontend, API, SQL, Git, '
                'CI/CD, microservices, distributed systems, architecture, deployment, database, '
                'testing, performance, latency, reliability, scalability, ZERKALO, Zerkalo')
    HOTWORDS_RU = ('Python, FastAPI, Django, Docker, Kubernetes, бэкенд, фронтенд, API, SQL, Git, '
                   'CI/CD, микросервисы, распределённые системы, архитектура, развёртывание, '
                   'тестирование, база данных, производительность, задержка, надёжность, '
                   'масштабируемость, ZERKALO, Zerkalo, Алексей')
    HOTWORDS_HE = ('Python, FastAPI, Django, Docker, Kubernetes, API, SQL, Git, CI/CD, '
                    'מיקרו־שירותים, מערכות מבוזרות, ארכיטקטורה, פריסה, בדיקות, '
                    'בסיס נתונים, ביצועים, זמינות, ZERKALO, Zerkalo')
    CONTEXT_HE = ('שיחת ריאיון עבודה או פגישת צוות על פיתוח תוכנה. הדובר מספר על הניסיון, '
                  'פרויקטים, התפקיד והאחריות שלו, ועונה על שאלות טכניות בנושא מערכות '
                  'מבוזרות, ארכיטקטורה, בדיקות ופריסה. שאלות נפוצות: ספר לי על עצמך; '
                  'מה הנקודות החזקות שלך? ספר לי על פרויקט מאתגר.')
    CONTEXT_EN = ('English job interview and work conversation about software engineering. '
                  'The speaker explains experience, projects, role and responsibilities, and answers '
                  'technical questions about distributed systems, architecture, testing and deployment. '
                  'Common questions: tell me about yourself; what are your strengths? '
                  'Could you tell me about a challenging project?')
    CONTEXT_RU = ('Собеседование и рабочая встреча по разработке программного обеспечения. '
                  'Говорящий рассказывает об опыте, проектах, роли и обязанностях, отвечает на '
                  'технические вопросы о распределённых системах, архитектуре, тестировании и '
                  'развёртывании. Частые вопросы: расскажите о себе; каковы ваши сильные стороны? '
                  'Расскажите о сложном проекте.')

    @classmethod
    def hotwords_for(cls, language: str | None) -> str:
        code = (language or '').lower().split('-')[0]
        return {'ru': cls.HOTWORDS_RU, 'he': cls.HOTWORDS_HE}.get(code, cls.HOTWORDS)

    @classmethod
    def prompt_for(cls, language: str | None, user_hint: str = '') -> str | None:
        """Fixed bilingual domain prompt plus optional user vocabulary/topic hint."""
        base = {'en': cls.CONTEXT_EN, 'ru': cls.CONTEXT_RU,
                'he': cls.CONTEXT_HE}.get((language or '').lower().split('-')[0])
        if base is None:
            return None
        hint = _SPACE.sub(' ', user_hint or '').strip()[:300]
        return f'{base} {hint}'.strip()

    def __init__(self, model_key: str = 'base', cpu_threads: int | None = None):
        self.model_key = model_key
        self.model_dir = model_dir_for(model_key)
        self.cpu_threads = cpu_threads or min(6, os.cpu_count() or 4)
        self._model = None
        self._detector = None
        self._load_lock = threading.Lock()
        self._infer_lock = threading.Lock()
        self._fast_infer_lock = threading.Lock()   # detector tiny model has its own mutex

    @property
    def loaded(self) -> bool:
        return self._model is not None

    def load(self) -> None:
        if self._model is not None:
            return
        with self._load_lock:
            if self._model is not None:
                return
            if not (self.model_dir / 'model.bin').exists():
                raise FileNotFoundError(f'Не найдена языковая модель: {self.model_dir}')
            from faster_whisper import WhisperModel
            self._model = WhisperModel(str(self.model_dir), device='cpu',
                                       compute_type='int8', cpu_threads=self.cpu_threads,
                                       num_workers=1, local_files_only=True)
            self._ensure_detector()

    def _ensure_detector(self) -> None:
        """A tiny model recognises the language quickly; base/small do the heavy lifting."""
        if self._detector is not None or self._model is None:
            return
        if self.model_key == 'tiny':
            self._detector = self._model
            return
        tiny_dir = MODELS / 'whisper-tiny'
        if not (tiny_dir / 'model.bin').exists():
            self._detector = self._model   # fall back to detecting with the main model
            return
        from faster_whisper import WhisperModel
        try:
            self._detector = WhisperModel(str(tiny_dir), device='cpu', compute_type='int8',
                                          cpu_threads=min(4, self.cpu_threads), num_workers=1,
                                          local_files_only=True)
        except Exception:
            self._detector = self._model

    def transcribe(self, audio: np.ndarray, language: str | None = None,
                   hotwords: str | None = None, fast: bool = False,
                   initial_prompt: str | None = None) -> Transcription:
        self.load()
        arr = np.ascontiguousarray(np.asarray(audio, dtype=np.float32).reshape(-1))
        if arr.size < 16000 * 0.15:
            return Transcription(text='', language=language or '', duration=arr.size / 16000)
        arr = normalize_audio_level(arr)
        detected_prob = 0.0
        # Partial captions use the already-loaded tiny detector: ~2x faster
        # than base on this class of CPU and immediately superseded by a
        # base-model final transcript when the phrase ends. The two model
        # instances have independent locks: main and partial passes may run
        # concurrently, so a tiny partial never blocks a final base decode.
        use_fast = bool(fast and self._detector is not None and self._detector is not self._model)
        model = self._detector if use_fast else self._model
        # Finals must win the CPU. Drop a partial decode while the main model is
        # busy, or while another tiny decode is already running: a missing
        # partial is better than delaying / losing the final caption.
        if use_fast:
            if self._infer_lock.locked() or not self._fast_infer_lock.acquire(blocking=False):
                return Transcription(text='', language=language or '', duration=arr.size / 16000)
            lock = self._fast_infer_lock
        else:
            lock = self._infer_lock
            lock.acquire()
        try:
            # Tiny model language ID is fast but not reliable on <3 s fragments.
            # For short first fragments let the main model detect language itself;
            # the call worker then reuses the confirmed language for later parts.
            if language is None and arr.size >= 16000 * 3.0 and self._detector is not None:
                try:
                    if use_fast:
                        guess, guess_prob, _all = self._detector.detect_language(
                            audio=arr[:16000 * 29], language_detection_segments=1)
                    else:
                        with self._fast_infer_lock:
                            guess, guess_prob, _all = self._detector.detect_language(
                                audio=arr[:16000 * 29], language_detection_segments=1)
                    if guess_prob >= 0.65:
                        language, detected_prob = guess, guess_prob
                except Exception:
                    pass
            segments, info = model.transcribe(
                arr, language=language, task='transcribe', beam_size=1, best_of=1,
                temperature=0.0, vad_filter=False, condition_on_previous_text=False,
                without_timestamps=True, word_timestamps=False, no_speech_threshold=0.6,
                compression_ratio_threshold=2.4, log_prob_threshold=-1.0,
                hotwords=hotwords, initial_prompt=initial_prompt,
            )
            parts: list[str] = []
            logprobs: list[float] = []
            no_speech: list[float] = []
            compressions: list[float] = []
            for seg in segments:
                piece = clean_transcript(seg.text)
                if piece:
                    parts.append(piece)
                    logprobs.append(float(getattr(seg, 'avg_logprob', 0.0) or 0.0))
                    no_speech.append(float(getattr(seg, 'no_speech_prob', 0.0) or 0.0))
                    compressions.append(float(getattr(seg, 'compression_ratio', 0.0) or 0.0))
        finally:
            lock.release()
        text = clean_transcript(' '.join(parts))
        lang = (getattr(info, 'language', '') or language or '').lower()
        prob = float(detected_prob) if detected_prob else float(getattr(info, 'language_probability', 0.0) or 0.0)
        return Transcription(text=text, language=lang,
                             language_probability=prob,
                             duration=float(getattr(info, 'duration', arr.size / 16000) or 0.0),
                             min_logprob=(min(logprobs) if logprobs else 0.0),
                             max_no_speech=(max(no_speech) if no_speech else 0.0),
                             max_compression=(max(compressions) if compressions else 0.0))