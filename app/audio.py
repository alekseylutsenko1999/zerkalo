# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

import threading
import time
from collections.abc import Callable

import numpy as np

try:
    import soundcard as sc
except Exception:  # pragma: no cover - shown to the user at runtime
    sc = None  # type: ignore

TARGET_SR = 16000
BLOCK = 1600  # 100 ms at 16 kHz


def _db_level(samples: np.ndarray) -> float:
    rms = float(np.sqrt(np.mean(np.square(samples, dtype=np.float32))))
    db = 20.0 * np.log10(rms + 1e-8)
    return float(min(1.0, max(0.0, (db + 58.0) / 50.0)))


def list_loopback_devices() -> list[dict]:
    if sc is None:
        return []
    try:
        default = sc.default_speaker().name
        speakers = sc.all_speakers()
    except Exception:
        return []
    out = []
    for sp in speakers:
        out.append({'name': sp.name, 'is_default': sp.name == default})
    return out


def list_microphones() -> list[dict]:
    if sc is None:
        return []
    try:
        default = sc.default_microphone().name
        mics = sc.all_microphones(include_loopback=False)
    except Exception:
        return []
    out = []
    for m in mics:
        if getattr(m, 'isloopback', False):
            continue
        out.append({'name': m.name, 'is_default': m.name == default})
    return out


def _resolve_device(kind: str, name: str):
    if sc is None:
        raise RuntimeError('Библиотека захвата звука недоступна')
    if kind == 'loopback':
        speakers = sc.all_speakers()
        if not speakers:
            raise RuntimeError('Не найдены устройства воспроизведения')
        if not name:
            sp = sc.default_speaker()
        else:
            sp = next((s for s in speakers if s.name == name), None)
            if sp is None:
                sp = sc.default_speaker()
        return sc.get_microphone(sp.name, include_loopback=True)
    mics = sc.all_microphones(include_loopback=False)
    if not mics:
        raise RuntimeError('Не найден микрофон')
    if not name:
        return sc.default_microphone()
    m = next((m for m in mics if m.name == name), None)
    if m is None:
        return sc.default_microphone()
    return m


class AudioCapture:
    """Threaded 16 kHz mono capture from a microphone or speaker loopback."""

    def __init__(self, kind: str, device_name: str, on_audio: Callable[[np.ndarray], None],
                 on_level: Callable[[float], None] | None = None,
                 on_error: Callable[[str], None] | None = None,
                 on_started: Callable[[], None] | None = None):
        self.kind = kind
        self.device_name = device_name or ''
        self.on_audio = on_audio
        self.on_level = on_level
        self.on_error = on_error
        self.on_started = on_started
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_level_time = 0.0

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name=f'zerkalo-audio-{self.kind}', daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        t = self._thread
        if t and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=0.45)

    def _run(self) -> None:
        try:
            dev = _resolve_device(self.kind, self.device_name)
            with dev.recorder(samplerate=TARGET_SR, channels=1, blocksize=BLOCK) as rec:
                if self.on_started:
                    self.on_started()
                while not self._stop.is_set():
                    data = rec.record(numframes=BLOCK)
                    arr = np.asarray(data, dtype=np.float32)
                    if arr.ndim == 2:
                        arr = arr[:, 0]
                    arr = np.ascontiguousarray(arr, dtype=np.float32)
                    if self.on_level:
                        now = time.time()
                        if now - self._last_level_time >= 0.06:
                            self._last_level_time = now
                            self.on_level(_db_level(arr))
                    self.on_audio(arr)
        except Exception as exc:
            if not self._stop.is_set() and self.on_error:
                msg = str(exc) or exc.__class__.__name__
                if self.kind == 'loopback':
                    msg = f'Не удалось слушать звук системы: {msg}'
                else:
                    msg = f'Не удалось открыть микрофон: {msg}'
                self.on_error(msg)
        finally:
            if self.on_level:
                self.on_level(0.0)