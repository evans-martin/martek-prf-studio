"""Martek PRF Studio v1.5.1 - look and feel."""
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap, QLinearGradient, QBrush, QPen

DARK = dict(bg="#12151c", panel="#181c25", card="#1e2330", border="#2a3142", text="#e6e9f0", sub="#8b93a7",
            accent="#3ea6ff", accent2="#2b7fd0", row_alt="#161a22", sel="#25456b", ok="#3ecf8e", warn="#f5b942",
            bad="#ff6b6b", info="#7aa2ff", input="#0f1218")
LIGHT = dict(bg="#f3f5f9", panel="#ffffff", card="#ffffff", border="#d9dee8", text="#1b2130", sub="#677088",
             accent="#1f7ae0", accent2="#1862b5", row_alt="#f7f9fc", sel="#cfe3fb", ok="#12975f", warn="#b87908",
             bad="#d43f3f", info="#2f5fd0", input="#ffffff")


def palette(dark: bool):
    return DARK if dark else LIGHT


def stylesheet(dark: bool = True) -> str:
    c = palette(dark)
    return f"""
* {{ font-family: "Segoe UI", "Inter", "Helvetica Neue", Arial, sans-serif; font-size: 13px; color: {c['text']}; }}
QMainWindow, QDialog, QWidget#root {{ background: {c['bg']}; }}
QToolTip {{ background: {c['card']}; color: {c['text']}; border: 1px solid {c['border']}; padding: 4px 6px; }}
QFrame#sidebar, QFrame#inspector {{ background: {c['panel']}; border: none; }}
QFrame#sidebar {{ border-right: 1px solid {c['border']}; }}
QFrame#inspector {{ border-left: 1px solid {c['border']}; }}
QFrame#topbar {{ background: {c['panel']}; border-bottom: 1px solid {c['border']}; }}
QFrame#card {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: 10px; }}
QLabel#h1 {{ font-size: 20px; font-weight: 700; }}
QLabel#h2 {{ font-size: 11px; font-weight: 700; color: {c['sub']}; letter-spacing: 1px; }}
QLabel#sub {{ color: {c['sub']}; }}
QLabel#brand {{ font-size: 15px; font-weight: 700; }}
QLabel#chip {{ border-radius: 9px; padding: 2px 10px; font-weight: 600; background: {c['card']}; }}
QToolButton, QPushButton {{ background: {c['card']}; border: 1px solid {c['border']}; border-radius: 8px;
    padding: 7px 14px; font-weight: 600; }}
QToolButton:hover, QPushButton:hover {{ border-color: {c['accent']}; }}
QToolButton:pressed, QPushButton:pressed {{ background: {c['border']}; }}
QToolButton:disabled, QPushButton:disabled {{ color: {c['sub']}; border-color: {c['border']}; background: {c['panel']}; }}
QPushButton#primary, QToolButton#primary {{ background: {c['accent']}; border-color: {c['accent']}; color: white; }}
QPushButton#primary:hover, QToolButton#primary:hover {{ background: {c['accent2']}; }}
QPushButton#primary:disabled {{ background: {c['border']}; color: {c['sub']}; }}
QPushButton#danger {{ color: {c['bad']}; }}
QPushButton#ghost {{ background: transparent; border: none; color: {c['accent']}; padding: 4px 8px; }}
QPushButton#nav {{ text-align: left; border: none; background: transparent; padding: 9px 12px; border-radius: 8px;
    font-weight: 500; }}
QPushButton#nav:hover {{ background: {c['card']}; }}
QPushButton#nav:checked {{ background: {c['sel']}; font-weight: 700; }}
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit {{ background: {c['input']}; border: 1px solid {c['border']};
    border-radius: 8px; padding: 6px 9px; selection-background-color: {c['accent']}; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border-color: {c['accent']}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {c['card']}; border: 1px solid {c['border']}; selection-background-color: {c['sel']}; }}
QTableView, QTableWidget {{ background: {c['panel']}; alternate-background-color: {c['row_alt']};
    border: none; gridline-color: transparent; selection-background-color: {c['sel']}; selection-color: {c['text']};
    outline: 0; }}
QTableView::item, QTableWidget::item {{ padding: 4px 8px; border: none; }}
QTableView::item:selected {{ background: {c['sel']}; }}
QHeaderView::section {{ background: {c['bg']}; color: {c['sub']}; border: none; border-bottom: 1px solid {c['border']};
    padding: 8px 10px; font-weight: 700; font-size: 11px; }}
QTableCornerButton::section {{ background: {c['bg']}; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 12px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {c['border']}; border-radius: 5px; min-height: 30px; margin: 2px; }}
QScrollBar::handle:vertical:hover {{ background: {c['sub']}; }}
QScrollBar:horizontal {{ background: transparent; height: 12px; }}
QAbstractScrollArea::corner {{ background: {c['panel']}; border: none; }}
QScrollBar::handle:horizontal {{ background: {c['border']}; border-radius: 5px; min-width: 30px; margin: 2px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QStatusBar {{ background: {c['panel']}; border-top: 1px solid {c['border']}; color: {c['sub']}; }}
QStatusBar::item {{ border: none; }}
QProgressBar {{ background: {c['input']}; border: 1px solid {c['border']}; border-radius: 6px; text-align: center; height: 14px; }}
QProgressBar::chunk {{ background: {c['accent']}; border-radius: 5px; }}
QTabWidget::pane {{ border: 1px solid {c['border']}; border-radius: 8px; top: -1px; background: {c['panel']}; }}
QTabBar::tab {{ background: transparent; padding: 8px 18px; border: none; color: {c['sub']}; font-weight: 600; }}
QTabBar::tab:selected {{ color: {c['text']}; border-bottom: 2px solid {c['accent']}; }}
QCheckBox, QRadioButton {{ spacing: 8px; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 16px; height: 16px; }}
QCheckBox::indicator {{ border: 1px solid {c['border']}; border-radius: 4px; background: {c['input']}; }}
QCheckBox::indicator:checked {{ background: {c['accent']}; border-color: {c['accent']}; }}
QMenu {{ background: {c['card']}; border: 1px solid {c['border']}; padding: 6px; border-radius: 8px; }}
QMenu::item {{ padding: 7px 22px; border-radius: 6px; }}
QMenu::item:selected {{ background: {c['sel']}; }}
QMenu::separator {{ height: 1px; background: {c['border']}; margin: 5px 8px; }}
QSplitter::handle {{ background: {c['border']}; width: 1px; }}
QMessageBox {{ background: {c['bg']}; }}
"""


def asset_path(name: str) -> str:
    import os, sys
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    for cand in (os.path.join(base, "prfstudio", "assets", name), os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", name)):
        if os.path.exists(cand):
            return cand
    return ""


def logo_pixmap(size: int = 0):
    from PySide6.QtGui import QPixmap
    pm = QPixmap(asset_path("logo.png"))
    if size and not pm.isNull():
        pm = pm.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    return pm


def app_icon() -> QIcon:
    pm = logo_pixmap()
    if not pm.isNull():
        return QIcon(pm)
    return _fallback_icon()


def _fallback_icon() -> QIcon:
    icon = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(s, s)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        g = QLinearGradient(0, 0, s, s)
        g.setColorAt(0, QColor("#4db3ff"))
        g.setColorAt(1, QColor("#2467d6"))
        p.setBrush(QBrush(g))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(s * .04, s * .04, s * .92, s * .92), s * .22, s * .22)
        p.setPen(QPen(QColor("white")))
        f = QFont("Segoe UI", max(6, int(s * .46)))
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(0, 0, s, s * .96), Qt.AlignmentFlag.AlignCenter, "P")
        p.end()
        icon.addPixmap(pm)
    return icon
