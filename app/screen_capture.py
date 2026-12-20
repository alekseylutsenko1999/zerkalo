# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

import mss
import numpy as np


def list_monitors() -> list[dict]:
    """Physical displays in stable mss order (index 0 is the primary in practice)."""
    with mss.mss() as sct:
        out = []
        for i, mon in enumerate(sct.monitors[1:]):
            out.append({'index': i, 'left': mon['left'], 'top': mon['top'],
                        'width': mon['width'], 'height': mon['height']})
        return out


def capture_monitor(index: int = 0) -> np.ndarray:
    """Grab one physical display as an RGB uint8 array."""
    with mss.mss() as sct:
        mons = sct.monitors[1:]
        if not mons:
            raise RuntimeError('Не найден ни один экран')
        index = max(0, min(int(index), len(mons) - 1))
        shot = sct.grab(mons[index])
        arr = np.asarray(shot, dtype=np.uint8)
        return np.ascontiguousarray(arr[:, :, :3][:, :, ::-1])