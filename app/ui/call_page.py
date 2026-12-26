# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

import sys
import time

from PySide6.QtCore import QObject, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..audio import list_loopback_devices, list_microphones
from ..call_engine import CallEngine, CallSubtitle
from ..languages import LANGUAGES, has_rtl
from ..remote_whisper import RemoteWhisperEngine
from ..remote_whisper import enabled as remote_whisper_enabled
from ..settings import get as get_setting
from ..settings import set_value
from ..speech import WhisperEngine
from ..transcript import TranscriptEntry
from ..translator import translator
from . import theme
from .banner import Banner
from .journal_dialog import JournalDialog
from .overlays import IncomingSubtitleOverlay, PresenterWindow
from .widgets import (
    AudioBars,
    Pill,
    Spinner,
    ToggleSwitch,
    elide,
    icon_label,
    make_label,
)


class CallBridge(QObject):
    subtitle = Signal(object)
    error = Signal(str, str)
    state = Signal(str)


def _repolish(widget: QWidget) -> None:
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


class CallPage(QWidget):
    """The conference mode: live subtitles in both directions + presenter window."""

    callStateChanged = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state = 'idle'                   # idle | loading | active
        self.engine: CallEngine | None = None
        self._engine_key: str | None = None
        self.overlay: IncomingSubtitleOverlay | None = None
        self.presenter: PresenterWindow | None = None
        self._active_since = 0.0
        self._counts = {'incoming': 0, 'outgoing': 0}
        self._journal: list[TranscriptEntry] = []
        self._bridge = CallBridge()
        self._bridge.subtitle.connect(self._on_subtitle, Qt.ConnectionType.QueuedConnection)
        self._bridge.error.connect(self._on_error, Qt.ConnectionType.QueuedConnection)
        self._bridge.state.connect(self._on_state, Qt.ConnectionType.QueuedConnection)

        self._build_ui()
        self._load_defaults()

        self._ticker = QTimer(self)
        self._ticker.setInterval(120)
        self._ticker.timeout.connect(self._on_tick)
        self._ticker.start()
        self._device_refreshed_once = False

    # =============================================================== UI build
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(34, 26, 34, 24)
        root.setSpacing(16)

        # ---------------------------------------------------------- page header
        header = QHBoxLayout()
        hcol = QVBoxLayout(); hcol.setSpacing(5)
        hcol.addWidget(make_label('ЖИВОЙ ПЕРЕВОД РЕЧИ', 'eyebrow'))
        hcol.addWidget(make_label('Говорите свободно. Вас поймут.', 'h1'))
        sub = make_label('Двусторонние субтитры для любого созвона — без плагинов и сложной настройки.', 'subtitle', wrap=True)
        sub.setMaximumWidth(720)
        hcol.addWidget(sub)
        header.addLayout(hcol, 1)
        hcol2 = QVBoxLayout(); hcol2.setSpacing(6)
        hcol2.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        self.status_badge = QLabel('●  ГОТОВО К СОЗВОНУ')
        self.status_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_badge.setStyleSheet("font-family: 'JetBrains Mono'; font-size: 10px; font-weight: 600; letter-spacing: 1px; color: #746A8E; padding: 7px 11px; border: 1px solid #DACFEB; border-radius: 12px; background: rgba(246, 240, 253, 235);")
        hcol2.addWidget(self.status_badge, 0, Qt.AlignmentFlag.AlignRight)
        hint_text = 'Совет: наденьте наушники' + ('  ·  Ctrl+Alt+C — старт/стоп' if sys.platform == 'win32' else '')
        head_hint = make_label(hint_text, 'tiny')
        hcol2.addWidget(head_hint, 0, Qt.AlignmentFlag.AlignRight)
        header.addLayout(hcol2)
        root.addLayout(header)

        self.banner = Banner()
        root.addWidget(self.banner)

        # ---------------------------------------------------------- direction cards
        cards = QHBoxLayout(); cards.setSpacing(16)
        self.incoming_card = self._build_incoming_card()
        self.outgoing_card = self._build_outgoing_card()
        cards.addWidget(self.incoming_card, 1)
        cards.addWidget(self.outgoing_card, 1)
        root.addLayout(cards)

        # -------------------------------------------------------------- action row
        action = QHBoxLayout(); action.setSpacing(18)
        self.start_btn = QPushButton('Начать перевод созвона')
        self.start_btn.setObjectName('primary')
        self.start_btn.setIcon(theme.px_icon('play', '#2D3A50', 20))
        self.start_btn.setIconSize(QSize(20, 20))
        self.start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_btn.setMinimumWidth(348)
        self.start_btn.clicked.connect(self._on_start_clicked)
        action.addWidget(self.start_btn)
        self.journal_btn = QPushButton('Журнал')
        self.journal_btn.setObjectName('secondary')
        self.journal_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.journal_btn.setToolTip('Финальные субтитры: копирование и сохранение в TXT')
        self.journal_btn.setAccessibleName('Открыть журнал перевода')
        self.journal_btn.clicked.connect(self._open_journal)
        self.journal_btn.hide()
        action.addWidget(self.journal_btn)
        action.addStretch(1)

        self.sw_overlay = ToggleSwitch(True)
        self.sw_overlay.setAccessibleName('Субтитры поверх окон')
        self.sw_presenter = ToggleSwitch(True)
        self.sw_presenter.setAccessibleName('Окно для собеседника')
        opt1 = QHBoxLayout(); opt1.setSpacing(8)
        opt1.addWidget(self.sw_overlay)
        opt1.addWidget(make_label('Субтитры поверх окон', 'muted'))
        opt2 = QHBoxLayout(); opt2.setSpacing(8)
        opt2.addWidget(self.sw_presenter)
        opt2.addWidget(make_label('Окно собеседника', 'muted'))
        action.addLayout(opt1)
        action.addSpacing(12)
        action.addLayout(opt2)
        root.addLayout(action)
        self.sw_overlay.toggled.connect(self._on_window_option_toggled)
        self.sw_presenter.toggled.connect(self._on_window_option_toggled)

        # -------------------------------------------------------------- bottom stack
        self.bottom = QStackedWidget()
        self.bottom.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.bottom.addWidget(self._build_tips_page())
        self.bottom.addWidget(self._build_active_page())
        self.bottom.addWidget(self._build_loading_page())
        root.addWidget(self.bottom, 1)

    # --------------------------------------------------------- incoming card
    def _build_incoming_card(self) -> QFrame:
        card = QFrame(); card.setObjectName('incomingCard')
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        lay = QVBoxLayout(card); lay.setContentsMargins(24, 19, 24, 17); lay.setSpacing(8)
        top = QHBoxLayout(); top.setSpacing(12)
        top.addWidget(icon_label('headphones', theme.CYAN, 24, 'rgba(82, 162, 173, 24)', 44, 14))
        tcol = QVBoxLayout(); tcol.setSpacing(0)
        tcol.addWidget(make_label('СЛЫШИТЕ ВЫ', 'eyebrow'))
        tcol.addWidget(make_label('Они → вы', 'cardTitle'))
        top.addLayout(tcol)
        top.addStretch(1)
        self.sw_in = ToggleSwitch(True)
        self.sw_in.setToolTip('Переводить входящую речь в русские субтитры')
        top.addWidget(self.sw_in, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(top)
        desc = make_label('Превращаю речь собеседника в русские субтитры поверх окон — вы просто слушаете созвон.', 'cardDesc', wrap=True)
        lay.addWidget(desc)
        self.incoming_lang_row = QHBoxLayout(); self.incoming_lang_row.setSpacing(9)
        self.incoming_lang_row.addWidget(Pill('ЛЮБОЙ ЯЗЫК')); self.incoming_lang_row.addWidget(Pill('РУССКИЙ', 'accent'))
        self.incoming_lang_row.addStretch(1)
        lang_hint = make_label('язык определяется сам', 'tiny'); self.incoming_lang_row.addWidget(lang_hint)
        lay.addLayout(self.incoming_lang_row)
        lay.addSpacing(2)
        srcrow = QHBoxLayout(); srcrow.setSpacing(10)
        src_lbl = make_label('Звук системы', 'muted'); src_lbl.setFixedWidth(108); srcrow.addWidget(src_lbl)
        self.cmb_in = QComboBox(); self.cmb_in.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.cmb_in.setMinimumContentsLength(12)
        self.cmb_in.setToolTip('Звук, который вы слышите в созвоне (loopback-захват динамиков)')
        srcrow.addWidget(self.cmb_in, 1)
        lay.addLayout(srcrow)
        lay.addStretch(1)
        return card

    # --------------------------------------------------------- outgoing card
    def _build_outgoing_card(self) -> QFrame:
        card = QFrame(); card.setObjectName('outgoingCard')
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        lay = QVBoxLayout(card); lay.setContentsMargins(24, 19, 24, 17); lay.setSpacing(8)
        top = QHBoxLayout(); top.setSpacing(12)
        top.addWidget(icon_label('mic', '#8B7CBB', 24, 'rgba(139, 123, 200, 34)', 44, 14))
        tcol = QVBoxLayout(); tcol.setSpacing(0)
        tcol.addWidget(self._violet_eyebrow('ГОВОРИТЕ ВЫ'))
        tcol.addWidget(make_label('Вы → они', 'cardTitle'))
        top.addLayout(tcol); top.addStretch(1)
        self.sw_out = ToggleSwitch(True)
        self.sw_out.setToolTip('Переводить ваш голос в субтитры для собеседника')
        top.addWidget(self.sw_out, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(top)
        lay.addWidget(make_label('Говорите по-русски — собеседник читает перевод на своём языке в окне, которое вы показываете в созвоне.', 'cardDesc', wrap=True))
        langrow = QHBoxLayout(); langrow.setSpacing(9)
        langrow.addWidget(Pill('РУССКИЙ'))
        arrow = QLabel('→'); arrow.setStyleSheet('color: #8B7CB9; font-size: 16px; font-weight: 700;')
        langrow.addWidget(arrow)
        self.cmb_target = QComboBox()
        self.cmb_target.setMinimumWidth(170)
        self.cmb_target.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.cmb_target.setToolTip('Язык, на который переводится ваша речь')
        for lg in LANGUAGES:
            if lg.code.startswith('ru'):
                continue
            self.cmb_target.addItem(lg.label, lg.code)
        langrow.addWidget(self.cmb_target, 1)
        lay.addLayout(langrow)
        lay.addSpacing(2)
        srcrow = QHBoxLayout(); srcrow.setSpacing(10)
        mic_lbl = make_label('Микрофон', 'muted'); mic_lbl.setFixedWidth(108); srcrow.addWidget(mic_lbl)
        self.cmb_out = QComboBox(); self.cmb_out.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.cmb_out.setMinimumContentsLength(12)
        self.cmb_out.setToolTip('Ваш голос, который слышат участники созвона')
        srcrow.addWidget(self.cmb_out, 1)
        lay.addLayout(srcrow)
        lay.addStretch(1)
        return card

    @staticmethod
    def _violet_eyebrow(text: str) -> QLabel:
        lab = QLabel(text)
        lab.setStyleSheet("font-family: 'JetBrains Mono'; font-size: 10px; font-weight: 600; letter-spacing: 1.8px; color: #7B6BA9;")
        return lab

    # ------------------------------------------------------------- tips page
    def _build_tips_page(self) -> QWidget:
        page = QFrame(); page.setObjectName('softCard')
        lay = QVBoxLayout(page); lay.setContentsMargins(20, 15, 20, 16); lay.setSpacing(11)
        lay.addStretch(1)
        lay.addWidget(make_label('КАК ПРОВЕСТИ СОЗВОН', 'sectionLabel'))
        row = QHBoxLayout(); row.setSpacing(12)
        steps = [
            ('01', 'headphones', 'Наденьте наушники', 'Так голос собеседника не попадёт в микрофон дважды.'),
            ('02', 'captions', 'Покажите окно Live Captions', 'В Zoom, Meet или Teams выберите окно «Zerkalo Live Captions».'),
            ('03', 'languages', 'Говорите как обычно', 'Вам — русские субтитры, собеседнику — перевод на его языке.'),
        ]
        for num, _icon, title, desc in steps:
            step = QFrame(); step.setObjectName('stepCard'); step.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            sl = QHBoxLayout(step); sl.setContentsMargins(13, 11, 13, 11); sl.setSpacing(10)
            numlab = QLabel(num); numlab.setAlignment(Qt.AlignmentFlag.AlignCenter); numlab.setFixedSize(28, 28)
            numlab.setStyleSheet("font-family: 'JetBrains Mono'; font-size: 10px; font-weight: 600; color: #318C99; background: rgba(76, 157, 170, 24); border-radius: 9px;")
            sl.addWidget(numlab, 0, Qt.AlignmentFlag.AlignTop)
            col = QVBoxLayout(); col.setSpacing(2)
            col.addWidget(make_label(title, 'sectionTitle'))
            d = make_label(desc, 'tiny', wrap=True); d.setMinimumHeight(30)
            col.addWidget(d)
            sl.addLayout(col, 1)
            row.addWidget(step, 1)
        lay.addLayout(row)
        lay.addStretch(1)
        return page

    # ----------------------------------------------------------- active page
    def _build_active_page(self) -> QWidget:
        page = QFrame(); page.setObjectName('softCard')
        lay = QVBoxLayout(page); lay.setContentsMargins(20, 13, 20, 14); lay.setSpacing(8)
        lay.addStretch(1)
        top = QHBoxLayout(); top.setSpacing(8)
        self.live_dot = QLabel(); self.live_dot.setFixedSize(8, 8); self.live_dot.setStyleSheet('background: #61AD92; border-radius: 4px;')
        top.addWidget(self.live_dot)
        self.live_state_label = QLabel('В ЭФИРЕ')
        self.live_state_label.setStyleSheet("font-family: 'JetBrains Mono'; font-size: 10px; font-weight: 600; letter-spacing: 1.3px; color: #3F8C76;")
        top.addWidget(self.live_state_label)
        self.timer_label = QLabel('00:00'); self.timer_label.setStyleSheet("font-family: 'JetBrains Mono'; font-size: 11px; color: #857D9F;")
        top.addWidget(self.timer_label); top.addStretch(1)
        self.stats_label = QLabel('входящих: 0   ·   исходящих: 0')
        self.stats_label.setStyleSheet("font-family: 'JetBrains Mono'; font-size: 10px; color: #857D9F;")
        top.addWidget(self.stats_label)
        lay.addLayout(top)

        cols = QHBoxLayout(); cols.setSpacing(26)
        left = QVBoxLayout(); left.setSpacing(4)
        lh = QHBoxLayout(); lh.setSpacing(9)
        self.in_bars = AudioBars(18); self.in_bars.setFixedWidth(104); self.in_bars.setColor('#6CBCC4'); lh.addWidget(self.in_bars)
        lh.addWidget(make_label('СОБЕСЕДНИК → ВЫ', 'sectionLabel')); lh.addStretch(1); left.addLayout(lh)
        self.live_in = QLabel('Слушаю собеседника…'); self.live_in.setStyleSheet('color: #81778F; font-size: 14px; font-weight: 500;')
        self.live_in.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        left.addWidget(self.live_in)
        cols.addLayout(left, 1)

        right = QVBoxLayout(); right.setSpacing(4)
        rh = QHBoxLayout(); rh.setSpacing(9)
        self.out_bars = AudioBars(18); self.out_bars.setFixedWidth(104); self.out_bars.setColor('#9989C9'); rh.addWidget(self.out_bars)
        rh.addWidget(make_label('ВЫ → СОБЕСЕДНИК', 'sectionLabel')); rh.addStretch(1); right.addLayout(rh)
        self.live_out = QLabel('Жду вашу реплику…'); self.live_out.setStyleSheet('color: #81778F; font-size: 14px; font-weight: 500;')
        self.live_out.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        right.addWidget(self.live_out)
        cols.addLayout(right, 1)
        lay.addLayout(cols)
        lay.addStretch(1)
        return page

    # ---------------------------------------------------------- loading page
    def _build_loading_page(self) -> QWidget:
        page = QFrame(); page.setObjectName('softCard')
        page_lay = QVBoxLayout(page); page_lay.setContentsMargins(0, 0, 0, 0)
        page_lay.addStretch(1)
        lay = QHBoxLayout(); lay.setContentsMargins(24, 18, 24, 18); lay.setSpacing(14)
        page_lay.addLayout(lay)
        page_lay.addStretch(1)
        self.load_spinner = Spinner(24, theme.CYAN)
        lay.addWidget(self.load_spinner, 0, Qt.AlignmentFlag.AlignVCenter)
        col = QVBoxLayout(); col.setSpacing(4)
        col.addWidget(make_label('Готовлю распознавание речи…', 'sectionTitle'))
        col.addWidget(make_label('Модель Whisper уже на этом компьютере. Первый запуск занимает несколько секунд.', 'muted', wrap=True))
        lay.addLayout(col, 1)
        self.load_spinner.hide()
        return page

    # ============================================================== settings / devices
    def _load_defaults(self) -> None:
        saved = get_setting('target_lang', 'en')
        idx = self.cmb_target.findData(saved)
        self.cmb_target.setCurrentIndex(idx if idx >= 0 else 0)
        self.sw_in.setChecked(bool(get_setting('incoming_enabled', True)))
        self.sw_out.setChecked(bool(get_setting('outgoing_enabled', True)))
        self.sw_overlay.setChecked(bool(get_setting('show_overlay', True)))
        self.sw_presenter.setChecked(bool(get_setting('show_presenter', True)))
        self.sw_in.toggled.connect(self._on_direction_toggled)
        self.sw_out.toggled.connect(self._on_direction_toggled)
        self._sync_direction_controls()
        self.cmb_target.currentIndexChanged.connect(self._on_target_changed)
        self.refresh_devices()

    def refresh_devices(self) -> None:
        for combo, devices in ((self.cmb_in, list_loopback_devices()), (self.cmb_out, list_microphones())):
            prev = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            for d in devices:
                short = d['name'] if len(d['name']) <= 34 else d['name'].split(' (')[0].strip()
                combo.addItem(short, d['name'])
                combo.setItemData(combo.count() - 1, d['name'], Qt.ItemDataRole.ToolTipRole)
            if not devices:
                combo.addItem('Устройство не найдено', '')
            pick = prev or (get_setting('incoming_device') if combo is self.cmb_in else get_setting('outgoing_device'))
            idx = combo.findData(pick) if pick else -1
            if idx < 0:
                default_name = next((d['name'] for d in devices if d.get('is_default')), '')
                idx = combo.findData(default_name) if default_name else 0
            combo.setCurrentIndex(max(0, idx))
            combo.blockSignals(False)
        self._device_refreshed_once = True

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._device_refreshed_once and self.state == 'idle':
            self.refresh_devices()

    def _sync_direction_controls(self) -> None:
        active = self.state != 'idle'
        self.cmb_in.setEnabled(not active and self.sw_in.isChecked())
        self.cmb_out.setEnabled(not active and self.sw_out.isChecked())
        self.cmb_target.setEnabled(not active and self.sw_out.isChecked())
        self.sw_in.setEnabled(not active)
        self.sw_out.setEnabled(not active)

    def _on_direction_toggled(self, checked: bool) -> None:
        self._sync_direction_controls()

    def _on_target_changed(self, index: int) -> None:
        code = self.cmb_target.currentData()
        if code:
            set_value('target_lang', code)
            if self.presenter is not None and self.state == 'idle':
                self.presenter.set_target(code)

    def _on_window_option_toggled(self, checked: bool) -> None:
        set_value('show_overlay', bool(self.sw_overlay.isChecked()))
        set_value('show_presenter', bool(self.sw_presenter.isChecked()))
        if self.state == 'active':
            self._apply_window_visibility()

    # ================================================================== window mgmt
    def _ensure_windows(self) -> None:
        if self.overlay is None:
            self.overlay = IncomingSubtitleOverlay(bool(get_setting('show_original', True)),
                                                   float(get_setting('subtitle_scale', 1.0) or 1.0))
        if self.presenter is None:
            self.presenter = PresenterWindow(self.cmb_target.currentData() or 'en')
            self.presenter.hideRequested.connect(self._on_presenter_hidden)
        else:
            self.presenter.set_target(self.cmb_target.currentData() or 'en')

    def _on_presenter_hidden(self) -> None:
        self.sw_presenter.blockSignals(True)
        self.sw_presenter.setChecked(False)
        self.sw_presenter.blockSignals(False)
        set_value('show_presenter', False)

    def _apply_window_visibility(self) -> None:
        if self.overlay is not None:
            show_overlay = (self.state == 'active' and self.sw_overlay.isChecked()
                            and self.sw_in.isChecked())
            if show_overlay:
                if not self.overlay.isVisible():
                    self.overlay.appear()
            else:
                self.overlay.hide()
        if self.presenter is not None:
            show_pres = (self.state == 'active' and self.sw_presenter.isChecked()
                         and self.sw_out.isChecked())
            if show_pres:
                if not self.presenter.isVisible():
                    self.presenter.show()
                    self.presenter.raise_()
            else:
                self.presenter.hide()

    def _warn_hidden_windows(self) -> None:
        """Warn when an enabled direction has nowhere visible to show subtitles."""
        missing = []
        if self.sw_in.isChecked() and not self.sw_overlay.isChecked():
            missing.append('«Субтитры поверх окон» выключены — русские субтитры не показываются на экране.')
        if self.sw_out.isChecked() and not self.sw_presenter.isChecked():
            missing.append('«Окно собеседника» выключено — английские субтитры не появятся для собеседника.')
        if missing:
            self.banner.show_message(' '.join(missing), 'warn', 9000)

    def apply_appearance(self) -> None:
        show_orig = bool(get_setting('show_original', True))
        scale = float(get_setting('subtitle_scale', 1.0) or 1.0)
        if self.overlay is not None:
            self.overlay.set_show_original(show_orig)
            self.overlay.set_scale(scale)

    # ==================================================================== engine
    def _ensure_engine(self) -> CallEngine:
        key = str(get_setting('speech_model', 'base') or 'base')
        if self.engine is None or self._engine_key != key:
            if self.engine is not None:
                self.engine.stop()
                self._close_whisper(self.engine)
            engine_cls = RemoteWhisperEngine if remote_whisper_enabled() else WhisperEngine
            self.engine = CallEngine(
                translator, engine_cls(key),
                on_event=lambda s: self._bridge.subtitle.emit(s),
                on_error=lambda k, m: self._bridge.error.emit(k, m),
                on_state=lambda s: self._bridge.state.emit(s),
            )
            self._engine_key = key
        return self.engine

    @staticmethod
    def _close_whisper(engine) -> None:
        close = getattr(getattr(engine, 'whisper', None), 'close', None)
        if callable(close):
            try:
                close()
            except Exception:
                pass

    def _reset_session_texts(self) -> None:
        self._counts = {'incoming': 0, 'outgoing': 0}
        self.live_in.setText('Слушаю собеседника…')
        self.live_in.setStyleSheet('color: #81778F; font-size: 14px; font-weight: 500;')
        self.live_out.setText('Жду вашу реплику…')
        self.live_out.setStyleSheet('color: #81778F; font-size: 14px; font-weight: 500;')
        self.timer_label.setText('00:00')
        self.stats_label.setText('входящих: 0   ·   исходящих: 0')
        if self.overlay is not None:
            self.overlay.set_language('')
            self.overlay.set_listening()
        if self.presenter is not None:
            self.presenter.set_waiting()

    def toggle(self) -> None:
        """Start or stop call translation (used by hotkeys and tray)."""
        self._on_start_clicked()

    def _on_start_clicked(self) -> None:
        if self.state != 'idle':
            self._stop_call()
            return
        if not self.sw_in.isChecked() and not self.sw_out.isChecked():
            self.banner.show_message('Включите хотя бы одно направление перевода.', 'warn')
            return
        self.banner.clear()
        self._ensure_windows()
        self._reset_session_texts()
        self._save_choices()
        self.apply_appearance()
        target = self.cmb_target.currentData() or 'en'
        set_value('target_lang', target)
        self.presenter.set_target(target)
        self.overlay.set_show_original(bool(get_setting('show_original', True)))
        self.overlay.set_scale(float(get_setting('subtitle_scale', 1.0) or 1.0))
        self.state = 'loading'
        self._set_ui_loading()
        self.callStateChanged.emit(True)
        self._active_since = time.monotonic()
        self._apply_window_visibility()
        engine = self._ensure_engine()
        engine.start(
            incoming_device=(self.cmb_in.currentData() or '') if self.sw_in.isChecked() else '',
            outgoing_device=(self.cmb_out.currentData() or '') if self.sw_out.isChecked() else '',
            target_lang=target,
            incoming_enabled=bool(self.sw_in.isChecked()),
            outgoing_enabled=bool(self.sw_out.isChecked()),
            incoming_language='auto',
            speech_hint=str(get_setting('speech_hint', '') or ''),
        )

    def _save_choices(self) -> None:
        set_value('incoming_enabled', bool(self.sw_in.isChecked()))
        set_value('outgoing_enabled', bool(self.sw_out.isChecked()))
        set_value('show_overlay', bool(self.sw_overlay.isChecked()))
        set_value('show_presenter', bool(self.sw_presenter.isChecked()))
        set_value('target_lang', self.cmb_target.currentData() or 'en')
        if self.cmb_in.currentData():
            set_value('incoming_device', self.cmb_in.currentData())
        if self.cmb_out.currentData():
            set_value('outgoing_device', self.cmb_out.currentData())

    def _stop_call(self) -> None:
        if self.engine is not None:
            self.engine.stop()
        # _on_state('stopped') normally resets the page; guard for a lost state signal.
        if self.state in ('active', 'loading'):
            self._after_stop()

    def _on_state(self, state: str) -> None:
        if state == 'loading':
            if self.state == 'loading':
                self._set_ui_loading()
        elif state == 'active':
            if self.state == 'loading':
                self.state = 'active'
                self._active_since = time.monotonic()
                self._set_ui_active()
                self._apply_window_visibility()
                self._warn_hidden_windows()
        elif state in ('stopped', 'error'):
            if self.state in ('active', 'loading'):
                self._after_stop()

    def _after_stop(self) -> None:
        self.state = 'idle'
        self._set_ui_idle()
        if self.overlay is not None:
            self.overlay.hide()
        if self.presenter is not None:
            self.presenter.hide()
        self.callStateChanged.emit(False)

    def _on_error(self, kind: str, message: str) -> None:
        self.banner.show_message(message, 'error' if kind == 'session' else 'warn')
        if kind == 'session' and self.state == 'loading':
            self._after_stop()

    # ============================================================== UI state
    def _set_ui_loading(self) -> None:
        self.bottom.setCurrentIndex(2)
        self.load_spinner.start()
        self.start_btn.setEnabled(True)
        self.start_btn.setText('Отменить загрузку')
        self.start_btn.setIcon(theme.px_icon('square', '#B85C71', 18))
        self.start_btn.setProperty('mode', 'stop')
        _repolish(self.start_btn)
        self.status_badge.setText('◌  ЗАГРУЖАЮ МОДЕЛЬ')
        self.status_badge.setStyleSheet("font-family: 'JetBrains Mono'; font-size: 10px; font-weight: 600; letter-spacing: 1px; color: #986C31; padding: 7px 11px; border: 1px solid #E9D4AD; border-radius: 12px; background: rgba(255, 246, 228, 240);")
        self._sync_direction_controls()

    def _set_ui_active(self) -> None:
        self.bottom.setCurrentIndex(1)
        self.load_spinner.stop()
        self.start_btn.setEnabled(True)
        self.start_btn.setText('Завершить созвон')
        self.start_btn.setIcon(theme.px_icon('square', '#B85C71', 18))
        self.start_btn.setProperty('mode', 'stop')
        _repolish(self.start_btn)
        self.status_badge.setText('●  В ЭФИРЕ')
        self.status_badge.setStyleSheet("font-family: 'JetBrains Mono'; font-size: 10px; font-weight: 600; letter-spacing: 1px; color: #3D8C75; padding: 7px 11px; border: 1px solid #BFDED3; border-radius: 12px; background: rgba(234, 248, 242, 240);")
        self._sync_direction_controls()
        self.banner.clear()

    def _set_ui_idle(self) -> None:
        self.bottom.setCurrentIndex(0)
        self.load_spinner.stop()
        self.start_btn.setEnabled(True)
        self.start_btn.setText('Начать перевод созвона')
        self.start_btn.setIcon(theme.px_icon('play', '#2D3A50', 20))
        self.start_btn.setProperty('mode', 'normal')
        _repolish(self.start_btn)
        self.status_badge.setText('●  ГОТОВО К СОЗВОНУ')
        self.status_badge.setStyleSheet("font-family: 'JetBrains Mono'; font-size: 10px; font-weight: 600; letter-spacing: 1px; color: #746A8E; padding: 7px 11px; border: 1px solid #DACFEB; border-radius: 12px; background: rgba(246, 240, 253, 235);")
        self._sync_direction_controls()
        self._reset_session_texts()

    def _on_tick(self) -> None:
        if self.state == 'active':
            elapsed = int(max(0.0, time.monotonic() - self._active_since))
            self.timer_label.setText(f'{elapsed // 60:02d}:{elapsed % 60:02d}')
            levels = self.engine.levels if self.engine is not None else {'incoming': 0.0, 'outgoing': 0.0}
            self.in_bars.setLevel(levels.get('incoming', 0.0))
            self.out_bars.setLevel(levels.get('outgoing', 0.0))
            stats = self.engine.stats if self.engine is not None else self._counts
            self.stats_label.setText(f"входящих: {stats.get('incoming', 0)}   ·   исходящих: {stats.get('outgoing', 0)}")
        elif self.state == 'loading':
            self.in_bars.setLevel(0.0); self.out_bars.setLevel(0.0)

    # ============================================================== subtitles
    def _on_subtitle(self, sub: CallSubtitle) -> None:
        if self.state not in ('active', 'loading'):
            return
        if sub.stream == 'incoming':
            if not sub.final and not sub.ok:
                return
            if self.overlay is not None:
                self.overlay.show_subtitle(sub.translated if sub.ok else '', sub.text,
                                            sub.source_lang, sub.final, sub.error)
            txt = sub.translated if sub.ok else sub.text
            if txt:
                self.live_in.setText(elide(txt, 110) + ('' if sub.final else ' …'))
                self.live_in.setLayoutDirection(Qt.LayoutDirection.RightToLeft if has_rtl(txt)
                                                 else Qt.LayoutDirection.LeftToRight)
                self.live_in.setStyleSheet('color: #3E3555; font-size: 14px; font-weight: 600;' if sub.ok else 'color: #99713C; font-size: 14px; font-weight: 600;')
            if not sub.ok and sub.final:
                self.banner.show_message(f'Перевод недоступен: {sub.error} Показал оригинал.', 'warn', 6000)
        else:
            if not sub.final and not sub.ok:
                return
            if self.presenter is not None:
                self.presenter.show_caption(sub.translated if sub.ok else '', sub.text,
                                              sub.final, sub.error)
            txt = sub.translated if sub.ok else sub.text
            if txt:
                self.live_out.setText(elide(txt, 110) + ('' if sub.final else ' …'))
                self.live_out.setLayoutDirection(Qt.LayoutDirection.RightToLeft if has_rtl(txt)
                                                  else Qt.LayoutDirection.LeftToRight)
                self.live_out.setStyleSheet('color: #3E3555; font-size: 14px; font-weight: 600;' if sub.ok else 'color: #99713C; font-size: 14px; font-weight: 600;')
            if not sub.ok and sub.final:
                self.banner.show_message(f'Перевод недоступен: {sub.error} Показал оригинал.', 'warn', 6000)
        if sub.final:
            self._journal.append(TranscriptEntry(
                at=sub.timestamp or time.time(),
                stream=sub.stream,
                original=sub.text,
                translated=sub.translated if sub.ok else sub.text,
                ok=sub.ok,
            ))
            if len(self._journal) > 2000:
                del self._journal[:-2000]
            self._update_journal_button()

    def _update_journal_button(self) -> None:
        count = len(self._journal)
        self.journal_btn.setText(f'Журнал · {count}' if count else 'Журнал')
        self.journal_btn.setVisible(count > 0)

    def _clear_journal(self) -> None:
        self._journal.clear()
        self._update_journal_button()

    def _open_journal(self) -> None:
        if not self._journal:
            return
        dialog = JournalDialog(self._journal, self)
        dialog.cleared.connect(self._clear_journal)
        dialog.exec()

    # ================================================================ lifecycle
    def shutdown(self) -> None:
        self._ticker.stop()
        if self.engine is not None:
            try:
                self.engine.stop()
            except Exception:
                pass
            self._close_whisper(self.engine)
        for w in (self.overlay, self.presenter):
            if w is not None:
                try:
                    w.close()
                except Exception:
                    pass