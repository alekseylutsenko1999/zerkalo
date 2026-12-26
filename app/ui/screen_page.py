# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

import sys
import threading
import time

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..screen_capture import list_monitors
from ..screen_engine import ScreenEngine, ScreenResult
from ..settings import get as get_setting
from ..settings import set_value
from ..translator import translator
from . import theme
from .banner import Banner
from .screen_overlay import ScreenTextOverlay
from .widgets import Pill, icon_label, make_label


class ScreenBridge(QObject):
    result = Signal(object)
    status = Signal(str)
    error = Signal(str)
    capture_begin = Signal()
    capture_end = Signal()


class ScreenPage(QWidget):
    """Screen mode: one Start button, then a hover-only translation layer."""

    screenStateChanged = Signal(bool)
    screenNotice = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state = 'idle'                 # idle | continuous
        self._last_result: ScreenResult | None = None
        self._last_problem = ''
        self._monitors_available = False
        self._bridge = ScreenBridge()
        self._bridge.result.connect(self._on_result, Qt.ConnectionType.QueuedConnection)
        self._bridge.status.connect(self._on_status, Qt.ConnectionType.QueuedConnection)
        self._bridge.error.connect(self._on_error, Qt.ConnectionType.QueuedConnection)
        self._capture_hidden = threading.Event()
        self._bridge.capture_begin.connect(self._hide_overlay_for_capture, Qt.ConnectionType.QueuedConnection)
        self._bridge.capture_end.connect(self._show_overlay_after_capture, Qt.ConnectionType.QueuedConnection)
        self.engine = ScreenEngine(translator)
        if sys.platform != 'win32' and hasattr(self.engine, 'set_capture_hooks'):
            self.engine.set_capture_hooks(self._before_capture, self._after_capture)
        self.overlay: ScreenTextOverlay | None = None
        self._build_ui()
        self._refresh_monitors()
        self._sync_buttons()

    # =============================================================== UI build
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(34, 26, 34, 24)
        root.setSpacing(14)

        header = QHBoxLayout(); header.setSpacing(12)
        hcol = QVBoxLayout(); hcol.setSpacing(5)
        hcol.addWidget(make_label('ПЕРЕВОД ЭКРАНА', 'eyebrow'))
        hcol.addWidget(make_label('Читайте любой экран по-русски.', 'h1'))
        sub = make_label('Наведите мышь на незнакомую надпись — русский перевод появится прямо поверх неё. Кнопки под ним остаются кликабельными.', 'subtitle', wrap=True)
        sub.setMaximumWidth(720); hcol.addWidget(sub)
        header.addLayout(hcol, 1)
        header.addWidget(Pill('PP-OCR v6  ·  ЛОКАЛЬНО', 'mint'), 0, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)
        root.addLayout(header)

        self.banner = Banner()
        root.addWidget(self.banner)

        # The whole page is one clear call-to-action: no screenshot, no result list.
        hero = QFrame(); hero.setObjectName('screenHero')
        hl = QVBoxLayout(hero); hl.setContentsMargins(34, 28, 34, 26); hl.setSpacing(12)
        hl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hl.addStretch(1)

        ic = icon_label('scan-text', theme.CYAN, 42, 'rgba(76, 157, 170, 24)', 88, 28)
        hl.addWidget(ic, 0, Qt.AlignmentFlag.AlignHCenter)

        self.hero_status = QLabel('●  ГОТОВО К ЗАПУСКУ')
        self.hero_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hl.addWidget(self.hero_status, 0, Qt.AlignmentFlag.AlignHCenter)

        title = make_label('Наведите мышь — перевод появится', 'h1')
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hl.addWidget(title)

        desc = make_label('Нажмите «Начать», и окно свернётся. Переходите в любой иноязычный сервис: '
                          'наводите курсор на надпись — и читайте русский перевод прямо поверх неё. '
                          'Кнопки и ссылки под плашкой остаются кликабельными.', 'subtitle', wrap=True)
        desc.setAlignment(Qt.AlignmentFlag.AlignCenter); desc.setFixedWidth(620)
        desc.setMinimumHeight(desc.heightForWidth(620) + 4)
        hl.addWidget(desc, 0, Qt.AlignmentFlag.AlignHCenter)

        self.btn_start = QPushButton('Начать перевод экрана')
        self.btn_start.setObjectName('primary'); self.btn_start.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_start.setIcon(theme.px_icon('scan-text', '#2D3A50', 20)); self.btn_start.setIconSize(QSize(20, 20))
        self.btn_start.setMinimumWidth(380); self.btn_start.clicked.connect(self._on_start_clicked)
        hl.addWidget(self.btn_start, 0, Qt.AlignmentFlag.AlignHCenter)

        self.hero_hint = make_label('', 'tiny')
        self.hero_hint.setAlignment(Qt.AlignmentFlag.AlignCenter); self.hero_hint.setFixedWidth(620); self.hero_hint.setWordWrap(True)
        self.hero_hint.setMinimumHeight(self.hero_hint.heightForWidth(620) + 2)
        hl.addWidget(self.hero_hint, 0, Qt.AlignmentFlag.AlignHCenter)

        self.monitor_row = QWidget()
        ml = QHBoxLayout(self.monitor_row); ml.setContentsMargins(0, 4, 0, 0); ml.setSpacing(8); ml.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ml.addWidget(make_label('Монитор', 'tiny'))
        self.cmb_monitor = QComboBox(); self.cmb_monitor.setMinimumWidth(210)
        self.cmb_monitor.setToolTip('Какой монитор переводить')
        ml.addWidget(self.cmb_monitor)
        hl.addWidget(self.monitor_row, 0, Qt.AlignmentFlag.AlignHCenter)
        hl.addStretch(1)
        root.addWidget(hero, 1)

    # ============================================================= monitors
    def _refresh_monitors(self) -> None:
        prev = self.cmb_monitor.currentData()
        try:
            mons = list_monitors()
        except Exception:
            mons = []
        self.cmb_monitor.blockSignals(True); self.cmb_monitor.clear()
        for m in mons:
            label = f"Экран {m['index'] + 1} · {m['width']}×{m['height']}"
            if m.get('left', 0) or m.get('top', 0):
                label += f"  ({m['left']},{m['top']})"
            self.cmb_monitor.addItem(label, m['index'])
        if not mons:
            self.cmb_monitor.addItem('Экран не найден', 0)
        idx = -1
        if prev is not None:
            idx = self.cmb_monitor.findData(prev)
        if idx < 0:
            saved = get_setting('monitor', 0)
            idx = self.cmb_monitor.findData(saved)
        self.cmb_monitor.setCurrentIndex(max(0, idx))
        self.cmb_monitor.blockSignals(False)
        self._monitors_available = bool(mons)
        # Do not clutter a single-monitor setup with an irrelevant selector.
        self.monitor_row.setVisible(len(mons) > 1)
        self._sync_buttons()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self.state == 'idle':
            self._refresh_monitors()

    # =============================================================== state
    def _sync_buttons(self) -> None:
        idle = self.state == 'idle'
        self.cmb_monitor.setEnabled(idle)
        self.btn_start.setEnabled(self._monitors_available if idle else True)
        if idle:
            self.btn_start.setText('Начать перевод экрана')
            self.btn_start.setIcon(theme.px_icon('scan-text', '#2D3A50', 20))
            self.btn_start.setProperty('mode', 'normal')
            self.hero_status.setText('●  ГОТОВО К ЗАПУСКУ')
            self.hero_status.setStyleSheet("font-family: 'JetBrains Mono'; font-size: 10px; font-weight: 600; letter-spacing: 1px; color: #746A8E; padding: 7px 11px; border: 1px solid #DACFEB; border-radius: 12px; background: rgba(246, 240, 253, 235);")
            self.hero_hint.setText('После запуска окно свернётся. Ctrl+Alt+Z — запустить или остановить из любого окна; управление также есть в трее.' if sys.platform == 'win32' else 'После запуска окно свернётся. Остановить перевод можно кнопкой в главном окне ZERKALO.')
        else:
            self.btn_start.setText('Остановить перевод')
            self.btn_start.setIcon(theme.px_icon('square', '#B85C71', 18))
            self.btn_start.setProperty('mode', 'stop')
            self.hero_status.setText('●  ПЕРЕВОД РАБОТАЕТ')
            self.hero_status.setStyleSheet("font-family: 'JetBrains Mono'; font-size: 10px; font-weight: 600; letter-spacing: 1px; color: #3D8C75; padding: 7px 11px; border: 1px solid #BFDED3; border-radius: 12px; background: rgba(234, 248, 242, 240);")
            self.hero_hint.setText('Наведите курсор на иностранную надпись. Ctrl+Alt+Z — остановить; вернуться в ZERKALO можно из трея или панели задач.' if sys.platform == 'win32' else 'Наведите курсор на иностранную надпись. Остановить перевод можно кнопкой в главном окне ZERKALO.')
        self.hero_hint.setMinimumHeight(self.hero_hint.heightForWidth(620) + 2)
        self.btn_start.style().unpolish(self.btn_start); self.btn_start.style().polish(self.btn_start)

    def toggle(self) -> None:
        """Start or stop screen hover translation (used by hotkeys and tray)."""
        self._on_start_clicked()

    def _on_start_clicked(self) -> None:
        if self.state == 'continuous':
            self._stop(); return
        self.banner.clear()
        self._refresh_monitors()
        if not self._monitors_available:
            self.banner.show_message('Не удалось найти экран для захвата. Проверьте настройки дисплея Windows.', 'error')
            return
        monitor = int(self.cmb_monitor.currentData() or 0)
        set_value('monitor', monitor)
        set_value('screen_auto', True)
        set_value('screen_overlay', True)
        self.state = 'continuous'
        self._last_problem = ''
        self._last_result = None
        self._sync_buttons()
        if self.overlay is not None:
            self.overlay.hide()
        self.engine.start(monitor, auto=True, interval=float(get_setting('screen_interval', 1.0) or 1.0),
                          on_result=lambda r: self._bridge.result.emit(r),
                          on_status=lambda s: self._bridge.status.emit(s),
                          on_error=lambda e: self._bridge.error.emit(e))
        self.screenStateChanged.emit(True)
        # The workflow is: start -> window is out of the way -> use other apps.
        QTimer.singleShot(0, self._minimize_after_start)

    def _minimize_after_start(self) -> None:
        if self.state == 'continuous':
            self.window().showMinimized()

    def _stop(self) -> None:
        self.engine.stop()
        self.state = 'idle'
        self._clear_problem()
        if self.overlay is not None:
            self.overlay.hide()
        self.screenStateChanged.emit(False)
        self._sync_buttons()

    def shutdown(self) -> None:
        try:
            self.engine.stop()
        except Exception:
            pass
        if self.overlay is not None:
            self.overlay.hide()

    def _ensure_overlay(self) -> ScreenTextOverlay:
        if self.overlay is None:
            self.overlay = ScreenTextOverlay()
        return self.overlay

    # ===================================================== capture hooks (Linux)
    def _before_capture(self) -> None:
        # X11 has no WDA_EXCLUDEFROMCAPTURE: our overlay would be OCRed again.
        # Hide it in the GUI thread, wait for the window to leave the screen,
        # then let ScreenEngine take a clean screenshot.
        if self.overlay is None or not self.overlay.isVisible():
            return
        self._capture_hidden.clear()
        self._bridge.capture_begin.emit()
        self._capture_hidden.wait(0.6)
        time.sleep(0.04)

    def _after_capture(self) -> None:
        self._bridge.capture_end.emit()

    def _hide_overlay_for_capture(self) -> None:
        try:
            if self.overlay is not None:
                self.overlay.hide()
                QApplication.processEvents()
        finally:
            self._capture_hidden.set()

    def _show_overlay_after_capture(self) -> None:
        if self.state == 'continuous' and self.overlay is not None and self._last_result is not None:
            self.overlay.show()
            self.overlay.raise_()

    # ============================================================= callbacks
    def _on_status(self, status: str) -> None:
        # Scanning itself is intentionally invisible: the page stays calm, and
        # the hover layer appears only after a result with translated blocks.
        return

    def _on_error(self, message: str) -> None:
        if self.state == 'continuous':
            self._note_problem(message)

    def _note_problem(self, message: str) -> None:
        # The engine retries once per interval; do not re-show the same warning each retry.
        if message == self._last_problem:
            return
        self._last_problem = message
        self.banner.show_message(message, 'error')
        self.screenNotice.emit(message)

    def _clear_problem(self) -> None:
        self._last_problem = ''
        self.banner.clear()

    def _on_result(self, result: ScreenResult) -> None:
        if self.state != 'continuous':
            return
        self._last_result = result
        failures = [item for item in result.items if not item.ok]
        shown = any(item.ok and item.translated for item in result.items)
        if shown:
            self._clear_problem()
            self._ensure_overlay().set_result(result)
            return
        if failures:
            detail = failures[0].error or 'сервис перевода недоступен.'
            self._note_problem(f'Перевод экрана недоступен: {detail}')
        else:
            self._clear_problem()
        if self.overlay is not None:
            self.overlay.hide()