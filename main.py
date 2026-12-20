# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QLockFile
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

# Make both ``python main.py`` and ``python -m app`` style launch paths work.
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.logging_setup import configure_logging
from app.paths import ASSETS, DATA
from app.ui import theme
from app.ui.main_window import MainWindow


def _install_excepthook(log) -> None:
    def hook(exc_type, exc, tb):
        text = ''.join(traceback.format_exception(exc_type, exc, tb))
        log.error('Unhandled exception', exc_info=(exc_type, exc, tb))
        try:
            (DATA / 'error.log').write_text(text, encoding='utf-8')
        except OSError:
            pass
        try:
            QMessageBox.critical(None, 'ZERKALO', 'Неожиданная ошибка. Подробности в data/error.log.\n\n' + str(exc))
        except Exception:
            pass
    sys.excepthook = hook


def main() -> int:
    log = configure_logging()
    log.info('app.start')
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    app.setApplicationName('ZERKALO')
    app.setApplicationDisplayName('ZERKALO')
    app.setOrganizationName('Zerkalo')
    app.setWindowIcon(QIcon(str(ASSETS / 'zerkalo.ico')))
    theme.load_fonts()
    app.setFont(QFont(theme.FONT, 10))
    app.setPalette(theme.light_palette())
    app.setStyleSheet(theme.stylesheet())
    _install_excepthook(log)

    lock = QLockFile(str(DATA / 'zerkalo.lock'))
    lock.setStaleLockTime(0)
    if not lock.tryLock(200):
        log.info('app.single_instance_blocked')
        QMessageBox.information(None, 'ZERKALO', 'ZERKALO уже открыто. Найдите его окно на панели задач.')
        return 0

    # Heavy OCR/ASR imports happen only for the instance that actually runs.
    # A duplicate launch now shows the message immediately instead of warming up first.
    from app.warmup import warmup
    warmup()

    window = MainWindow()
    window.show()
    log.info('app.window_shown')
    code = app.exec()
    log.info('app.exit code=%s', code)
    try:
        lock.unlock()
    except Exception:
        pass
    return int(code)


if __name__ == '__main__':
    raise SystemExit(main())