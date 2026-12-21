# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

import json
import math
import threading
from copy import deepcopy
from typing import Any

from .paths import SETTINGS_FILE, ensure_data

DEFAULTS: dict[str, Any] = {
    'target_lang': 'en',
    'speech_model': 'base',
    'speech_hint': '',
    'incoming_device': '',      # '' = default speakers
    'outgoing_device': '',      # '' = default microphone
    'incoming_enabled': True,
    'outgoing_enabled': True,
    'show_overlay': True,
    'show_presenter': True,
    'show_original': True,
    'subtitle_scale': 1.0,
    'monitor': 0,
    'screen_auto': True,
    'screen_interval': 1.0,
    'screen_overlay': True,
    'window_geometry': '',
}

_MODELS = {'tiny', 'base', 'small'}
_lock = threading.RLock()
_data: dict[str, Any] | None = None


def _coerce(key: str, value: Any) -> Any:
    """Validate one persisted setting and return a safe typed value.

    The settings file is user-editable and survives upgrades. Invalid or
    unexpectedly typed values must never reach the UI or engine.
    """
    default = DEFAULTS[key]
    if isinstance(default, bool):
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value in (0, 1):
            return bool(value)
        return default
    if key == 'subtitle_scale':
        try:
            v = float(value)
        except (TypeError, ValueError):
            return default
        return max(0.8, min(1.3, v)) if math.isfinite(v) else default
    if key == 'screen_interval':
        try:
            v = float(value)
        except (TypeError, ValueError):
            return default
        return max(1.0, min(120.0, v)) if math.isfinite(v) else default
    if key == 'monitor':
        if isinstance(value, bool):
            return default
        try:
            v = int(value)
        except (TypeError, ValueError):
            return default
        return max(0, v)
    if key == 'speech_model':
        model = str(value).lower() if isinstance(value, str) else ''
        return model if model in _MODELS else default
    if key == 'speech_hint':
        if not isinstance(value, str):
            return default
        return ' '.join(value.split())[:300]
    if key == 'target_lang':
        code = value.strip().lower() if isinstance(value, str) else ''
        return code if 2 <= len(code) <= 12 and code.replace('-', '').isalpha() else default
    if key in ('incoming_device', 'outgoing_device', 'window_geometry'):
        return value[:500] if isinstance(value, str) else default
    return value if isinstance(value, type(default)) else default


def sanitize_settings(raw: object) -> dict[str, Any]:
    """Merge persisted data over defaults and coerce every known key."""
    data = deepcopy(DEFAULTS)
    if not isinstance(raw, dict):
        return data
    for key in DEFAULTS:
        if key in raw:
            data[key] = _coerce(key, raw[key])
    return data


def load() -> dict[str, Any]:
    global _data
    with _lock:
        if _data is None:
            try:
                raw = json.loads(SETTINGS_FILE.read_text(encoding='utf-8'))
            except (FileNotFoundError, OSError, ValueError, TypeError):
                raw = {}
            _data = sanitize_settings(raw)
        return _data


def get(key: str, default: Any = None) -> Any:
    return load().get(key, DEFAULTS.get(key, default))


def set_value(key: str, value: Any) -> None:
    with _lock:
        value = _coerce(key, value) if key in DEFAULTS else value
        load()[key] = value
        save()


def save() -> None:
    with _lock:
        data = load()
    try:
        ensure_data()
        tmp = SETTINGS_FILE.with_suffix('.tmp')
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
        tmp.replace(SETTINGS_FILE)
    except OSError:
        pass  # settings are a convenience; the app must still run


def reset() -> None:
    global _data
    with _lock:
        _data = deepcopy(DEFAULTS)
        save()