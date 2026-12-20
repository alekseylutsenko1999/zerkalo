# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

import os
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtWidgets import QApplication

from app.ocr import OCRBlock
from app.screen_engine import ScreenItem, ScreenResult
from app.ui.screen_page import ScreenPage


class _DummyEngine:
    def __init__(self):
        self.started = None
        self.stop_calls = 0

    def start(self, monitor, auto, interval, *, on_result, on_status, on_error):
        self.started = (monitor, auto, interval)

    def stop(self):
        self.stop_calls += 1


class _DummyOverlay:
    def __init__(self):
        self.visible = False
        self.results = []
        self.hide_calls = 0

    def set_result(self, result):
        self.results.append(result)
        self.visible = True

    def hide(self):
        self.visible = False
        self.hide_calls += 1


class ScreenPageUxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.monitor_patch = patch('app.ui.screen_page.list_monitors',
                                   return_value=[{'index': 0, 'left': 0, 'top': 0, 'width': 1920, 'height': 1080}])
        self.monitor_patch.start()
        self.set_patch = patch('app.ui.screen_page.set_value')
        self.set_patch.start()
        self.page = ScreenPage()
        self.page.engine = _DummyEngine()
        self.page.show()
        self.app.processEvents()

    def tearDown(self):
        self.page.shutdown()
        self.page.close()
        self.app.processEvents()
        self.set_patch.stop()
        self.monitor_patch.stop()

    def _spin(self, seconds=0.15):
        end = time.time() + seconds
        while time.time() < end:
            self.app.processEvents()
            time.sleep(0.01)

    def test_start_uses_auto_and_minimizes_the_window(self):
        self.assertFalse(hasattr(self.page, 'preview'))
        self.assertFalse(hasattr(self.page, 'result_stack'))
        self.page._on_start_clicked()
        self._spin()
        self.assertEqual(self.page.state, 'continuous')
        self.assertTrue(self.page.engine.started[1])
        self.assertTrue(self.page.isMinimized())
        self.assertEqual(self.page.btn_start.text(), 'Остановить перевод')
        self.page._on_start_clicked()
        self.assertEqual(self.page.state, 'idle')
        self.assertEqual(self.page.btn_start.text(), 'Начать перевод экрана')

    def test_result_shows_overlay_and_stale_result_is_ignored_when_idle(self):
        dummy = _DummyOverlay()
        self.page.overlay = dummy
        item = ScreenItem('Hello', 'Привет', 'en', OCRBlock('Hello', 0, 0, 10, 10, .9), True)
        res = ScreenResult(frame=None, boxes=[item.box], items=[item])
        self.page.state = 'continuous'
        self.page._on_result(res)
        self.assertEqual(len(dummy.results), 1)
        self.assertTrue(dummy.visible)
        self.page.state = 'idle'
        dummy.hide()
        self.page._on_result(res)
        self.assertEqual(len(dummy.results), 1)
        self.assertFalse(dummy.visible)

    def test_error_banner_recovers_and_problems_are_not_spammed(self):
        notices = []
        self.page.screenNotice.connect(notices.append)
        self.page.state = 'continuous'
        self.page._on_error('Не удалось прочитать экран: тест')
        self.assertFalse(self.page.banner.isHidden())
        self.assertEqual(len(notices), 1)
        self.page._on_error('Не удалось прочитать экран: тест')
        self.assertEqual(len(notices), 1, 'the same retry error must not re-notify every second')

        failed = ScreenItem('Hello', '', 'en', OCRBlock('Hello', 0, 0, 10, 10, .9), False,
                            'Сервис перевода недоступен.')
        self.page._on_result(ScreenResult(frame=None, boxes=[failed.box], items=[failed]))
        self.assertIn('Перевод экрана недоступен', self.page.banner.text.text())
        self.assertEqual(len(notices), 2)

        self.page.overlay = _DummyOverlay()
        good = ScreenItem('Hello', 'Привет', 'en', OCRBlock('Hello', 0, 0, 10, 10, .9), True)
        self.page._on_result(ScreenResult(frame=None, boxes=[good.box], items=[good]))
        self.assertTrue(self.page.banner.isHidden(), 'a successful result must clear the old error banner')
        self.assertEqual(len(self.page.overlay.results), 1)

        self.page._on_error('Снова ошибка')
        self.assertFalse(self.page.banner.isHidden())
        self.page._stop()
        self.assertTrue(self.page.banner.isHidden(), 'stop must leave a clean idle screen')

if __name__ == '__main__':
    unittest.main()