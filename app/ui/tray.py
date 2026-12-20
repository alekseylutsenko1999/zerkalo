# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

import logging

from PySide6.QtCore import QObject
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from ..paths import ASSETS

log = logging.getLogger('zerkalo.tray')


class AppTray(QObject):
    """Quick controls that stay available after the main window is minimized."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.icon: QSystemTrayIcon | None = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            log.info('tray.unavailable')
            return
        self.icon = QSystemTrayIcon(QIcon(str(ASSETS / 'zerkalo.ico')), self)
        self.icon.setToolTip('ZERKALO — переводчик экрана и созвонов')
        menu = QMenu(window)
        self.menu = menu
        self.act_show = menu.addAction('Открыть ZERKALO')
        self.act_show.triggered.connect(self.show_window)
        menu.addSeparator()
        self.act_screen = menu.addAction('Перевести экран')
        self.act_screen.triggered.connect(window.screen_page.toggle)
        self.act_call = menu.addAction('Начать перевод созвона')
        self.act_call.triggered.connect(window.call_page.toggle)
        menu.addSeparator()
        self.act_quit = menu.addAction('Выход')
        self.act_quit.triggered.connect(window.close)
        self.icon.setContextMenu(menu)
        self.icon.activated.connect(self._on_activated)
        self.icon.show()
        self._screen_on = window.screen_page.state == 'continuous'
        self._call_on = window.call_page.state in ('active', 'loading')
        window.screen_page.screenStateChanged.connect(self._on_screen_state)
        window.screen_page.screenNotice.connect(self._notify)
        window.call_page.callStateChanged.connect(self._on_call_state)
        self._refresh()
        log.info('tray.ready')

    def close(self) -> None:
        if self.icon is not None:
            self.icon.hide()
            self.icon = None

    def show_window(self) -> None:
        self.window.showNormal()
        self.window.raise_()
        self.window.activateWindow()

    def _on_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show_window()

    def _notify(self, text: str) -> None:
        if self.icon is not None and QSystemTrayIcon.supportsMessages():
            self.icon.showMessage('ZERKALO', text, QSystemTrayIcon.MessageIcon.Information, 3500)

    def _on_screen_state(self, on: bool) -> None:
        if on and not self._screen_on:
            self._notify('Перевод экрана включён. Наведите мышь на надпись; окончить — в меню значка в трее.')
        self._screen_on = bool(on)
        self._refresh()

    def _on_call_state(self, on: bool) -> None:
        if on and not self._call_on:
            self._notify('Перевод созвона включён. Ваши слова — в окне Live Captions, слова собеседника — внизу экрана.')
        self._call_on = bool(on)
        self._refresh()

    def _refresh(self) -> None:
        if self.icon is None:
            return
        self.act_screen.setText('Остановить перевод экрана' if self._screen_on else 'Перевести экран')
        self.act_call.setText('Завершить созвон' if self._call_on else 'Начать перевод созвона')
        self.icon.setToolTip('ZERKALO · перевод экрана: '
                             + ('вкл' if self._screen_on else 'выкл')
                             + ' · созвон: ' + ('вкл' if self._call_on else 'выкл'))