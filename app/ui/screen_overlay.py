# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

import ctypes
from ctypes import wintypes

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontMetricsF,
    QGuiApplication,
    QPainter,
    QPen,
)
from PySide6.QtWidgets import QWidget

from ..screen_capture import list_monitors
from ..screen_engine import ScreenResult
from . import theme


def _make_click_through(hwnd: int) -> None:
    """Ensure the layered overlay is transparent to mouse input (buttons below stay live)."""
    try:
        u = ctypes.windll.user32
        get = u.GetWindowLongPtrW; get.argtypes = [wintypes.HWND, ctypes.c_int]; get.restype = ctypes.c_ssize_t
        put = u.SetWindowLongPtrW; put.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]; put.restype = ctypes.c_ssize_t
        ex = int(get(hwnd, -20)) or 0
        ex |= 0x00000020 | 0x00080000 | 0x08000000   # TRANSPARENT | LAYERED | NOACTIVATE
        put(hwnd, -20, ex)
        u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
        u.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020)
    except Exception:
        pass


class _Drawable:
    __slots__ = ('text', 'font', 'plate', 'hit', 'source', 'fg', 'bg', 'border', 'pad_x')

    def __init__(self, text, font, plate, hit, source, fg, bg, border, pad_x):
        self.text = text; self.font = font
        self.plate = plate; self.hit = hit; self.source = source; self.fg = fg; self.bg = bg; self.border = border
        self.pad_x = pad_x


def hit_test(drawables, point: QPointF) -> int | None:
    """Pick the hovered drawable. Actual OCR text wins over expanded plates."""
    # An expanded plate from a neighbouring block must never steal the hover
    # from the word that is really under the pointer.
    for i in range(len(drawables) - 1, -1, -1):
        if drawables[i].source.contains(point):
            return i
    for i in range(len(drawables) - 1, -1, -1):
        if drawables[i].hit.contains(point):
            return i
    return None


class ScreenTextOverlay(QWidget):
    """Full-monitor, click-through translation layer that writes over source words."""

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint |
                         Qt.WindowType.Tool | Qt.WindowType.WindowTransparentForInput |
                         Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setWindowTitle('ZERKALO — перевод поверх экрана')
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._drawables: list[_Drawable] = []        # only the hovered block is painted
        self._all_drawables: list[_Drawable] = []    # prepared layout for every translated block
        self._hover_index: int | None = None
        self._frame_shape: tuple[int, int] = (1, 1)
        self._result: ScreenResult | None = None
        self._clickthrough_applied = False
        self._has_drawn_once = False
        self._hover_timer = QTimer(self)
        self._hover_timer.setInterval(45)
        self._hover_timer.timeout.connect(self._poll_cursor)
        self._hover_timer.start()
        self.hide()

    # ------------------------------------------------------------------- API
    def set_result(self, result: ScreenResult):
        screen = self._find_screen(result)
        self._result = result
        geo = screen.geometry() if screen is not None else self.geometry()
        if geo.isValid() and geo.width() > 0:
            if self.geometry() != geo:
                self.setGeometry(geo)
        h, w = result.frame.shape[:2]
        self._frame_shape = (w, h)
        self._rebuild(result)
        if not self.isVisible():
            self.show()
        self.raise_()
        theme.exclude_from_capture(self)
        if not self._clickthrough_applied:
            _make_click_through(int(self.winId()))
            self._clickthrough_applied = True
        self.update()

    def clear(self):
        self._drawables = []
        self._all_drawables = []
        self._hover_index = None
        self._result = None
        self.update()

    def _hit_index(self):
        if not self._all_drawables:
            return None
        local = QPointF(self.mapFromGlobal(QCursor.pos()))
        return hit_test(self._all_drawables, local)

    def _poll_cursor(self):
        if not self.isVisible() or not self._all_drawables:
            return
        idx = self._hit_index()
        if idx == self._hover_index:
            return
        self._hover_index = idx
        self._drawables = [] if idx is None else [self._all_drawables[idx]]
        self.update()

    def _find_screen(self, result: ScreenResult):
        try:
            mons = list_monitors()
        except Exception:
            mons = []
        idx = int(getattr(result, 'monitor', 0) or 0)
        if 0 <= idx < len(mons):
            m = mons[idx]
            for s in QGuiApplication.screens():
                d = s.devicePixelRatio()
                g = s.geometry()
                if (abs(g.x() * d - m['left']) < 3 and abs(g.y() * d - m['top']) < 3
                        and abs(g.width() * d - m['width']) < 4 and abs(g.height() * d - m['height']) < 4):
                    return s
        return QGuiApplication.primaryScreen()

    # --------------------------------------------------------------- layout
    def _rebuild(self, result: ScreenResult):
        self._all_drawables = []
        self._drawables = []
        self._hover_index = None
        fw, fh = self._frame_shape
        if fw <= 1 or self.width() <= 5 or self.height() <= 5:
            return
        sx, sy = self.width() / fw, self.height() / fh
        items = [it for it in result.items if it.ok and it.translated and it.box]
        boxes = [it.box for it in items]
        frame = result.frame
        for it in items:
            b = it.box
            bx, by, bw, bh = b.x * sx, b.y * sy, b.w * sx, b.h * sy
            if bw < 5 or bh < 5:
                continue
            pad_x = max(4.0, min(14.0, bh * 0.18))
            pad_y = max(2.0, min(8.0, bh * 0.09))
            left = max(0.0, bx - pad_x); top = max(0.0, by - pad_y)
            plate_w = min(float(self.width()) - left - 2.0, bw + 2 * pad_x + max(8.0, bw * 0.08))
            # Do not grow down across the next OCR line.
            bottom_limit = float(self.height()) - top - 2.0
            for ob in boxes:
                if ob is b:
                    continue
                ox, oy, ow, _oh = ob.x * sx, ob.y * sy, ob.w * sx, ob.h * sy
                if oy > by + bh * 0.5 and ox < bx + max(plate_w, bw) and ox + ow > bx + 2:
                    bottom_limit = min(bottom_limit, oy - top - 2.0)
            base_px = int(round(max(11.0, min(30.0, bh * 0.64))))
            plate_h_max = max(bh + 2 * pad_y, min(bottom_limit, bh * 2.55 + 6.0))
            inner_w = max(12.0, plate_w - 2 * pad_x)
            inner_h_max = max(8.0, plate_h_max - 2 * pad_y)
            chosen = None
            for px in range(base_px, 9, -1):
                f = QFont(theme.FONT); f.setPixelSize(px); f.setWeight(QFont.Weight.DemiBold)
                fm = QFontMetricsF(f)
                br = fm.boundingRect(QRectF(0, 0, inner_w, 10000),
                                     int(Qt.TextFlag.TextWordWrap), it.translated)
                if br.height() <= inner_h_max:
                    chosen = (f, br.height(), br.width(), px)
                    break
            if chosen is None:
                continue
            f, th, mw, px = chosen
            plate_h = max(bh + 2 * pad_y, th + 2 * pad_y + 1.0)
            # A single-line translation may not need the whole allowed width.
            fm = QFontMetricsF(f)
            nat_w = fm.horizontalAdvance(it.translated)
            if nat_w <= inner_w:
                plate_w = min(plate_w, max(bw + 2 * pad_x, nat_w + 2 * pad_x + 1.0))
            plate = QRectF(left, top, plate_w, plate_h)
            # Choose a plate tone which fits the page underneath.
            lum = 0.0
            try:
                x0, y0 = max(0, int(b.x)), max(0, int(b.y))
                x1, y1 = min(frame.shape[1], int(b.x + b.w)), min(frame.shape[0], int(b.y + b.h))
                if x1 > x0 and y1 > y0:
                    lum = float(frame[y0:y1, x0:x1].astype(np.float32).mean()) / 255.0
            except Exception:
                pass
            if lum >= 0.60:
                bg = QColor(250, 252, 255, 255); fg = QColor('#0B1725'); border = QColor(91, 150, 177, 165)
            else:
                bg = QColor(7, 14, 26, 255); fg = QColor('#F7FBFF'); border = QColor(96, 220, 255, 150)
            self._all_drawables.append(_Drawable(it.translated, f, plate, plate,
                                                      QRectF(bx, by, bw, bh), fg, bg, border, pad_x))
        self._has_drawn_once = bool(self._all_drawables)
        self._hover_index = self._hit_index()
        if self._hover_index is not None:
            self._drawables = [self._all_drawables[self._hover_index]]

    # --------------------------------------------------------------- painting
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        for d in self._drawables:
            radius = min(10.0, max(5.0, d.plate.height() * 0.22))
            p.setPen(QPen(d.border, 1.15))
            p.setBrush(d.bg)
            p.drawRoundedRect(d.plate, radius, radius)
            p.save()
            p.setPen(d.fg)
            p.setFont(d.font)
            text_rect = QRectF(d.plate.left() + d.pad_x, d.plate.top(),
                               max(8.0, d.plate.width() - 2 * d.pad_x), d.plate.height())
            flags = int(Qt.TextFlag.TextWordWrap) | int(Qt.AlignmentFlag.AlignLeft) | int(Qt.AlignmentFlag.AlignVCenter)
            p.drawText(text_rect, flags, d.text)
            p.restore()
        p.end()

    # --------------------------------------------------------------- helpers
    def showEvent(self, event):
        super().showEvent(event)
        theme.exclude_from_capture(self)
        if not self._clickthrough_applied:
            _make_click_through(int(self.winId()))
            self._clickthrough_applied = True

    def hideEvent(self, event):
        super().hideEvent(event)
        self.clear()