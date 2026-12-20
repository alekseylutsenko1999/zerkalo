# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

from PySide6.QtCore import QByteArray, QSize, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..hotkeys import MOD_ALT, MOD_CONTROL, GlobalHotkeys
from ..paths import ASSETS
from ..settings import get as get_setting
from ..settings import set_value
from . import theme
from .call_page import CallPage
from .screen_page import ScreenPage
from .settings_page import SettingsPage
from .text_page import TextPage
from .tray import AppTray
from .widgets import NavButton, make_label


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('ZERKALO — AI-переводчик экрана и созвонов')
        self.setWindowIcon(QIcon(str(ASSETS / 'zerkalo.ico')))
        self.setMinimumSize(1100, 690)
        self._titlebar_done = False
        self._build_ui()
        self._restore_geometry()
        self._bind_pages()
        self._hotkeys: GlobalHotkeys | None = None
        self.tray: AppTray | None = None
        self._setup_hotkeys()
        self.tray = AppTray(self)

    def _setup_hotkeys(self) -> None:
        self._hotkeys = GlobalHotkeys()
        self._hotkeys.register('screen-toggle', MOD_CONTROL | MOD_ALT, ord('Z'), self.screen_page.toggle)
        self._hotkeys.register('call-toggle', MOD_CONTROL | MOD_ALT, ord('C'), self.call_page.toggle)

    # ------------------------------------------------------------------ layout
    def _build_ui(self) -> None:
        root = QWidget(); root.setObjectName('root')
        self.setCentralWidget(root)
        h = QHBoxLayout(root); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(0)

        # ------------------------------------------------------------- sidebar
        side = QFrame(); side.setObjectName('sidebar'); side.setFixedWidth(236)
        sl = QVBoxLayout(side); sl.setContentsMargins(16, 22, 16, 16); sl.setSpacing(0)
        brand = QHBoxLayout(); brand.setSpacing(11)
        logo = QLabel(); logo.setFixedSize(42, 42); logo.setPixmap(theme.logo_pixmap(42)); brand.addWidget(logo)
        bcol = QVBoxLayout(); bcol.setSpacing(0); bcol.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        t = QLabel('ZERKALO'); t.setObjectName('brandTitle'); bcol.addWidget(t)
        s = QLabel('AI-ПЕРЕВОДЧИК'); s.setObjectName('brandSub'); bcol.addWidget(s)
        brand.addLayout(bcol, 1); brand.addStretch(0)
        sl.addLayout(brand)
        sl.addSpacing(32)

        sl.addWidget(make_label('РЕЖИМЫ', 'sectionLabel'))
        sl.addSpacing(9)
        self.nav_group = QButtonGroup(self); self.nav_group.setExclusive(True)
        self.navs = []
        navdefs = [('Созвон', 'phone', 0), ('Экран', 'monitor', 1), ('Текст', 'message-square-text', 2)]
        for text, icon, idx in navdefs:
            b = NavButton(text, icon, f'nav{idx}'); b.setIconSize(QSize(20, 20))
            b.clicked.connect(lambda checked=False, i=idx: self._go(i))
            self.nav_group.addButton(b); sl.addWidget(b); self.navs.append(b); sl.addSpacing(4)
        sl.addStretch(1)
        self.settings_nav = NavButton('Настройки', 'settings', 'settings')
        self.settings_nav.clicked.connect(lambda: self._go(3))
        self.nav_group.addButton(self.settings_nav)
        sl.addWidget(self.settings_nav); sl.addSpacing(12)

        foot = QFrame(); foot.setObjectName('sidebarFooter')
        fl = QVBoxLayout(foot); fl.setContentsMargins(12, 11, 12, 11); fl.setSpacing(5)
        fr = QHBoxLayout(); fr.setSpacing(7)
        ic = QLabel(); ic.setFixedSize(18, 18); ic.setPixmap(theme.px_icon('shield-check', theme.MINT, 16).pixmap(16, 16)); fr.addWidget(ic)
        ft = QLabel('ЛОКАЛЬНАЯ РЕЧЬ'); ft.setStyleSheet("font-family: 'JetBrains Mono'; font-size: 9px; font-weight: 600; letter-spacing: 0.7px; color: #5D957F;")
        fr.addWidget(ft); fr.addStretch(1); fl.addLayout(fr)
        fx = QLabel('Аудио и скриншоты не покидают компьютер. В сеть уходит только текст.'); fx.setObjectName('privacyText'); fx.setWordWrap(True); fl.addWidget(fx)
        sl.addWidget(foot)
        sl.addSpacing(4)
        h.addWidget(side)

        # ------------------------------------------------------------- pages
        self.stack = QStackedWidget(); self.stack.setObjectName('content')
        self.stack.setStyleSheet('QStackedWidget#content { background: transparent; }')
        self.call_page = CallPage(); self.screen_page = ScreenPage(); self.text_page = TextPage(); self.settings_page = SettingsPage()
        self.stack.addWidget(self.call_page); self.stack.addWidget(self.screen_page); self.stack.addWidget(self.text_page); self.stack.addWidget(self.settings_page)
        h.addWidget(self.stack, 1)

        self.navs[0].setChecked(True)
        self.stack.setCurrentIndex(0)

    def _bind_pages(self) -> None:
        self.settings_page.appearanceChanged.connect(self.call_page.apply_appearance)

    # ---------------------------------------------------------------- navigation
    def _go(self, index: int) -> None:
        if index < 0 or index >= self.stack.count():
            return
        self.stack.setCurrentIndex(index)
        if index < 3:
            for i, b in enumerate(self.navs):
                b.setChecked(i == index)
        else:
            for b in self.navs:
                b.setChecked(False)
            self.settings_nav.setChecked(True)

    # ---------------------------------------------------------------- geometry
    def _restore_geometry(self) -> None:
        raw = get_setting('window_geometry', '')
        restored = False
        if raw:
            try:
                restored = self.restoreGeometry(QByteArray.fromBase64(raw.encode('ascii')))
            except Exception:
                restored = False
        if not restored:
            screen = QGuiApplication.primaryScreen()
            geo = screen.availableGeometry() if screen else None
            w, hgt = 1240, 792
            if geo is not None:
                w = min(w, max(1100, geo.width() - 48))
                hgt = min(hgt, max(690, geo.height() - 46))
            self.resize(w, hgt)
            if geo is not None:
                self.move(geo.x() + (geo.width() - w) // 2, geo.y() + max(0, (geo.height() - hgt) // 2))

    def _save_geometry(self) -> None:
        try:
            set_value('window_geometry', self.saveGeometry().toBase64().data().decode('ascii'))
        except Exception:
            pass

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._titlebar_done:
            self._titlebar_done = True
            QTimer.singleShot(0, lambda: (theme.set_light_titlebar(self), theme.exclude_from_capture(self)))

    def closeEvent(self, event) -> None:
        try:
            if self._hotkeys is not None:
                self._hotkeys.close()
            if self.tray is not None:
                self.tray.close()
            self.call_page.shutdown()
            self.screen_page.shutdown()
            self._save_geometry()
        finally:
            super().closeEvent(event)