"""GitHub 点星挂件：窗口左上角悬垂的小星星，悬浮提示，点击后由宿主窗口隐藏。

Copyright (c) 2026 Lisselde_E <Lisselde.E@outlook.com>.
Licensed under the GNU General Public License v3.0.
"""
import math

from PySide6.QtCore import Qt, QPointF, Signal
from PySide6.QtGui import (
    QColor, QPainter, QPainterPath, QPen, QRadialGradient,
)
from PySide6.QtWidgets import QLabel

from ui.festival import HangingOrnament

LEFT_INSET = 24


class StarPendant(HangingOrnament):
    """悬挂在窗口左上角的金色五角星，带轻微摆动与悬浮提示。"""

    WIDTH, HEIGHT = 40, 54
    PERIOD = 3.2
    ANGLE = 2.4
    ENVELOPE_PERIOD = 10.0

    clicked = Signal()

    ROPE = QColor('#b89a62')

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        self.setAttribute(Qt.WA_Hover, True)
        self.setCursor(Qt.PointingHandCursor)
        self._hovered = False
        self._pressed = False
        self._tip_text = ""
        self._tip = None

    def set_tip_text(self, text: str):
        self._tip_text = text
        if self._tip is not None:
            self._tip.setText(text)

    def enterEvent(self, event):
        self._hovered = True
        self._show_tip()
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self._pressed = False
        self._hide_tip()
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._pressed = True
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            was = self._pressed
            self._pressed = False
            self.update()
            if was and self.rect().contains(event.position().toPoint()):
                self._hide_tip()
                self.clicked.emit()

    def hideEvent(self, event):
        self._hide_tip()
        super().hideEvent(event)

    def _ensure_tip(self):
        if self._tip is not None:
            return self._tip
        host = self.parentWidget()
        if host is None:
            return None
        tip = QLabel(host)
        tip.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        tip.setStyleSheet(
            "QLabel { background-color: rgba(43, 47, 54, 238); color: #f8f9fa;"
            " border-radius: 7px; padding: 6px 10px; font-size: 12px; }")
        self._tip = tip
        return tip

    def _show_tip(self):
        tip = self._ensure_tip()
        if tip is None or not self._tip_text:
            return
        tip.setText(self._tip_text)
        tip.adjustSize()
        host = tip.parentWidget()
        x = self.x() + self.width() + 4
        y = self.y() + 2
        if host is not None:
            x = min(x, max(0, host.width() - tip.width() - 12))
            y = min(y, max(0, host.height() - tip.height() - 12))
        tip.move(x, y)
        tip.show()
        tip.raise_()

    def _hide_tip(self):
        if self._tip is not None:
            self._tip.hide()

    def paint_ornament(self, p: QPainter):
        # 吊绳与顶部小环
        p.setPen(QPen(self.ROPE, 1.0))
        p.drawLine(QPointF(0, 1), QPointF(0, 20))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(0, 2.0), 1.5, 1.5)

        cx, cy = 0.0, 31.0
        # 柔和光晕：悬浮时略亮，让星星有被点亮的感觉
        glow = QRadialGradient(QPointF(cx, cy), 20)
        glow_alpha = 56 if self._hovered else 24
        glow.setColorAt(0.0, QColor(255, 212, 59, glow_alpha))
        glow.setColorAt(0.6, QColor(255, 212, 59, glow_alpha // 3))
        glow.setColorAt(1.0, QColor(255, 212, 59, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QPointF(cx, cy), 20, 20)

        star = QPainterPath()
        for i in range(10):
            radius = 11.2 if i % 2 == 0 else 5.0
            angle = -math.pi / 2 + i * math.pi / 5
            point = QPointF(cx + math.cos(angle) * radius,
                            cy + math.sin(angle) * radius)
            if i == 0:
                star.moveTo(point)
            else:
                star.lineTo(point)
        star.closeSubpath()

        # 高光压低：中心不再是近白，保持饱和金但不过曝
        fill = QRadialGradient(QPointF(cx - 3.6, cy - 4.4), 17)
        if self._hovered:
            fill.setColorAt(0.0, QColor('#f9de8f'))
            fill.setColorAt(0.5, QColor('#f7c93a'))
            fill.setColorAt(1.0, QColor('#e9990c'))
            pen_color = QColor('#d98200')
        else:
            fill.setColorAt(0.0, QColor('#f4d06a'))
            fill.setColorAt(0.5, QColor('#eeb62c'))
            fill.setColorAt(1.0, QColor('#dc8f0b'))
            pen_color = QColor('#c8800a')
        p.setPen(QPen(pen_color, 0.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(fill)
        p.drawPath(star)
