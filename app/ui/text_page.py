# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..languages import LANGUAGES, RUSSIAN, has_rtl, name_ru, native_name, normalize_code
from ..settings import get as get_setting
from ..settings import set_value
from ..translator import TranslationItem, translator
from . import theme
from .widgets import Pill, make_label


class TextBridge(QObject):
    done = Signal(int, object)


class TextPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._request_id = 0
        self._busy = False
        self._last_item: TranslationItem | None = None
        self._bridge = TextBridge()
        self._bridge.done.connect(self._on_done, Qt.ConnectionType.QueuedConnection)
        self._build_ui()
        self._load_defaults()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self); root.setContentsMargins(34, 26, 34, 24); root.setSpacing(14)
        head = QHBoxLayout()
        hcol = QVBoxLayout(); hcol.setSpacing(5)
        hcol.addWidget(make_label('ТЕКСТ И ДОКУМЕНТЫ', 'eyebrow'))
        hcol.addWidget(make_label('Любой текст — по-русски за секунду.', 'h1'))
        hcol.addWidget(make_label('Письмо, сообщение в чате или абзац из документа. Вставьте текст — язык определю сам.', 'subtitle', wrap=True))
        head.addLayout(hcol, 1)
        head.addWidget(Pill('GOOGLE TRANSLATE  ·  100+ ЯЗЫКОВ', 'violet'), 0, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)
        root.addLayout(head)

        # language picker strip
        strip = QFrame(); strip.setObjectName('softCard')
        sl = QHBoxLayout(strip); sl.setContentsMargins(16, 10, 16, 10); sl.setSpacing(10)
        sl.addWidget(make_label('С языка', 'muted'))
        self.cmb_src = QComboBox(); self.cmb_src.setMinimumWidth(190); self.cmb_src.setToolTip('Язык исходного текста')
        self.cmb_src.addItem('Определить автоматически', 'auto')
        for lg in [RUSSIAN] + LANGUAGES:
            self.cmb_src.addItem(lg.label, lg.code)
        sl.addWidget(self.cmb_src)
        arr = QLabel('→'); arr.setStyleSheet('color: #887AB6; font-size: 18px; font-weight: 700;'); sl.addWidget(arr)
        sl.addWidget(make_label('На язык', 'muted'))
        self.cmb_tgt = QComboBox(); self.cmb_tgt.setMinimumWidth(190); self.cmb_tgt.setToolTip('Язык перевода')
        self.cmb_tgt.addItem(RUSSIAN.label, 'ru')
        for lg in LANGUAGES:
            if not lg.code.startswith('ru'):
                self.cmb_tgt.addItem(lg.label, lg.code)
        sl.addWidget(self.cmb_tgt)
        sl.addStretch(1)
        self.detected_label = make_label('', 'tiny'); sl.addWidget(self.detected_label)
        root.addWidget(strip)

        body = QHBoxLayout(); body.setSpacing(14)
        # ----------------------------------------------------------- input card
        in_card = QFrame(); in_card.setObjectName('card'); in_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        il = QVBoxLayout(in_card); il.setContentsMargins(20, 16, 20, 14); il.setSpacing(8)
        ih = QHBoxLayout(); ih.addWidget(make_label('ИСХОДНЫЙ ТЕКСТ', 'sectionLabel')); ih.addStretch(1)
        self.char_label = make_label('0 символов', 'tiny'); ih.addWidget(self.char_label); il.addLayout(ih)
        self.inp = QTextEdit()
        self.inp.setObjectName('textInput'); self.inp.setAcceptRichText(False)
        self.inp.setPlaceholderText('Вставьте сюда текст на любом языке…\n\nНапример: Hi! I’d love to learn more about the role.')
        self.inp.setMinimumHeight(240)
        il.addWidget(self.inp, 1)
        bottom = QHBoxLayout(); bottom.setSpacing(8)
        self.hint_label = make_label('Ctrl + Enter — перевести', 'tiny'); bottom.addWidget(self.hint_label); bottom.addStretch(1)
        self.btn_clear = QPushButton('Очистить'); self.btn_clear.setObjectName('ghost'); self.btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear.clicked.connect(self._clear); bottom.addWidget(self.btn_clear)
        self.btn_go = QPushButton('Перевести'); self.btn_go.setObjectName('primary'); self.btn_go.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_go.setIcon(theme.px_icon('arrow-right', '#2D3A50', 19)); self.btn_go.setIconSize(QSize(19, 19))
        self.btn_go.setMinimumWidth(185); self.btn_go.clicked.connect(self.translate)
        bottom.addWidget(self.btn_go)
        il.addLayout(bottom)
        body.addWidget(in_card, 1)

        # ---------------------------------------------------------- result card
        out_card = QFrame(); out_card.setObjectName('card'); out_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        ol = QVBoxLayout(out_card); ol.setContentsMargins(20, 16, 20, 14); ol.setSpacing(8)
        oh = QHBoxLayout(); oh.setSpacing(8)
        oh.addWidget(make_label('ПЕРЕВОД', 'sectionLabel'))
        self.result_lang = Pill('РУССКИЙ', 'accent'); oh.addWidget(self.result_lang)
        oh.addStretch(1)
        self.copy_hint = make_label('', 'tiny'); oh.addWidget(self.copy_hint)
        self.btn_copy = QPushButton('Копировать'); self.btn_copy.setObjectName('ghost'); self.btn_copy.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copy.setIcon(theme.px_icon('copy', '#8D83A5', 15)); self.btn_copy.setEnabled(False)
        self.btn_copy.clicked.connect(self._copy); oh.addWidget(self.btn_copy)
        ol.addLayout(oh)
        self.out = QTextEdit(); self.out.setObjectName('textResult'); self.out.setReadOnly(True)
        self.out.setPlaceholderText('Здесь появится перевод…')
        self.out.setStyleSheet('QTextEdit { background: transparent; border: none; color: #3C3553; font-size: 23px; font-weight: 600; padding: 4px 2px; }')
        ol.addWidget(self.out, 1)
        self.result_note = make_label('', 'tiny'); ol.addWidget(self.result_note)
        body.addWidget(out_card, 1)
        root.addLayout(body, 1)

        self._timer = QTimer(self); self._timer.setSingleShot(True); self._timer.setInterval(550)
        self._timer.timeout.connect(self._update_chars)
        self.inp.textChanged.connect(self._on_text_changed)
        self.copy_hint_timer = QTimer(self); self.copy_hint_timer.setSingleShot(True); self.copy_hint_timer.timeout.connect(lambda: self.copy_hint.setText(''))
        self._shortcut = QShortcut(QKeySequence('Ctrl+Return'), self)
        self._shortcut.activated.connect(self.translate)
        self._shortcut2 = QShortcut(QKeySequence('Ctrl+Enter'), self)
        self._shortcut2.activated.connect(self.translate)

    def _load_defaults(self) -> None:
        saved = get_setting('text_target', 'ru')
        idx = self.cmb_tgt.findData(saved)
        self.cmb_tgt.setCurrentIndex(idx if idx >= 0 else 0)
        self.cmb_tgt.currentIndexChanged.connect(self._on_target_changed)

    def _on_target_changed(self, index: int) -> None:
        set_value('text_target', self.cmb_tgt.currentData() or 'ru')

    @staticmethod
    def _apply_direction(widget, text: str) -> None:
        widget.setLayoutDirection(Qt.LayoutDirection.RightToLeft if has_rtl(text)
                                  else Qt.LayoutDirection.LeftToRight)

    def _on_text_changed(self) -> None:
        self._timer.start()
        self._apply_direction(self.inp, self.inp.toPlainText())
        self._update_chars()

    def _update_chars(self) -> None:
        n = len(self.inp.toPlainText().strip())
        self.char_label.setText(f'{n} символов')

    def _clear(self) -> None:
        self.inp.clear(); self.out.clear(); self._last_item = None
        self._apply_direction(self.inp, ''); self._apply_direction(self.out, '')
        self.btn_copy.setEnabled(False); self.detected_label.setText(''); self.result_note.setText('')
        self.result_lang.setText('РУССКИЙ')
        self.inp.setFocus()

    def translate(self) -> None:
        text = self.inp.toPlainText().strip()
        if not text:
            self.result_note.setText('Сначала вставьте текст для перевода.')
            self.inp.setFocus(); return
        if len(text) > 9000:
            self.result_note.setText('Слишком длинный текст (больше 9 000 символов). Разделите его на части.')
            return
        src = self.cmb_src.currentData() or 'auto'
        tgt = self.cmb_tgt.currentData() or 'ru'
        if src != 'auto' and normalize_code(src) == normalize_code(tgt):
            self.result_note.setText('Язык оригинала и перевода совпадают. Выберите другой язык перевода.')
            return
        self._request_id += 1
        rid = self._request_id
        self._busy = True
        self.btn_go.setEnabled(False); self.btn_go.setText('Перевожу…')
        self.btn_go.setIcon(theme.px_icon('loader-circle', '#A79FBB', 19))
        self.result_note.setText('Запрос к переводчику…')
        def work():
            item = translator.translate(text, tgt, src)
            self._bridge.done.emit(rid, item)
        threading.Thread(target=work, daemon=True, name='zerkalo-text-translate').start()

    def _on_done(self, rid: int, item: TranslationItem) -> None:
        if rid != self._request_id:
            return
        self._busy = False
        self.btn_go.setEnabled(True); self.btn_go.setText('Перевести')
        self.btn_go.setIcon(theme.px_icon('arrow-right', '#2D3A50', 19))
        if not item.ok:
            self.result_note.setText(item.error or 'Не удалось перевести. Попробуйте ещё раз.')
            return
        self._last_item = item
        self.out.setPlainText(item.translated)
        self._apply_direction(self.out, item.translated)
        self.btn_copy.setEnabled(True)
        detected = item.detected or ''
        if detected:
            self.result_lang.setText(f'{native_name(detected).upper()} → {native_name(self.cmb_tgt.currentData() or "ru").upper()}')
            if self.cmb_src.currentData() == 'auto':
                self.detected_label.setText(f'Определён язык: {name_ru(detected)}')
        self.result_note.setText(f'Готово · {len(self.out.toPlainText())} символов')

    def _copy(self) -> None:
        text = self.out.toPlainText()
        if not text:
            return
        QApplication.clipboard().setText(text)
        self.copy_hint.setText('Скопировано')
        self.copy_hint_timer.start(1700)