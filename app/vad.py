# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field

import numpy as np
import webrtcvad

SR = 16000
FRAME_MS = 30
FRAME = SR * FRAME_MS // 1000  # 480 samples


@dataclass
class SpeechEvent:
    audio: np.ndarray       # float32, mono, 16 kHz
    final: bool
    uid: int
    created_at: float = field(default_factory=time.monotonic)


class SpeechSegmenter:
    """Cheap energy + WebRTC VAD segmentation with early partial transcripts."""

    def __init__(self):
        self.vad = webrtcvad.Vad(2)
        self._pending = np.zeros(0, dtype=np.float32)
        self._pre = deque(maxlen=12)       # 360 ms pre-roll
        self._frames: list[np.ndarray] = []
        self._collecting = False
        self._voiced = 0
        self._silence = 0
        self._last_voiced = 0
        self._uid = 0
        self._noise = 0.003
        self._next_partial = 0.0

        self.partial_start_s = 0.6
        self.partial_every_s = 2.0
        self.silence_limit = 34          # ~1 s: keep phrases coherent
        self.early_silence_limit = 24    # ~0.72 s when last text ended a sentence
        self._early_end = False
        self.min_voiced = 4              # 120 ms
        self.max_s = 16.0

    def feed(self, samples: np.ndarray) -> list[SpeechEvent]:
        if samples is None or len(samples) == 0:
            return []
        arr = np.asarray(samples, dtype=np.float32).reshape(-1)
        if len(self._pending):
            arr = np.concatenate([self._pending, arr])
        n = len(arr) // FRAME * FRAME
        self._pending = arr[n:].copy()
        events: list[SpeechEvent] = []
        for i in range(0, n, FRAME):
            ev = self._process(arr[i:i + FRAME])
            if ev is not None:
                events.append(ev)
        return events

    def flush(self) -> SpeechEvent | None:
        if self._collecting and self._voiced >= self.min_voiced:
            ev = self._finish(final=True)
            self._pending = np.zeros(0, dtype=np.float32)
            return ev
        return None

    # ------------------------------------------------------------------ frame
    def _process(self, frame: np.ndarray) -> SpeechEvent | None:
        rms = float(np.sqrt(np.mean(frame.astype(np.float32) ** 2)))
        pcm = (np.clip(frame, -1.0, 1.0) * 32767.0).astype('<i2').tobytes()
        try:
            vad_flag = self.vad.is_speech(pcm, SR)
        except Exception:
            vad_flag = False
        gate = max(0.0022, min(0.035, self._noise * 2.2))
        voiced = bool(vad_flag and rms > gate)
        if not voiced and rms > max(0.035, gate * 4):
            voiced = True

        if not self._collecting:
            if not voiced:
                if rms < gate:
                    self._noise = self._noise * 0.995 + min(rms, 0.02) * 0.005
                self._pre.append(frame.copy())
                return None
            # start with the pre-roll so we do not clip the first syllable
            self._collecting = True
            self._uid += 1
            self._frames = list(self._pre) + [frame.copy()]
            self._voiced = 1
            self._silence = 0
            self._last_voiced = len(self._frames) - 1
            self._next_partial = self.partial_start_s
            self._pre.clear()
            return None

        self._frames.append(frame.copy())
        if voiced:
            self._voiced += 1
            self._silence = 0
            self._early_end = False
            self._last_voiced = len(self._frames) - 1
        else:
            self._silence += 1

        duration = len(self._frames) * FRAME_MS / 1000.0
        # End-of-turn gets priority over another partial. If the last tiny
        # transcript ended with .?!, wait 0.72 s instead of 1.02 s; a new voiced
        # frame cancels this hint immediately.
        end_limit = self.early_silence_limit if self._early_end else self.silence_limit
        if self._silence >= end_limit:
            if self._voiced >= self.min_voiced:
                return self._finish(final=True)
            # A <120 ms blip is not a phrase. Drop it and, crucially, reset the
            # collector: before this fix it stayed open until max_s (16 s) and
            # swallowed every following phrase into one useless recording.
            self._discard()
            return None
        # Early, tentative subtitles while a person is still speaking.
        if self._voiced >= self.min_voiced and duration >= self._next_partial:
            self._next_partial = duration + self.partial_every_s
            return SpeechEvent(self._concat(), final=False, uid=self._uid)
        if duration >= self.max_s:
            if self._voiced >= self.min_voiced:
                return self._finish(final=True)
            self._discard()
        return None

    def note_partial_text(self, uid: int, text: str) -> None:
        """Allow a shorter pause after a complete-looking sentence."""
        if (self._collecting and uid == self._uid and self._voiced >= self.min_voiced
                and (text or '').rstrip().endswith(('.', '?', '!'))):
            self._early_end = True

    def _concat(self) -> np.ndarray:
        return np.ascontiguousarray(np.concatenate(self._frames), dtype=np.float32)

    def _discard(self) -> None:
        self._collecting = False
        self._early_end = False
        self._frames = []
        self._voiced = 0
        self._silence = 0
        self._last_voiced = 0
        self._pre.clear()

    def _finish(self, final: bool) -> SpeechEvent:
        # keep a little trailing context but trim most of the silence
        end = min(len(self._frames), self._last_voiced + 1 + 8)
        audio = np.ascontiguousarray(np.concatenate(self._frames[:end]), dtype=np.float32)
        ev = SpeechEvent(audio, final=final, uid=self._uid)
        self._discard()
        return ev