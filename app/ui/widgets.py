# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

import math

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QTimer,
)
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QGraphicsOpacityEffect,
    QLabel,
    QPushButton,
    QSizePolicy,
    QWidget,
)

from . import theme


def make_label(text: str = '', object_name: str = '', *, wrap: bool = False,
               selectable: bool = False, align=None) -> QLabel:
    lab = QLabel(text)
    if object_name:
        lab.setObjectName(object_name)
    lab.setWordWrap(wrap)
    if selectable:
        lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    if align is not None:
        lab.setAlignment(align)
    return lab


def icon_label(name: str, color: str, size: int = 22, bg: str = 'rgba(140, 120, 176, 20)',
               box: int = 44, radius: int = 14) -> QLabel:
    lab = QLabel()
    lab.setFixedSize(box, box)
    lab.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lab.setPixmap(theme.px_icon(name, color, size).pixmap(size, size))
    lab.setStyleSheet(f'background: {bg}; border-radius: {radius}px;')
    return lab


class ToggleSwitch(QAbstractButton):
    """A small animated switch; put a separate QLabel next to it."""

    def __init__(self, checked: bool = False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(40, 23)
        self._knob = 20.0 if checked else 3.0
        self._anim = QPropertyAnimation(self, b'knob', self)
        self._anim.setDuration(150)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._animate)

    def _get_knob(self) -> float:
        return self._knob

    def _set_knob(self, value: float) -> None:
        self._knob = float(value)
        self.update()

    knob = Property(float, _get_knob, _set_knob)

    def _animate(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._knob)
        self._anim.setEndValue(20.0 if checked else 3.0)
        self._anim.start()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if not self.isEnabled():
            p.setOpacity(0.45)
        rect = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        p.setPen(Qt.PenStyle.NoPen)
        if self.isChecked():
            p.setBrush(QColor('#7EC6C4'))
        else:
            p.setBrush(QColor('#DFD6EA'))
        p.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        if self.isChecked():
            p.setPen(QPen(QColor(78, 156, 162, 120), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor('#FFFFFF'))
        p.drawEllipse(QRectF(self._knob, 3.0, 17.0, 17.0))
        p.end()


class Spinner(QWidget):
    def __init__(self, size: int = 20, color: str = theme.CYAN, parent=None):
        super().__init__(parent)
        self._angle = 0
        self._color = QColor(color)
        self._timer = QTimer(self)
        self._timer.setInterval(28)
        self._timer.timeout.connect(self._tick)
        self.setFixedSize(size, size)

    def _tick(self) -> None:
        self._angle = (self._angle + 24) % 360
        self.update()

    def start(self) -> None:
        self._timer.start(); self.show()

    def stop(self) -> None:
        self._timer.stop(); self.hide()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(self._color, max(2.0, self.width() / 8))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        rect = QRectF(self.width()/6, self.height()/6, self.width()*2/3, self.height()*2/3)
        p.drawArc(rect, int(-self._angle * 16), 240 * 16)
        p.end()


class AudioBars(QWidget):
    """A tiny animated waveform driven by an input level (0..1)."""

    def __init__(self, bars: int = 18, parent=None):
        super().__init__(parent)
        self._bars = bars
        self._target = 0.0
        self._level = 0.0
        self._phase = 0.0
        self._color = QColor(theme.CYAN)
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self.setMinimumHeight(26)
        self.setMinimumWidth(bars * 5)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def setLevel(self, level: float) -> None:
        self._target = max(0.0, min(1.0, float(level)))

    def setColor(self, color: str) -> None:
        self._color = QColor(color)

    def _tick(self) -> None:
        self._level = self._level * 0.72 + self._target * 0.28
        self._phase += 0.22
        if self._level < 0.002:
            self._level = 0.0
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        n = self._bars
        gap = 3.0
        bw = max(2.5, (w - gap * (n - 1)) / n)
        for i in range(n):
            shape = 0.35 + 0.65 * abs(math.sin(self._phase + i * 0.72) * math.cos(i * 0.41 + self._phase * 0.5))
            height = 3.0 + (h - 3.0) * self._level * shape
            x = i * (bw + gap)
            y = (h - height) / 2
            col = QColor(self._color)
            col.setAlpha(int(120 + 135 * min(1.0, self._level + 0.1)))
            p.setPen(Qt.PenStyle.NoPen); p.setBrush(col)
            p.drawRoundedRect(QRectF(x, y, bw, height), bw / 2, bw / 2)
        p.end()


class NavButton(QPushButton):
    def __init__(self, text: str, icon_name: str, page_key: str, parent=None):
        super().__init__(text, parent)
        self.icon_name = icon_name
        self.page_key = page_key
        self.setObjectName('navButton')
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIconSize(QSize(20, 20))
        self.setFixedHeight(46)
        self.toggled.connect(self._refresh_icon)
        self._refresh_icon(False)

    def _refresh_icon(self, checked: bool) -> None:
        color = theme.TEXT if checked else theme.DIM
        self.setIcon(theme.px_icon(self.icon_name, color, 20))


class Pill(QLabel):
    def __init__(self, text: str, variant: str = '', parent=None):
        super().__init__(text, parent)
        self.setObjectName({'accent': 'pillAccent', 'mint': 'pillMint',
                            'violet': 'pillViolet', 'warn': 'pillWarn'}.get(variant, 'pill'))
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)


class IconButton(QPushButton):
    def __init__(self, icon_name: str, tooltip: str = '', color: str = theme.MUTED,
                 size: int = 20, object_name: str = 'iconButton', parent=None):
        super().__init__(parent)
        self._icon_name = icon_name
        self._color = color
        self._size = size
        self.setObjectName(object_name)
        self.setIcon(theme.px_icon(icon_name, color, size))
        self.setIconSize(QSize(size, size))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(size + 20, size + 20)
        if tooltip:
            self.setToolTip(tooltip)
        self.setAccessibleName(tooltip or icon_name)

    def set_color(self, color: str) -> None:
        self._color = color
        self.setIcon(theme.px_icon(self._icon_name, color, self._size))


class FadeInLabel(QLabel):
    """QLabel that fades its text in when updated (used by subtitles)."""

    def __init__(self, text: str = '', parent=None):
        super().__init__(text, parent)
        self._effect = QGraphicsOpacityEffect(self)
        self._effect.setOpacity(1.0)
        self.setGraphicsEffect(self._effect)
        self._anim = QPropertyAnimation(self._effect, b'opacity', self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def fade_in(self) -> None:
        self._anim.stop()
        self._anim.setStartValue(0.25)
        self._anim.setEndValue(1.0)
        self._anim.start()


def set_icon_color(button: QPushButton, name: str, color: str, size: int = 18) -> None:
    button.setIcon(theme.px_icon(name, color, size))
    button.setIconSize(QSize(size, size))


def hline() -> QFrame:
    f = QFrame()
    f.setObjectName('innerDivider')
    f.setFrameShape(QFrame.Shape.NoFrame)
    f.setFixedHeight(1)
    return f


def elide(text: str, limit: int = 60) -> str:
    text = ' '.join((text or '').split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + '…'