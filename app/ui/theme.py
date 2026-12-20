# Разработано alekseylutsenko1999@gmail.com · © 2026 Aleksei Lutsenko · PolyForm-Noncommercial-1.0.0
from __future__ import annotations

import ctypes

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import (
    QColor,
    QFontDatabase,
    QIcon,
    QPainter,
    QPalette,
    QPixmap,
)
from PySide6.QtSvg import QSvgRenderer

from ..paths import ASSETS, FONTS, ICONS

# --------------------------------------------------- pastel light palette
BG = '#F8F5FC'
BG_SOFT = '#F1ECF9'
PANEL = '#FFFFFF'
PANEL_2 = '#F8F3FD'
BORDER = '#E7DFF2'
BORDER_HI = '#D2C4E6'
TEXT = '#3E3552'
TEXT_SOFT = '#5D5472'
MUTED = '#817798'
DIM = '#A098B0'
CYAN = '#338B9C'
CYAN_DIM = '#73BCC5'
VIOLET = '#7F70B6'
MINT = '#4E9B83'
AMBER = '#A8783E'
ROSE = '#C26B7D'

FONT = 'Manrope'
MONO = 'JetBrains Mono'

_fonts_loaded = False


def load_fonts() -> None:
    global _fonts_loaded
    if _fonts_loaded:
        return
    for f in (FONTS / 'Manrope.ttf', FONTS / 'JetBrainsMono.ttf'):
        if f.exists():
            QFontDatabase.addApplicationFont(str(f))
    _fonts_loaded = True


def qcolor(value: str, alpha: int = 255) -> QColor:
    c = QColor(value)
    c.setAlpha(alpha)
    return c


def light_palette() -> QPalette:
    p = QPalette()
    p.setColor(QPalette.ColorRole.Window, QColor(BG))
    p.setColor(QPalette.ColorRole.WindowText, QColor(TEXT))
    p.setColor(QPalette.ColorRole.Base, QColor('#FFFFFF'))
    p.setColor(QPalette.ColorRole.AlternateBase, QColor(PANEL_2))
    p.setColor(QPalette.ColorRole.Text, QColor(TEXT))
    p.setColor(QPalette.ColorRole.Button, QColor(PANEL))
    p.setColor(QPalette.ColorRole.ButtonText, QColor(TEXT))
    p.setColor(QPalette.ColorRole.Highlight, QColor('#B9DEDA'))
    p.setColor(QPalette.ColorRole.HighlightedText, QColor('#26364A'))
    p.setColor(QPalette.ColorRole.ToolTipBase, QColor('#FFFDFF'))
    p.setColor(QPalette.ColorRole.ToolTipText, QColor(TEXT))
    p.setColor(QPalette.ColorRole.PlaceholderText, QColor(DIM))
    return p


def px_icon(name: str, color: str, size: int = 22) -> QIcon:
    path = ICONS / f'{name}.svg'
    if not path.exists():
        return QIcon()
    svg = path.read_text(encoding='utf-8').replace('currentColor', color)
    renderer = QSvgRenderer(QByteArray(svg.encode('utf-8')))
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter)
    painter.end()
    pm.setDevicePixelRatio(2.0)
    return QIcon(pm)


def logo_pixmap(size: int = 40) -> QPixmap:
    renderer = QSvgRenderer(str(ASSETS / 'logo.svg'))
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter)
    painter.end()
    pm.setDevicePixelRatio(2.0)
    return pm


def set_light_titlebar(window) -> None:
    """Ask DWM for a light native frame on Windows 10/11 (best effort)."""
    try:
        hwnd = int(window.winId())
        value = ctypes.c_int(0)
        for attr in (20, 19):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(value), ctypes.sizeof(value))
    except Exception:
        pass


def exclude_from_capture(window) -> None:
    """Windows 10 2004+: hide our own windows from our screen captures (and from shared screens)."""
    try:
        hwnd = int(window.winId())
        ctypes.windll.user32.SetWindowDisplayAffinity(hwnd, 0x00000011)
    except Exception:
        pass


def stylesheet() -> str:
    chevron = (ICONS / 'chevron-down.png').as_posix()
    return f'''
    * {{
        font-family: '{FONT}', 'Segoe UI', 'Microsoft YaHei UI', sans-serif;
        color: {TEXT};
        outline: none;
    }}
    QMainWindow, QWidget#root {{ background-color: {BG}; }}
    QDialog {{ background-color: {BG}; }}
    QWidget[transparent='true'] {{ background: transparent; }}
    QLabel {{ background: transparent; }}
    QToolTip {{ background: #FFFDFF; color: {TEXT}; border: 1px solid {BORDER_HI}; padding: 6px 8px; }}

    QFrame#sidebar {{ background-color: {BG_SOFT}; border: none; border-right: 1px solid #E5DCEF; }}
    QLabel#brandTitle {{ font-size: 20px; font-weight: 800; letter-spacing: 3px; color: #4D4167; }}
    QLabel#brandSub {{ font-family: '{MONO}'; font-size: 9px; font-weight: 600; letter-spacing: 1.4px; color: #9586AE; }}
    QLabel#sectionLabel {{ font-family: '{MONO}'; font-size: 10px; font-weight: 600; letter-spacing: 1.5px; color: #988BAD; }}
    QPushButton#navButton {{
        text-align: left; padding: 12px 14px; border-radius: 14px; border: 1px solid transparent;
        background: transparent; color: {MUTED}; font-size: 14px; font-weight: 600;
    }}
    QPushButton#navButton:hover {{ background: rgba(130, 111, 165, 18); color: #4D4262; }}
    QPushButton#navButton:checked {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 rgba(148, 216, 210, 140), stop:1 rgba(186, 174, 232, 115)); color: #3E3552; border: 1px solid rgba(108, 164, 171, 105); }}
    QFrame#sidebarFooter {{ background: rgba(255, 255, 255, 165); border: 1px solid #E5DCF1; border-radius: 16px; }}
    QLabel#privacyTitle {{ font-size: 12px; font-weight: 700; color: #514667; }}
    QLabel#privacyText {{ font-size: 11px; color: {DIM}; }}

    QLabel#eyebrow {{ font-family: '{MONO}'; font-size: 10px; font-weight: 600; letter-spacing: 1.8px; color: {CYAN}; }}
    QLabel#h1 {{ font-size: 32px; font-weight: 800; color: #3B3351; }}
    QLabel#subtitle {{ font-size: 14px; font-weight: 500; color: {MUTED}; }}
    QLabel#sectionTitle {{ font-size: 16px; font-weight: 700; color: #453C5C; }}
    QLabel#muted {{ font-size: 13px; color: {MUTED}; }}
    QLabel#tiny {{ font-size: 11px; color: {DIM}; }}
    QLabel#mono {{ font-family: '{MONO}'; font-size: 11px; color: {MUTED}; }}
    QLabel#cardTitle {{ font-size: 20px; font-weight: 800; color: #3E3655; }}
    QLabel#cardDesc {{ font-size: 13px; color: #7B718F; }}
    QLabel#pill {{ background: rgba(132, 112, 166, 20); border: 1px solid rgba(132, 112, 166, 45); border-radius: 11px; padding: 4px 9px; font-family: '{MONO}'; font-size: 10px; font-weight: 600; color: #65577C; }}
    QLabel#pillAccent {{ background: rgba(73, 156, 171, 24); border: 1px solid rgba(73, 156, 171, 58); border-radius: 11px; padding: 4px 9px; font-family: '{MONO}'; font-size: 10px; font-weight: 600; color: #2E7F8C; }}
    QLabel#pillMint {{ background: rgba(73, 155, 130, 24); border: 1px solid rgba(73, 155, 130, 58); border-radius: 11px; padding: 4px 9px; font-family: '{MONO}'; font-size: 10px; font-weight: 600; color: #347D69; }}
    QLabel#pillViolet {{ background: rgba(133, 111, 192, 24); border: 1px solid rgba(133, 111, 192, 55); border-radius: 11px; padding: 4px 9px; font-family: '{MONO}'; font-size: 10px; font-weight: 600; color: #615098; }}
    QLabel#pillWarn {{ background: #FFF4DF; border: 1px solid #EBD8B7; border-radius: 11px; padding: 4px 9px; font-family: '{MONO}'; font-size: 10px; font-weight: 600; color: #98703C; }}

    QFrame#card {{ background-color: {PANEL}; border: 1px solid {BORDER}; border-radius: 22px; }}
    QFrame#softCard {{ background-color: #FCFAFF; border: 1px solid #E9E1F5; border-radius: 18px; }}
    QFrame#stepCard {{ background-color: #FBF8FF; border: 1px solid #EBE3F5; border-radius: 16px; }}
    QFrame#screenHero {{ background-color: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #E5F5F2, stop:0.55 #F7F4FD, stop:1 #FCFAFF); border: 1px solid #D4E4E7; border-radius: 26px; }}
    QFrame#incomingCard {{ background-color: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #E4F5F2, stop:0.55 #F5FBFC, stop:1 #FCFAFF); border: 1px solid #C4E2DD; border-radius: 24px; }}
    QFrame#outgoingCard {{ background-color: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #EFEBFA, stop:0.55 #F9F7FE, stop:1 #FCFAFF); border: 1px solid #DAD0EF; border-radius: 24px; }}
    QFrame#innerDivider {{ background-color: #E8E0F3; border: none; max-height: 1px; min-height: 1px; }}
    QFrame#bannerWarn {{ background-color: #FFF7E7; border: 1px solid #EFDDBC; border-radius: 13px; }}
    QFrame#bannerError {{ background-color: #FDEDF2; border: 1px solid #EFC8D2; border-radius: 13px; }}
    QFrame#bannerInfo {{ background-color: #ECF6FA; border: 1px solid #C9E0EA; border-radius: 13px; }}
    QFrame#bannerOk {{ background-color: #ECF8F2; border: 1px solid #C4E1D5; border-radius: 13px; }}

    QPushButton#primary {{
        background-color: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #A6E2DD, stop:0.52 #BFD9F2, stop:1 #C7B8EF);
        color: #27354B; border: none; border-radius: 18px; padding: 0px 26px; min-height: 54px;
        font-size: 15px; font-weight: 800; letter-spacing: 0.1px;
    }}
    QPushButton#primary:hover {{ background-color: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #B9ECE6, stop:0.52 #CEE5F9, stop:1 #D8CCF6); }}
    QPushButton#primary:pressed {{ background-color: #8BCFC9; }}
    QPushButton#primary:disabled {{ background-color: #EBE5F3; color: #AEA5BC; }}
    QPushButton#primary[mode='stop'] {{ background-color: #FCECF0; color: #A75368; border: 1px solid #EBC1CD; }}
    QPushButton#primary[mode='stop']:hover {{ background-color: #F9DEE5; }}
    QPushButton#secondary {{ background-color: #FFFFFF; border: 1px solid #E0D6EF; border-radius: 13px; padding: 9px 16px; min-height: 20px; color: #514765; font-weight: 600; font-size: 13px; }}
    QPushButton#secondary:hover {{ background-color: #F8F2FE; border-color: #C9B5E0; color: #3F3458; }}
    QPushButton#secondary:disabled {{ color: #B3AAC2; border-color: #ECE5F3; }}
    QPushButton#ghost {{ background: transparent; border: none; border-radius: 10px; padding: 8px 12px; color: #81779A; font-weight: 600; font-size: 12px; }}
    QPushButton#ghost:hover {{ background: rgba(128, 111, 165, 18); color: #3F3558; }}
    QPushButton#ghost:disabled {{ color: #BAAFC8; }}
    QPushButton#iconButton {{ background: transparent; border: none; border-radius: 10px; padding: 7px; }}
    QPushButton#iconButton:hover {{ background: rgba(128, 111, 165, 22); }}
    QPushButton#windowButton {{ background: transparent; border: none; border-radius: 8px; padding: 7px; }}
    QPushButton#windowButton:hover {{ background: rgba(128, 111, 165, 25); }}
    QPushButton#closeWindowButton {{ background: transparent; border: none; border-radius: 8px; padding: 7px; }}
    QPushButton#closeWindowButton:hover {{ background: #F7DBE2; }}
    QPushButton#linkButton {{ background: transparent; border: none; color: #2E8797; text-align: left; padding: 0; font-weight: 600; font-size: 12px; }}
    QPushButton#linkButton:hover {{ color: #1F6D7C; }}

    QComboBox {{ background-color: #FCFAFF; border: 1px solid #DED3EC; border-radius: 11px; padding: 8px 32px 8px 12px; min-height: 22px; color: #443B58; font-size: 13px; font-weight: 600; }}
    QComboBox:hover {{ border-color: #C4B1DB; background-color: #F8F2FD; }}
    QComboBox:focus {{ border-color: #74B9C4; }}
    QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; width: 30px; border: none; }}
    QComboBox::down-arrow {{ image: url({chevron}); width: 14px; height: 14px; }}
    QComboBox QAbstractItemView {{ background-color: #FFFFFF; border: 1px solid #D9CCE9; border-radius: 10px; padding: 5px; color: #443B58; selection-background-color: #E1F1F1; selection-color: #2E4B51; outline: 0; }}
    QComboBox QAbstractItemView::item {{ padding: 7px 9px; min-height: 22px; }}

    QTextEdit#textInput {{ background-color: #FFFFFF; border: 1px solid #E0D6EF; border-radius: 20px; padding: 16px; color: #413850; font-size: 19px; font-weight: 500; selection-background-color: #C9E3E2; selection-color: #2F3C4D; }}
    QTextEdit#textInput:focus {{ border-color: #86BFC8; }}
    QTextEdit#textResult {{ background: transparent; border: none; padding: 0; color: #3B3352; font-size: 24px; font-weight: 600; selection-background-color: #C9E3E2; selection-color: #2F3C4D; }}
    QScrollArea {{ border: none; background: transparent; }}
    QScrollArea > QWidget > QWidget {{ background: transparent; }}
    QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: #D8CCE6; min-height: 30px; border-radius: 4px; }}
    QScrollBar::handle:vertical:hover {{ background: #C2B0DA; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
    QScrollBar:horizontal {{ height: 0px; }}

    QSlider::groove:horizontal {{ height: 5px; background: #E7DEF2; border-radius: 3px; }}
    QSlider::sub-page:horizontal {{ background: #7AC2C9; border-radius: 3px; }}
    QSlider::handle:horizontal {{ width: 18px; height: 18px; margin: -7px 0; border-radius: 9px; background: #FFFFFF; border: 2px solid #74B9C1; }}
    QSlider::handle:horizontal:hover {{ border-color: #4C9BA8; }}

    QCheckBox {{ color: #5B5170; font-size: 13px; spacing: 9px; }}
    QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 6px; border: 1px solid #CBBBE0; background: #FFFFFF; }}
    QCheckBox::indicator:checked {{ background: #80C5CB; border-color: #58A4B0; }}
    '''.replace('{chevron}', chevron)