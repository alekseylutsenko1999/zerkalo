# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

from PySide6.QtCore import (
    QPoint,
    QPropertyAnimation,
    QRect,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QCursor,
    QFont,
    QFontMetrics,
    QGuiApplication,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizeGrip,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..languages import english_name, has_rtl, name_ru
from . import theme
from .widgets import FadeInLabel, IconButton


class IncomingSubtitleOverlay(QWidget):
    """Translucent, always-on-top Russian subtitles for the other participant."""

    hiddenByUser = Signal()

    def __init__(self, show_original: bool = True, scale: float = 1.0):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint |
                         Qt.WindowType.WindowStaysOnTopHint)
        self.setWindowTitle('ZERKALO — субтитры собеседника')
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self._scale = max(0.75, min(1.35, float(scale or 1.0)))
        self._show_original = bool(show_original)
        self._custom_pos = False
        self._drag_offset: QPoint | None = None
        self._drag_moved = False
        self._has_text = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.card = QFrame()
        self.card.setObjectName('subtitleCard')
        self.card.setStyleSheet(
            'QFrame#subtitleCard {'
            ' background-color: rgba(253, 250, 255, 247);'
            ' border: 1px solid rgba(113, 177, 185, 145);'
            ' border-radius: 24px; }'
        )
        outer.addWidget(self.card)
        body = QVBoxLayout(self.card)
        body.setContentsMargins(28, 16, 28, 22)
        body.setSpacing(4)

        head = QHBoxLayout(); head.setSpacing(9)
        self.dot = QLabel()
        self.dot.setFixedSize(8, 8)
        self.dot.setStyleSheet('background: #61AD92; border-radius: 4px;')
        self.role = QLabel('СОБЕСЕДНИК')
        self.role.setStyleSheet("font-family: 'JetBrains Mono'; font-size: 10px; font-weight: 600; letter-spacing: 1.5px; color: #2E8798;")
        self.lang_label = QLabel('ЛЮБОЙ ЯЗЫК  →  РУССКИЙ')
        self.lang_label.setStyleSheet("font-family: 'JetBrains Mono'; font-size: 10px; font-weight: 600; letter-spacing: 0.5px; color: #8C82A0;")
        self.brand = QLabel('ZERKALO')
        self.brand.setStyleSheet("font-family: 'Manrope'; font-size: 11px; font-weight: 800; letter-spacing: 2px; color: #4C4067;")
        head.addWidget(self.dot); head.addWidget(self.role); head.addSpacing(4); head.addWidget(self.lang_label)
        head.addStretch(1); head.addWidget(self.brand)
        body.addLayout(head)
        body.addSpacing(5)

        self.original = FadeInLabel('')
        self.original.setWordWrap(True)
        self.original.setStyleSheet("color: #81788F; font-size: 14px; font-weight: 500;")
        self.original.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)
        self.original.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        body.addWidget(self.original)

        self.translation = FadeInLabel('')
        self.translation.setWordWrap(True)
        self.translation.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.translation.setStyleSheet("color: #3B3352; font-size: 27px; font-weight: 700;")
        self.translation.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        body.addWidget(self.translation)
        self.translation.setMinimumHeight(1)
        self.original.setMinimumHeight(1)
        self.original.hide()

        self._placeholder('Слушаю собеседника…', hint=True)
        self._width = 1020
        self._opacity_anim = None

    # ------------------------------------------------------------------- API
    def set_show_original(self, value: bool) -> None:
        self._show_original = bool(value)
        if self._has_text and not self._show_original:
            self.original.hide()
            self._relayout()
        elif self._has_text and self.original.text():
            self.original.show()
            self._relayout()

    def set_language(self, source_code: str) -> None:
        if source_code:
            self.lang_label.setText(f'{name_ru(source_code).upper()}  →  РУССКИЙ')
        else:
            self.lang_label.setText('ЛЮБОЙ ЯЗЫК  →  РУССКИЙ')

    @staticmethod
    def _set_text_direction(label: QLabel, rtl: bool) -> None:
        label.setLayoutDirection(Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight)
        align = Qt.AlignmentFlag.AlignRight if rtl else Qt.AlignmentFlag.AlignLeft
        label.setAlignment(align | Qt.AlignmentFlag.AlignVCenter)

    def _placeholder(self, text: str, hint: bool = False) -> None:
        self._has_text = False
        self.original.hide()
        self.translation.setText(text)
        self._set_text_direction(self.original, False)
        self._set_text_direction(self.translation, False)
        color = '#8C83A0' if hint else '#6F6689'
        self.translation.setStyleSheet(f'color: {color}; font-size: 23px; font-weight: 500;')
        self.dot.setStyleSheet('background: #55A9B3; border-radius: 4px;')
        self._relayout()

    def set_listening(self) -> None:
        if not self._has_text:
            self._placeholder('Слушаю собеседника…', hint=True)

    def show_subtitle(self, translated: str, original: str, source_lang: str = '',
                      final: bool = True, error: str = '') -> None:
        self._has_text = True
        if source_lang:
            self.set_language(source_lang)
        show_orig = bool(self._show_original and original and original.strip() != (translated or original).strip())
        self.original.setVisible(show_orig)
        if show_orig:
            self.original.setText(original.strip())
            self.original.fade_in()
        if error and not translated:
            self.translation.setText(original or '…')
            self.translation.setStyleSheet("color: #966D39; font-size: 23px; font-weight: 600;")
            self.dot.setStyleSheet('background: #C1954E; border-radius: 4px;')
        else:
            self.translation.setText(translated or original or '…')
            self.translation.setStyleSheet("color: #3B3352; font-size: 27px; font-weight: 700;")
            self.dot.setStyleSheet('background: #61AD92; border-radius: 4px;')
            self.translation.fade_in()
        self._set_text_direction(self.original, has_rtl(self.original.text()))
        self._set_text_direction(self.translation, has_rtl(self.translation.text()))
        self._relayout()

    def set_scale(self, scale: float) -> None:
        self._scale = max(0.75, min(1.35, float(scale or 1.0)))
        if self._has_text:
            px = int(round(27 * self._scale))
            self.translation.setStyleSheet(f'color: #3B3352; font-size: {px}px; font-weight: 700;')
        self._relayout()

    # -------------------------------------------------------------- geometry
    def _screen_geo(self):
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        return screen.availableGeometry() if screen else QRect(0, 0, 1536, 864)

    def _relayout(self) -> None:
        geo = self._screen_geo()
        self._width = max(700, min(1260, int(geo.width() * 0.70 * self._scale)))
        side = 28
        inner_w = self._width - side * 2 - 4
        # Measure wrapped labels once so the translucent window always fits its content.
        for lab in (self.original, self.translation):
            if not lab.isVisible():
                continue
            fm = QFontMetrics(lab.font())
            text = lab.text()
            br = fm.boundingRect(QRect(0, 0, inner_w, 10000),
                                 int(Qt.TextFlag.TextWordWrap), text)
            lab.setMinimumHeight(br.height() + 4)
        self.card.setFixedWidth(self._width)
        self.layout().invalidate()
        self.adjustSize()
        self._place(geo)
        QTimer.singleShot(0, self._place_after_layout)

    def _place_after_layout(self) -> None:
        if self.isVisible():
            self._place()

    def _place(self, geo=None) -> None:
        if geo is None:
            geo = self._screen_geo()
        w, h = self.width(), self.height()
        if self._custom_pos:
            x = min(max(self.x(), geo.left()), geo.right() - w)
            y = min(max(self.y(), geo.top()), geo.bottom() - h)
        else:
            x = geo.x() + (geo.width() - w) // 2
            y = geo.bottom() - h - 46
        self.move(int(x), int(y))

    # ---------------------------------------------------------------- dragging
    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._drag_moved = False
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            new_pos = event.globalPosition().toPoint() - self._drag_offset
            self.move(new_pos)
            self._custom_pos = True
            self._drag_moved = True
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        if self._drag_moved:
            geo = self._screen_geo()
            self.move(min(max(self.x(), geo.left()), geo.right() - self.width()),
                      min(max(self.y(), geo.top()), geo.bottom() - self.height()))
        super().mouseReleaseEvent(event)

    def appear(self) -> None:
        self._custom_pos = False
        self._relayout()
        self.setWindowOpacity(0.0)
        self.show()
        theme.exclude_from_capture(self)
        self._fade = QPropertyAnimation(self, b'windowOpacity', self)
        self._fade.setDuration(220)
        self._fade.setStartValue(0.0); self._fade.setEndValue(1.0)
        self._fade.start()

    def disappear(self) -> None:
        self.hide()


class PresenterWindow(QWidget):
    """Clean caption window in the listener's language — designed to be screen-shared."""

    hideRequested = Signal()

    def __init__(self, target_lang: str = 'en'):
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint |
                         Qt.WindowType.WindowStaysOnTopHint)
        self.target_lang = target_lang
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._drag_offset: QPoint | None = None
        self._has_caption = False
        self._base_size = 44
        self._caption_color = '#3B3352'
        self._caption_weight = 700

        outer = QVBoxLayout(self); outer.setContentsMargins(0, 0, 0, 0)
        self.frame = QFrame(); self.frame.setObjectName('presenterFrame')
        self.frame.setStyleSheet(
            'QFrame#presenterFrame {'
            ' background-color: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #F4F1FC, stop:0.52 #FDFCFF, stop:1 #EAF7F4);'
            ' border: 1px solid #D5C8E8; border-radius: 26px; }'
        )
        outer.addWidget(self.frame)
        root = QVBoxLayout(self.frame); root.setContentsMargins(34, 20, 34, 16); root.setSpacing(4)

        # --- draggable top bar
        top = QHBoxLayout(); top.setSpacing(10)
        logo = QLabel(); logo.setPixmap(theme.logo_pixmap(28)); logo.setFixedSize(28, 28)
        brand = QLabel('ZERKALO')
        brand.setStyleSheet("font-family: 'Manrope'; font-size: 13px; font-weight: 800; letter-spacing: 2.4px; color: #4A3F65;")
        dot = QLabel('●'); dot.setStyleSheet('color: #61AD92; font-size: 12px;')
        self.live_label = QLabel('LIVE CAPTIONS')
        self.live_label.setStyleSheet("font-family: 'JetBrains Mono'; font-size: 10px; font-weight: 600; letter-spacing: 1.3px; color: #3F8C76;")
        top.addWidget(logo); top.addWidget(brand); top.addSpacing(6); top.addWidget(dot); top.addWidget(self.live_label); top.addStretch(1)
        self.hide_btn = IconButton('x', 'Hide caption window', '#8A80A0', 18, 'windowButton')
        self.hide_btn.clicked.connect(self._hide_by_user)
        top.addWidget(self.hide_btn)
        root.addLayout(top)

        root.addSpacing(2)
        self.lang_label = QLabel('RUSSIAN  →  ENGLISH')
        self.lang_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lang_label.setStyleSheet("font-family: 'JetBrains Mono'; font-size: 11px; font-weight: 600; letter-spacing: 1.5px; color: #2D8E9C;")
        root.addWidget(self.lang_label)
        root.addSpacing(3)

        self.caption = FadeInLabel('Listening for speech…')
        self.caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.caption.setWordWrap(True)
        self.caption.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.caption.setStyleSheet('color: #8D84A4; font-size: 29px; font-weight: 600;')
        self.caption.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        root.addWidget(self.caption, 1)

        bottom = QHBoxLayout()
        self.headline = QLabel("I speak Russian — captions show what I'm saying in your language.")
        self.headline.setStyleSheet('color: #9389A4; font-size: 11px; font-weight: 500;')
        bottom.addWidget(self.headline); bottom.addStretch(1)
        self.size_grip = QSizeGrip(self.frame)
        self.size_grip.setFixedSize(18, 18)
        self.size_grip.setStyleSheet('background: transparent;')
        bottom.addWidget(self.size_grip)
        root.addLayout(bottom)

        self.resize(1120, 350)
        self.setMinimumSize(720, 230)
        scr = QGuiApplication.primaryScreen()
        if scr is not None:
            geo = scr.availableGeometry()
            w = min(1120, max(720, geo.width() - 80))
            h = min(350, max(230, geo.height() - 120))
            self.resize(w, h)
            self.move(geo.x() + (geo.width() - w) // 2, geo.top() + 24)
        self._update_language_labels()

    # ------------------------------------------------------------------- API
    def _update_language_labels(self) -> None:
        nat = english_name(self.target_lang) or self.target_lang
        self.setWindowTitle(f'Zerkalo Live Captions — {nat}')
        self.lang_label.setText(f'RUSSIAN  →  {nat.upper()}')
        self.live_label.setText(f'LIVE {nat.upper()} CAPTIONS')
        self.headline.setText("I speak Russian — captions show what I'm saying in your language.")

    def set_target(self, code: str) -> None:
        self.target_lang = code or 'en'
        self._update_language_labels()
        self._fit_caption()

    def _direction_caption(self) -> None:
        rtl = has_rtl(self.caption.text())
        self.caption.setLayoutDirection(Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight)
        align = Qt.AlignmentFlag.AlignRight if rtl else Qt.AlignmentFlag.AlignCenter
        self.caption.setAlignment(align | Qt.AlignmentFlag.AlignVCenter)

    def set_waiting(self) -> None:
        self._has_caption = False
        self.caption.setText('Listening for speech…')
        self._direction_caption()
        self._base_size = 30; self._caption_color = '#8D84A4'; self._caption_weight = 600
        self._fit_caption()

    def show_caption(self, text: str, original: str = '', final: bool = True, error: str = '') -> None:
        self._has_caption = True
        if error and not text:
            self.caption.setText(original or '…')
            self._base_size = 30; self._caption_color = '#956C35'; self._caption_weight = 600
            self._fit_caption()
            return
        self.caption.setText(text or original or '…')
        self._direction_caption()
        self._base_size = 44; self._caption_color = '#3B3352'; self._caption_weight = 700
        self._fit_caption()
        self.caption.fade_in()

    def _fit_caption(self) -> None:
        w = max(400, self.width() - 100)
        h = max(90, self.height() - 165)
        text = self.caption.text() or ' '
        chosen = 22
        for size in range(self._base_size, 21, -2):
            font = QFont(theme.FONT)
            font.setPixelSize(size)
            font.setWeight(QFont.Weight.DemiBold)
            fm = QFontMetrics(font)
            br = fm.boundingRect(QRect(0, 0, w, 10000), int(Qt.TextFlag.TextWordWrap), text)
            if br.height() <= h:
                chosen = size
                break
        self.caption.setStyleSheet(f'color: {self._caption_color}; font-size: {chosen}px; font-weight: {self._caption_weight};')

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_caption()

    def show_at_start(self) -> None:
        self.set_waiting()
        self.show()
        self.raise_()

    def _hide_by_user(self) -> None:
        self.hide()
        self.hideRequested.emit()

    # ---------------------------------------------------------------- dragging
    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept(); return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept(); return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)