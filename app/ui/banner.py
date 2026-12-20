# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel

from . import theme
from .widgets import IconButton


class Banner(QFrame):
    """Inline status / warning strip."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('bannerInfo')
        self._timer = QTimer(self); self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        lay = QHBoxLayout(self); lay.setContentsMargins(14, 9, 8, 9); lay.setSpacing(10)
        self.icon = QLabel(); self.icon.setFixedSize(20, 20); lay.addWidget(self.icon)
        self.text = QLabel('')
        self.text.setWordWrap(True)
        self.text.setStyleSheet('color: #554D6B; font-size: 12px; font-weight: 500;')
        lay.addWidget(self.text, 1)
        self.close_btn = IconButton('x', 'Скрыть сообщение', '#9187A5', 15, 'iconButton')
        self.close_btn.clicked.connect(self.hide)
        lay.addWidget(self.close_btn)
        self.hide()

    def show_message(self, text: str, kind: str = 'info', auto_hide_ms: int = 0) -> None:
        self.setObjectName({'error': 'bannerError', 'warn': 'bannerWarn',
                            'ok': 'bannerOk'}.get(kind, 'bannerInfo'))
        self.style().unpolish(self); self.style().polish(self); self.update()
        colors = {'error': '#B65C70', 'warn': '#9A6F36', 'ok': '#3F8C76'}.get(kind, '#2E8798')
        icon = {'error': 'circle-alert', 'warn': 'circle-alert', 'ok': 'check'}.get(kind, 'info')
        self.icon.setPixmap(theme.px_icon(icon, colors, 18).pixmap(18, 18))
        self.text.setText(text)
        self.show()
        self._timer.stop()
        if auto_hide_ms:
            self._timer.start(auto_hide_ms)

    def clear(self) -> None:
        self._timer.stop(); self.hide()