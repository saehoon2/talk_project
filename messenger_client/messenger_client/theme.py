"""앱의 색·글꼴·아이콘. 화면 코드에는 색을 직접 적지 않고 여기서 가져온다."""

from functools import cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

INK, SUB, FAINT = "#1f1e1c", "#6b6962", "#8f8c84"
LINE, PAPER, PANEL, GROUND = "#d9d6cc", "#ffffff", "#faf9f5", "#f0ede6"
BLUE, BLUE_BG, BLUE_LINE = "#0f5aa6", "#e6f0fb", "#3a86d6"
ONLINE, OFFLINE, ALERT = "#5a9a1f", "#b4b1a8", "#e14b4b"
TONES = {  # 배지의 (글자, 바탕)
    "ok": ("#3b6d11", "#e6f0d9"),
    "warn": ("#854f0b", "#faecd9"),
    "bad": ("#a32d2d", "#fbe7e7"),
    "info": (BLUE, BLUE_BG),
    "": (SUB, "#eeebe3"),
}
FONTS = ["Malgun Gothic", "Apple SD Gothic Neo", "Noto Sans KR", "Noto Sans CJK KR", "NanumGothic"]

QSS = f"""
QWidget {{ color: {INK}; font-size: 14px; }}
QToolTip {{ color: {INK}; background: {PAPER}; border: 1px solid {LINE}; }}
#window, #ground, #ground QScrollArea, #ground QScrollArea > QWidget > QWidget
    {{ background: {GROUND}; }}
#nav {{ background: {GROUND}; border-right: 1px solid {LINE}; }}
#panel {{ background: {PANEL}; border-right: 1px solid {LINE}; }}
#header, #footer {{ background: {PAPER}; }}
#header {{ border-bottom: 1px solid {LINE}; }}
#footer {{ border-top: 1px solid {LINE}; }}
QScrollArea {{ border: none; }}
QLabel {{ background: transparent; }}
#title {{ font-size: 16px; font-weight: 700; }}
#sub {{ color: {SUB}; font-size: 13px; }}
#faint {{ color: {FAINT}; font-size: 12px; }}
#strong {{ font-weight: 700; }}
#error {{ color: #a32d2d; }}
QListWidget {{ background: {PANEL}; border: none; outline: none; }}
QListWidget::item {{ border-bottom: 1px solid {LINE}; }}
QListWidget::item:selected {{ background: {BLUE_BG}; }}
QLineEdit {{ background: {PAPER}; border: 1px solid #cbc8be; border-radius: 10px;
    padding: 9px 12px; selection-background-color: {BLUE_LINE}; }}
QComboBox {{ background: {PAPER}; border: 1px solid #cbc8be; border-radius: 10px;
    padding: 7px 12px; }}
QComboBox:focus {{ border-color: {BLUE_LINE}; }}
QComboBox::drop-down {{ border: none; width: 28px; }}
QComboBox QAbstractItemView {{ background: {PAPER}; border: 1px solid {LINE};
    selection-background-color: {BLUE_BG}; selection-color: {INK}; }}
QFrame#person:hover {{ background: #f6f4ee; }}
QFrame#person {{ background: {PAPER}; border: 1px solid #cfccc1; border-radius: 13px; }}
QFrame#person:focus {{ border-color: {BLUE_LINE}; }}
QLineEdit:focus {{ border-color: {BLUE_LINE}; }}
QPushButton {{ background: {PAPER}; border: 1px solid #c4c1b7; border-radius: 10px;
    padding: 7px 15px; }}
QPushButton:hover {{ background: #f6f4ee; }}
QPushButton:focus {{ border-color: {BLUE_LINE}; }}
QPushButton:disabled {{ color: {FAINT}; background: #eeebe3; }}
QPushButton#primary {{ background: {INK}; color: white; border-color: {INK}; }}
QPushButton#primary:hover {{ background: #3a3935; }}
QPushButton#primary:disabled {{ background: #9b988f; border-color: #9b988f; }}
QPushButton#chip {{ color: {SUB}; font-size: 13px; padding: 4px 9px; border-radius: 6px; }}
QPushButton#icon {{ border: none; background: transparent; padding: 6px; }}
QPushButton#icon:hover {{ background: #eeebe3; }}
QToolButton#navitem {{ border: 1px solid transparent; border-radius: 12px; color: {SUB};
    font-size: 13px; padding: 7px 0 6px 0; }}
QToolButton#navitem:hover {{ background: #e8e5dc; }}
QToolButton#navitem:checked {{ background: {PAPER}; border-color: {BLUE_LINE}; color: {BLUE}; }}
#bubble {{ background: {PAPER}; border: 1px solid {LINE}; border-radius: 13px; }}
#mine {{ background: {BLUE_BG}; border: none; border-radius: 13px; }}
#mine QLabel {{ color: #0c447c; }}
#card {{ background: {PAPER}; border: 1px solid #c9c6bb; border-radius: 13px; }}
#cardhead {{ background: {PANEL}; border-bottom: 1px solid #c9c6bb;
    border-top-left-radius: 13px; border-top-right-radius: 13px; }}
#cardheadwarn {{ background: #faecd9; border-bottom: 1px solid #ecd2ad;
    border-top-left-radius: 13px; border-top-right-radius: 13px; }}
#claim {{ background: {PAPER}; border: 1px solid #cfccc1; border-radius: 13px; }}
#toast {{ background: {PAPER}; border: 1px solid #c4c1b7; border-radius: 13px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #cbc8be; border-radius: 3px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
"""

PATHS = {  # 24×24 칸에 그린 선 아이콘
    "chat": '<path d="M9 4h11v9h-3v3l-4-3H9z"/><path d="M6 9H4v9h2v3l4-3h4v-2"/>',
    "bot": '<rect x="5" y="7" width="14" height="10" rx="2"/><path d="M12 7V4M9 11v1M15 11v1'
    'M9 20l1-3M15 20l-1-3M3 11v3M21 11v3"/>',
    "people": '<circle cx="9" cy="8" r="3.5"/><path d="M3 20v-2a4 4 0 014-4h4a4 4 0 014 4v2'
    'M16 4.8a3.5 3.5 0 010 6.4M21 20v-2a4 4 0 00-3-3.8"/>',
    "gear": '<circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1'
    'M16.3 16.3l2.1 2.1M5.6 18.4l2.1-2.1M16.3 7.7l2.1-2.1"/>',
    "receipt": '<path d="M6 3h12v18l-2-1.5-2 1.5-2-1.5-2 1.5-2-1.5L6 21zM9 8h6M9 12h6"/>',
    "book": '<path d="M12 6c-2-1.3-5-1.5-8-1v13c3-.5 6-.3 8 1 2-1.3 5-1.5 8-1V5'
    'c-3-.5-6-.3-8 1zM12 6v13"/>',
    "list": '<path d="M10 6h10M10 12h10M10 18h10M4 6l1 1 2-2M4 12l1 1 2-2M4 18l1 1 2-2"/>',
    "check": '<path d="M7 3h7l4 4v14H7zM14 3v4h4M10 14l2 2 3-4"/>',
    "doc": '<path d="M7 3h7l4 4v14H7zM14 3v4h4M10 12h5M10 16h5"/>',
    "clip": '<path d="M20 11l-8.5 8.5a5 5 0 01-7-7L13 4a3.3 3.3 0 014.7 4.7'
    'l-8.5 8.5a1.7 1.7 0 01-2.4-2.4L14 7.5"/>',
    "down": '<path d="M7 10l5 5 5-5"/>',
    "bell": '<path d="M6 16V11a6 6 0 0112 0v5l1.5 2h-15zM10 21h4"/>',
    "warn": '<path d="M12 4l9 16H3zM12 10v4M12 17v.5"/>',
}


@cache
def pixmap(name: str, color: str = SUB, size: int = 24) -> QPixmap:
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}"'
        f' stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{PATHS[name]}</svg>'
    )
    image = QPixmap(size * 2, size * 2)  # 고해상도 화면에서도 선명하게 두 배로 그린다
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    QSvgRenderer(QByteArray(svg.encode())).render(painter, QRectF(0, 0, size * 2, size * 2))
    painter.end()
    image.setDevicePixelRatio(2)
    return image


def nav_icon(name: str) -> QIcon:
    icon = QIcon(pixmap(name, SUB, 26))
    icon.addPixmap(pixmap(name, BLUE, 26), QIcon.Mode.Normal, QIcon.State.On)
    return icon


def apply(app: QApplication) -> None:
    font = QFont()
    font.setFamilies(FONTS)
    app.setFont(font)
    app.setStyle("Fusion")
    palette = app.palette()
    palette.setColor(palette.ColorRole.PlaceholderText, QColor(FAINT))
    app.setPalette(palette)
    app.setStyleSheet(QSS)
