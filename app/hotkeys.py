# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

import ctypes
import logging
import sys
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication

log = logging.getLogger('zerkalo.hotkeys')

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000


class GlobalHotkeys(QAbstractNativeEventFilter):
    """Windows RegisterHotKey with Qt-native WM_HOTKEY dispatch.

    Hotkeys work while Zerkalo is minimized or another app has focus — the
    missing part of the desktop-translator UX. Registration failure (another
    app already owns the chord) is logged and never fatal.
    """

    def __init__(self, app=None):
        super().__init__()
        self._app = app or QCoreApplication.instance()
        self._callbacks: dict[int, object] = {}
        self._next_id = 0x5A00
        if self._app is not None:
            self._app.installNativeEventFilter(self)

    def register(self, name: str, modifiers: int, key_code: int, callback) -> bool:
        if sys.platform != 'win32':
            return False
        hotkey_id = self._next_id
        self._next_id += 1
        ok = bool(ctypes.windll.user32.RegisterHotKey(
            None, hotkey_id, int(modifiers) | MOD_NOREPEAT, int(key_code)))
        if not ok:
            log.warning('hotkey.registration_failed name=%s', name)
            return False
        self._callbacks[hotkey_id] = callback
        log.info('hotkey.registered name=%s', name)
        return True

    def nativeEventFilter(self, event_type, message):
        if event_type not in (b'windows_generic_MSG', 'windows_generic_MSG'):
            return False, 0
        msg = wintypes.MSG.from_address(int(message))
        if msg.message == WM_HOTKEY:
            callback = self._callbacks.get(int(msg.wParam))
            if callback is not None:
                try:
                    callback()
                except Exception:
                    log.exception('hotkey.callback_failed')
                return True, 0
        return False, 0

    def close(self) -> None:
        for hotkey_id in list(self._callbacks):
            try:
                ctypes.windll.user32.UnregisterHotKey(None, hotkey_id)
            except OSError:
                pass
        self._callbacks.clear()
        if self._app is not None:
            self._app.removeNativeEventFilter(self)