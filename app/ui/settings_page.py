# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from .. import DEVELOPER_CREDIT, __version__
from ..knowledge import knowledge_base
from ..settings import get as get_setting
from ..settings import set_value
from . import theme
from .widgets import Pill, ToggleSwitch, icon_label, make_label


class SettingsPage(QWidget):
    appearanceChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._build_ui()
        self._load_defaults()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self); outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.viewport().setStyleSheet('background: transparent;')
        holder = QWidget(); holder.setStyleSheet('background: transparent;')
        root = QVBoxLayout(holder); root.setContentsMargins(34, 26, 34, 24); root.setSpacing(14)
        scroll.setWidget(holder); outer.addWidget(scroll)

        head = QHBoxLayout()
        hcol = QVBoxLayout(); hcol.setSpacing(5)
        hcol.addWidget(make_label('НАСТРОЙКИ', 'eyebrow'))
        hcol.addWidget(make_label('Подстройте ZERKALO под себя.', 'h1'))
        hcol.addWidget(make_label('Внешний вид субтитров, модель речи и всё, что важно знать о приватности.', 'subtitle', wrap=True))
        head.addLayout(hcol, 1)
        head.addWidget(Pill(f'ВЕРСИЯ {__version__}', 'accent'), 0, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)
        root.addLayout(head)

        cols = QHBoxLayout(); cols.setSpacing(14)
        left = QVBoxLayout(); left.setSpacing(14)
        right = QVBoxLayout(); right.setSpacing(14)

        # ------------------------------------------------ speech model card
        model_card = QFrame(); model_card.setObjectName('card')
        ml = QVBoxLayout(model_card); ml.setContentsMargins(20, 17, 20, 17); ml.setSpacing(8)
        title_row = QHBoxLayout()
        title_row.addWidget(icon_label('audio-lines', theme.CYAN, 22, 'rgba(76, 157, 170, 24)', 40, 12))
        title_row.addWidget(make_label('РЕЧЬ И ПЕРЕВОД', 'sectionLabel'))
        title_row.addStretch(1); ml.addLayout(title_row)
        ml.addWidget(make_label('Модель распознавания речи', 'sectionTitle'))
        ml.addWidget(make_label('Whisper работает на этом компьютере. Выбранная модель даёт финальный текст, а промежуточные субтитры всегда идут через быструю Tiny.', 'muted', wrap=True))
        self.cmb_model = QComboBox()
        self.cmb_model.addItem('Base · рекомендуется для живого созвона', 'base')
        self.cmb_model.addItem('Small · точнее, но заметно медленнее', 'small')
        self.cmb_model.addItem('Tiny · максимум скорости, ниже точность', 'tiny')
        self.cmb_model.currentIndexChanged.connect(self._on_model_changed)
        ml.addWidget(self.cmb_model)
        ml.addWidget(make_label('Свои термины и тема разговора', 'sectionTitle'))
        self.ed_hint = QLineEdit()
        self.ed_hint.setMaxLength(300)
        self.ed_hint.setAccessibleName('Свои термины для распознавания речи')
        self.ed_hint.setPlaceholderText('Например: Python, FastAPI, Kubernetes, вакансия backend-разработчика')
        self.ed_hint.textChanged.connect(self._on_hint_changed)
        ml.addWidget(self.ed_hint)
        ml.addWidget(make_label('Необязательно. Имена, технологии, название компании или вакансии попадут в prompt Whisper — это повышает точность терминов.', 'tiny', wrap=True))
        ml.addWidget(make_label('Изменение применится при следующем запуске созвона.', 'tiny'))
        kb = knowledge_base.counts
        ml.addWidget(make_label(f'Локальные базы: English {kb.get("en", 0)} · Deutsch {kb.get("de", 0)} · Иврит {kb.get("he", 0)} фраз · до сети', 'tiny'))
        left.addWidget(model_card)

        # ---------------------------------------------- appearance card
        appr_card = QFrame(); appr_card.setObjectName('card')
        al = QVBoxLayout(appr_card); al.setContentsMargins(20, 17, 20, 17); al.setSpacing(9)
        ar = QHBoxLayout(); ar.addWidget(icon_label('captions', '#8B7CBB', 22, 'rgba(139, 123, 200, 32)', 40, 12))
        ar.addWidget(make_label('СУБТИТРЫ', 'sectionLabel')); ar.addStretch(1); al.addLayout(ar)
        row1 = QHBoxLayout(); row1.addWidget(make_label('Показывать оригинал над переводом', 'sectionTitle'), 1)
        self.sw_original = ToggleSwitch(True); self.sw_original.setAccessibleName('Показывать оригинал над переводом')
        self.sw_original.toggled.connect(self._on_original_toggled); row1.addWidget(self.sw_original)
        al.addLayout(row1)
        al.addWidget(make_label('Помогает сверить смысл, если вы только начинаете учить язык.', 'tiny'))
        # divider
        div = QFrame(); div.setFixedHeight(1); div.setStyleSheet('background: #E8E0F3; border: none;'); al.addWidget(div)
        row2 = QHBoxLayout(); row2.addWidget(make_label('Размер субтитров', 'sectionTitle'), 1)
        self.size_label = make_label('100%', 'mono'); row2.addWidget(self.size_label); al.addLayout(row2)
        self.slider = QSlider(Qt.Orientation.Horizontal); self.slider.setRange(80, 130); self.slider.setSingleStep(5); self.slider.setPageStep(10)
        self.slider.setAccessibleName('Размер субтитров'); self.slider.valueChanged.connect(self._on_slider_changed); al.addWidget(self.slider)
        self.preview = QFrame(); self.preview.setObjectName('softCard')
        pv = QVBoxLayout(self.preview); pv.setContentsMargins(16, 11, 16, 12); pv.setSpacing(4)
        self.pv_head = QLabel('СОБЕСЕДНИК  ·  ENGLISH → РУССКИЙ')
        self.pv_head.setStyleSheet("font-family: 'JetBrains Mono'; font-size: 9px; font-weight: 600; letter-spacing: 1.2px; color: #318D9D;")
        pv.addWidget(self.pv_head)
        self.pv_original = make_label('What motivated you to apply for this role?', 'tiny')
        self.pv_original.setStyleSheet('color: #8A80A0; font-size: 12px; font-weight: 500;')
        pv.addWidget(self.pv_original)
        self.pv_translation = QLabel('Что побудило вас откликнуться на эту вакансию?')
        self.pv_translation.setWordWrap(True); self.pv_translation.setStyleSheet('color: #3B3352; font-size: 22px; font-weight: 700;')
        pv.addWidget(self.pv_translation)
        al.addWidget(self.preview)
        left.addWidget(appr_card)
        left.addStretch(1)

        # ------------------------------------------------ privacy card
        priv_card = QFrame(); priv_card.setObjectName('card')
        pl = QVBoxLayout(priv_card); pl.setContentsMargins(20, 17, 20, 17); pl.setSpacing(8)
        pr = QHBoxLayout(); pr.addWidget(icon_label('shield-check', theme.MINT, 22, 'rgba(78, 155, 131, 26)', 40, 12))
        pr.addWidget(make_label('ПРИВАТНОСТЬ', 'sectionLabel')); pr.addStretch(1); pl.addLayout(pr)
        pl.addWidget(make_label('Что остаётся на компьютере', 'sectionTitle'))
        for text in ('Звук созвона и микрофон распознаются локально моделью Whisper.',
                     'Текст с экрана читается локально через PP-OCR v6.',
                     'Аудио, видео и снимки экрана никуда не загружаются.'):
            pl.addWidget(make_label('•  ' + text, 'muted', wrap=True))
        pl.addWidget(make_label('Что уходит в сеть', 'sectionTitle'))
        pl.addWidget(make_label('Только текст распознанных фраз — в Google Translate, а при ограничении запросов — в Microsoft Translator. История фраз и созвонов не ведётся.', 'muted', wrap=True))
        right.addWidget(priv_card)

        # ------------------------------------------------ about card
        about_card = QFrame(); about_card.setObjectName('card')
        bl = QVBoxLayout(about_card); bl.setContentsMargins(20, 17, 20, 17); bl.setSpacing(8)
        br = QHBoxLayout(); br.addWidget(make_label('О ПРОГРАММЕ', 'sectionLabel')); br.addStretch(1); bl.addLayout(br)
        brand_row = QHBoxLayout(); brand_row.setSpacing(10)
        logo = QLabel(); logo.setPixmap(theme.logo_pixmap(38)); logo.setFixedSize(38, 38); brand_row.addWidget(logo)
        bcol = QVBoxLayout(); bcol.setSpacing(0)
        bcol.addWidget(make_label('ZERKALO', 'cardTitle')); bcol.addWidget(make_label('Говорите на своём. Понимайте всех.', 'tiny'))
        brand_row.addLayout(bcol, 1); bl.addLayout(brand_row)
        grid = QGridLayout(); grid.setHorizontalSpacing(12); grid.setVerticalSpacing(6)
        rows = [('Речь', 'Whisper · faster-whisper / CTranslate2'), ('Экран', 'RapidOCR · PP-OCR v6'),
                ('Перевод', 'Google Translate · 100+ языков'), ('Интерфейс', 'Python · PySide6 / Qt 6')]
        for i, (k, v) in enumerate(rows):
            kl = make_label(k.upper(), 'sectionLabel'); kl.setStyleSheet("font-family: 'JetBrains Mono'; font-size: 9px; color: #9A90AE; letter-spacing: 1px;")
            grid.addWidget(kl, i, 0, Qt.AlignmentFlag.AlignTop)
            vl = make_label(v, 'muted', selectable=True); grid.addWidget(vl, i, 1)
        bl.addLayout(grid)
        bl.addWidget(make_label('Локальное распознавание и открытые модели — без проприетарных плагинов и подписок.', 'tiny', wrap=True))
        credit = make_label(DEVELOPER_CREDIT, 'muted', wrap=True, selectable=True)
        credit.setStyleSheet('color: #524867; font-size: 12px; font-weight: 600;')
        bl.addWidget(credit)
        bl.addWidget(make_label('Copyright © 2026 · PolyForm Noncommercial 1.0.0', 'tiny', wrap=True))
        right.addWidget(about_card)
        right.addStretch(1)

        cols.addLayout(left, 1); cols.addLayout(right, 1)
        root.addLayout(cols)
        root.addStretch(1)

    def _load_defaults(self) -> None:
        key = str(get_setting('speech_model', 'base') or 'base')
        idx = self.cmb_model.findData(key)
        self.cmb_model.blockSignals(True); self.cmb_model.setCurrentIndex(idx if idx >= 0 else 0); self.cmb_model.blockSignals(False)
        self.ed_hint.blockSignals(True); self.ed_hint.setText(str(get_setting('speech_hint', '') or '')); self.ed_hint.blockSignals(False)
        self.sw_original.blockSignals(True); self.sw_original.setChecked(bool(get_setting('show_original', True))); self.sw_original.blockSignals(False)
        val = int(round(float(get_setting('subtitle_scale', 1.0) or 1.0) * 100)); val = max(80, min(130, val))
        self.slider.blockSignals(True); self.slider.setValue(val); self.slider.blockSignals(False)
        self.size_label.setText(f'{val}%')
        self.pv_original.setVisible(bool(self.sw_original.isChecked()))
        self._apply_preview_scale(val)

    def _apply_preview_scale(self, val: int) -> None:
        px = int(round(22 * val / 100.0))
        self.pv_translation.setStyleSheet(f'color: #3B3352; font-size: {px}px; font-weight: 700;')

    def _on_model_changed(self, index: int) -> None:
        code = self.cmb_model.currentData() or 'base'
        set_value('speech_model', code)

    def _on_hint_changed(self, text: str) -> None:
        set_value('speech_hint', text)

    def _on_original_toggled(self, checked: bool) -> None:
        set_value('show_original', bool(checked))
        self.pv_original.setVisible(bool(checked))
        self.appearanceChanged.emit()

    def _on_slider_changed(self, value: int) -> None:
        set_value('subtitle_scale', value / 100.0)
        self.size_label.setText(f'{value}%')
        self._apply_preview_scale(value)
        self.appearanceChanged.emit()