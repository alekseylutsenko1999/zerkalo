# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

import ctypes
import os
import sys
import time
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtWidgets import QApplication

from app.hotkeys import MOD_ALT, MOD_CONTROL, MOD_SHIFT, GlobalHotkeys


@unittest.skipUnless(sys.platform == 'win32', 'Windows global hotkeys')
class GlobalHotkeyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_register_message_and_unregister(self):
        hits = []
        hk = GlobalHotkeys(self.app)
        # An obscure chord minimizes the chance of collision on a developer machine.
        ok = hk.register('qa-hotkey', MOD_CONTROL | MOD_ALT | MOD_SHIFT, 0x87, lambda: hits.append(1))
        if not ok:
            self.skipTest('hotkey chord already registered by another app')
        try:
            hotkey_id = next(iter(hk._callbacks))
            ctypes.windll.user32.PostThreadMessageW(
                ctypes.windll.kernel32.GetCurrentThreadId(), 0x0312, hotkey_id, 0)
            end = time.time() + 1.0
            while time.time() < end and not hits:
                self.app.processEvents()
                time.sleep(0.01)
            self.assertEqual(hits, [1])
        finally:
            hk.close()
        self.assertEqual(hk._callbacks, {})


if __name__ == '__main__':
    unittest.main()