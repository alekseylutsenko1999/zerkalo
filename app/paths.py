# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

import os
import sys
from pathlib import Path


def _root() -> Path:
    if getattr(sys, 'frozen', False):
        return Path(getattr(sys, '_MEIPASS', Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


ROOT = _root()
ASSETS = ROOT / 'assets'
ICONS = ASSETS / 'icons'
FONTS = ASSETS / 'fonts'
MODELS = ROOT / 'models'
WHISPER_DIR = MODELS / 'whisper-small'
DATA = ROOT / 'data'
DATA.mkdir(parents=True, exist_ok=True)
SETTINGS_FILE = DATA / 'settings.json'


def ensure_data() -> None:
    DATA.mkdir(parents=True, exist_ok=True)


def resource(*parts: str) -> str:
    return os.fspath(ASSETS.joinpath(*parts))