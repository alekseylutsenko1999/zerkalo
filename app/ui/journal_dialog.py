# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from ..transcript import format_transcript
from . import theme
from .widgets import make_label


class JournalDialog(QDialog):
    """In-memory transcript viewer with copy and plain-text export."""

    cleared = Signal()

    def __init__(self, entries, parent=None):
        super().__init__(parent)
        self._entries = list(entries)
        self._plain = format_transcript(self._entries)
        self.setWindowTitle('Журнал перевода — ZERKALO')
        self.setModal(True)
        self.resize(860, 620)

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 20)
        root.setSpacing(10)
        root.addWidget(make_label('ЖУРНАЛ ПЕРЕВОДА', 'eyebrow'))
        root.addWidget(make_label('Что было сказано', 'h1'))
        note = make_label(
            'Только финальные реплики. Журнал хранится в памяти — сохраните его в файл, '
            'если хотите вернуться к записи позже.', 'subtitle', wrap=True)
        root.addWidget(note)

        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setPlainText(self._plain)
        self.view.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.view.setStyleSheet(
            'QPlainTextEdit { background-color: #FFFFFF; border: 1px solid #E7DFF2; '
            'border-radius: 16px; padding: 16px; color: #3E3552; font-family: Manrope; '
            'font-size: 13px; selection-background-color: #C9E3E2; selection-color: #2F3C4D; }')
        root.addWidget(self.view, 1)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        self.count_label = QLabel(f'реплик: {len(self._entries)}')
        self.count_label.setStyleSheet('color: #857D9F; font-size: 12px;')
        footer.addWidget(self.count_label)
        footer.addStretch(1)
        self.copy_btn = QPushButton('Копировать')
        self.copy_btn.setObjectName('secondary')
        self.copy_btn.clicked.connect(self._copy)
        footer.addWidget(self.copy_btn)
        self.save_btn = QPushButton('Сохранить .txt')
        self.save_btn.setObjectName('secondary')
        self.save_btn.clicked.connect(self._save)
        footer.addWidget(self.save_btn)
        clear_btn = QPushButton('Очистить')
        clear_btn.setObjectName('ghost')
        clear_btn.clicked.connect(self._clear)
        footer.addWidget(clear_btn)
        close_btn = QPushButton('Закрыть')
        close_btn.setObjectName('secondary')
        close_btn.clicked.connect(self.accept)
        footer.addWidget(close_btn)
        root.addLayout(footer)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        theme.exclude_from_capture(self)

    def _copy(self) -> None:
        QApplication.clipboard().setText(self._plain)
        self.copy_btn.setText('Скопировано')

    def _save(self) -> None:
        folder = Path.home() / 'Documents'
        if not folder.exists():
            folder = Path.home()
        suggested = folder / f'zerkalo-journal-{datetime.now():%Y%m%d-%H%M}.txt'
        path, _ = QFileDialog.getSaveFileName(self, 'Сохранить журнал перевода', str(suggested),
                                              'Текстовый файл (*.txt);;Все файлы (*)')
        if not path:
            return
        try:
            Path(path).write_text(self._plain, encoding='utf-8-sig')
        except OSError as exc:
            QMessageBox.warning(self, 'Не удалось сохранить файл', str(exc))
            return
        self.save_btn.setText('Сохранено ✓')

    def _clear(self) -> None:
        answer = QMessageBox.question(self, 'Очистить журнал',
                                      'Удалить все записи журнала из памяти? Сохранённый файл останется.')
        if answer == QMessageBox.StandardButton.Yes:
            self.cleared.emit()
            self.accept()