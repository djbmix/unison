"""Paletas, hoja de estilos y logo de Unison."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPixmap

# Midnight Pro (oscura, por defecto)
DARK = dict(
    bg="#0F1117", panel="#1A1D27", panel2="#222636", border="#2A2E3D",
    text="#E8EAF0", muted="#8B91A5", accent="#6C5CE7", accent_hover="#8072F0",
    accent2="#00D1B2", keep="#00D1B2", danger="#FF5C7A", sel="#2B2F45",
    on_accent="#FFFFFF",
)

# Clean Light (clara)
LIGHT = dict(
    bg="#F6F7FB", panel="#FFFFFF", panel2="#EEF1F8", border="#E3E6EF",
    text="#1F2430", muted="#6B7280", accent="#2F6BFF", accent_hover="#4C80FF",
    accent2="#0E9F8E", keep="#16A34A", danger="#DC2626", sel="#E4ECFF",
    on_accent="#FFFFFF",
)

_QSS = """
QWidget { background: transparent; color: @text@; font-size: 13px; }
QMainWindow, QWidget#root, QDialog, QMessageBox, QProgressDialog, QFileDialog { background: @bg@; }
QStatusBar { color: @muted@; background: @bg@; }
QToolTip { background: @panel@; color: @text@; border: 1px solid @border@; padding: 4px; }

QFrame#panel { background: @panel@; border: 1px solid @border@; border-radius: 12px; }
QFrame#dropzone { background: @panel@; border: 2px dashed @border@; border-radius: 20px; }
QFrame#dropzone[drag="true"] { border-color: @accent@; background: @panel2@; }

QLabel#muted { color: @muted@; }
QLabel#title { font-size: 24px; font-weight: 700; }
QLabel#h2 { font-size: 20px; font-weight: 600; }
QLabel#summary { font-weight: 600; }

QPushButton { background: @panel2@; border: 1px solid @border@; border-radius: 8px; padding: 8px 14px; }
QPushButton:hover { border-color: @accent@; }
QPushButton:disabled { color: @muted@; border-color: @border@; }
QPushButton#primary { background: @accent@; border: 1px solid @accent@; color: @on_accent@; font-weight: 600; }
QPushButton#primary:hover { background: @accent_hover@; }
QPushButton#primary:disabled { background: @panel2@; border-color: @border@; color: @muted@; }
QPushButton#danger { background: @danger@; border: 1px solid @danger@; color: @on_accent@; font-weight: 600; }
QPushButton#danger:disabled { background: @panel2@; border-color: @border@; color: @muted@; }
QPushButton#ghost { background: transparent; border: 1px solid transparent; color: @muted@; }
QPushButton#ghost:hover { color: @text@; border-color: @border@; }

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background: @panel2@; border: 1px solid @border@; border-radius: 8px; padding: 6px 10px; }
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus { border-color: @accent@; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView { background: @panel@; border: 1px solid @border@;
    selection-background-color: @accent@; selection-color: @on_accent@; outline: 0; }

QTreeWidget { background: @panel@; border: 1px solid @border@; border-radius: 12px; outline: 0; }
QTreeWidget::item { padding: 5px 4px; }
QTreeWidget::item:selected { background: @sel@; color: @text@; }
QHeaderView::section { background: @panel2@; color: @muted@; border: none;
    border-bottom: 1px solid @border@; padding: 8px 6px; font-weight: 600; }

QProgressBar { background: @panel2@; border: none; border-radius: 5px; max-height: 10px; min-height: 10px; color: transparent; }
QProgressBar::chunk { background: @accent@; border-radius: 5px; }

QScrollBar:vertical { background: transparent; width: 12px; margin: 0; }
QScrollBar::handle:vertical { background: @border@; border-radius: 5px; min-height: 30px; margin: 2px; }
QScrollBar::handle:vertical:hover { background: @muted@; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 0; }
QScrollBar::handle:horizontal { background: @border@; border-radius: 5px; min-width: 30px; margin: 2px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

QCheckBox { spacing: 8px; }
QCheckBox::indicator { width: 16px; height: 16px; border-radius: 4px; border: 1px solid @border@; background: @panel2@; }
QCheckBox::indicator:checked { background: @accent@; border-color: @accent@; }

QSlider::groove:horizontal { height: 4px; background: @border@; border-radius: 2px; }
QSlider::sub-page:horizontal { background: @accent2@; border-radius: 2px; }
QSlider::handle:horizontal { background: @text@; width: 12px; margin: -4px 0; border-radius: 6px; }

QMenu { background: @panel@; border: 1px solid @border@; padding: 4px; }
QMenu::item { padding: 6px 18px; border-radius: 6px; }
QMenu::item:selected { background: @accent@; color: @on_accent@; }
"""


def build_qss(p: dict) -> str:
    qss = _QSS
    for k, v in p.items():
        qss = qss.replace(f"@{k}@", v)
    return qss


# --------------------------------------------------------------------------
# Logo: dos círculos que se superponen ("unísono")
# --------------------------------------------------------------------------
def draw_logo(painter: QPainter, rect: QRectF) -> None:
    painter.setRenderHint(QPainter.Antialiasing)
    r = rect.height() * 0.30
    cx, cy = rect.center().x(), rect.center().y()
    off = r * 0.62
    p1, p2 = QPainterPath(), QPainterPath()
    p1.addEllipse(QPointF(cx - off, cy), r, r)
    p2.addEllipse(QPointF(cx + off, cy), r, r)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(DARK["accent"]))
    painter.drawPath(p1)
    painter.setBrush(QColor(DARK["accent2"]))
    painter.drawPath(p2)
    painter.setBrush(QColor(255, 255, 255, 235))
    painter.drawPath(p1.intersected(p2))


def make_app_image(size: int) -> QImage:
    """Icono de la app: cuadrado redondeado oscuro con el logo."""
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    margin = size * 0.06
    rect = QRectF(margin, margin, size - 2 * margin, size - 2 * margin)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(DARK["bg"]))
    p.drawRoundedRect(rect, size * 0.22, size * 0.22)
    draw_logo(p, rect)
    p.end()
    return img


def logo_pixmap(size: int) -> QPixmap:
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    draw_logo(p, QRectF(0, 0, size, size))
    p.end()
    return QPixmap.fromImage(img)
