# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

import os
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtWidgets import QApplication

from app.settings import get as get_setting
from app.ui.call_page import CallPage


class _DummyCallEngine:
    def __init__(self):
        self.start_calls = []
        self.stop_calls = 0

    def start(self, **kwargs):
        self.start_calls.append(kwargs)

    def stop(self):
        self.stop_calls += 1


class CallPageLoadingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.devices = [
            patch('app.ui.call_page.list_loopback_devices',
                  return_value=[{'name': 'Test speakers', 'is_default': True}]),
            patch('app.ui.call_page.list_microphones',
                  return_value=[{'name': 'Test microphone', 'is_default': True}]),
            patch('app.ui.call_page.set_value'),
        ]
        for item in self.devices:
            item.start()
        self.page = CallPage()
        self.page.engine = _DummyCallEngine()
        self.page._engine_key = str(get_setting('speech_model', 'base') or 'base')
        for sw in (self.page.sw_in, self.page.sw_out):
            sw.blockSignals(True); sw.setChecked(True); sw.blockSignals(False)
        self.page._sync_direction_controls()
        self.page.show()
        self.app.processEvents()

    def tearDown(self):
        self.page.shutdown()
        self.page.close()
        self.app.processEvents()
        for item in reversed(self.devices):
            item.stop()

    def test_loading_can_be_cancelled_and_does_not_leave_busy_controls(self):
        self.page._on_start_clicked()
        self.assertEqual(self.page.state, 'loading')
        self.assertEqual(self.page.start_btn.text(), 'Отменить загрузку')
        self.assertTrue(self.page.start_btn.isEnabled())
        self.assertEqual(len(self.page.engine.start_calls), 1)

        self.page._on_start_clicked()  # second press cancels waiting for the model
        self.assertEqual(self.page.state, 'idle')
        self.assertEqual(self.page.engine.stop_calls, 1)
        self.assertEqual(self.page.start_btn.text(), 'Начать перевод созвона')
        self.assertTrue(self.page.start_btn.isEnabled())


if __name__ == '__main__':
    unittest.main()