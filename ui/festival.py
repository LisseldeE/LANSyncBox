"""
节日装饰管理
Copyright (c) 2026 Lisselde_E <Lisselde.E@outlook.com>.
Licensed under the GNU General Public License v3.0.
"""
import math
import os
import random
from dataclasses import dataclass
from datetime import date
from typing import Callable, Optional

from PySide6.QtCore import (
    QElapsedTimer, QEvent, QObject, QPoint, QPointF, QRectF, Qt, QTimer,
)
from PySide6.QtGui import (
    QColor, QLinearGradient, QPainter, QPainterPath, QPalette, QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QApplication, QWidget

from config import UserConfig
from i18n import I18n


# ---------------------------------------------------------------- 挂件基类


class HangingOrnament(QWidget):
    """悬挂类挂件基类：负责摆动、生命周期与旋转坐标系。

    子类只需给出尺寸和摆动参数，并在 paint_ornament() 里绘制——进入该函数时
    坐标原点已平移到悬挂点、且按当前摆角旋转完毕。

    _sway 是带相位滞后的次级摆动，用于尾巴、流苏一类被"甩在后面"的部分。
    """

    WIDTH, HEIGHT = 52, 74
    RIGHT_INSET = 30        # 距父控件右边缘，配合 place_ornament

    PERIOD = 2.4            # 摆动一个来回（秒）
    ANGLE = 2.8             # 最大摆角（度）
    ENVELOPE_PERIOD = 11.0  # 摆幅缓慢起伏的周期（秒），让节奏不机械
    SWAY_ANGLE = 0.0        # 次级摆动的摆角（度）
    SWAY_LAG = 0.55         # 次级摆动的相位滞后（弧度），同频才连贯

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(self.WIDTH, self.HEIGHT)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)  # 不挡下面的控件
        self._angle = 0.0
        self._sway = 0.0
        self._clock = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setInterval(16)   # 60fps：慢摆时 30fps 仍能看出轻微顿挫
        self._timer.timeout.connect(self._tick)

    # ---------------------------------------------------------- 生命周期

    def showEvent(self, event):
        super().showEvent(event)
        self._clock.start()
        self._timer.start()

    def hideEvent(self, event):
        # 窗口隐藏/最小化时彻底停表，不在后台空转
        self._timer.stop()
        super().hideEvent(event)

    def _tick(self):
        t = self._clock.elapsed() / 1000.0
        w = 2 * math.pi / self.PERIOD
        # 单一频率的正弦，只用慢速包络微调幅度；叠加异频谐波会产生拍频，
        # 看起来忽快忽慢、轨迹发飘
        envelope = 0.86 + 0.14 * math.sin(
            2 * math.pi * t / self.ENVELOPE_PERIOD + 0.6)
        phase = w * t
        self._angle = self.ANGLE * envelope * math.sin(phase)
        self._sway = self.SWAY_ANGLE * envelope * math.sin(
            phase - self.SWAY_LAG)
        self.update()

    # ---------------------------------------------------------- 绘制

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.translate(self.width() / 2.0, 0.0)   # 以悬挂点为圆心
        p.rotate(self._angle)
        self.paint_ornament(p)
        p.end()

    def paint_ornament(self, p: QPainter):
        raise NotImplementedError


# ---------------------------------------------------------------- 春节


class FestivalLantern(HangingOrnament):
    """挂在窗口右上角的小灯笼（春节）。

    穗子与灯身同频、只带一点相位滞后，看起来像被甩在后面的尾巴；若给穗子
    单独的周期，两者会互相打架，轨迹就不连贯了。
    """

    WIDTH, HEIGHT = 58, 76
    RIGHT_INSET = 33

    PERIOD = 2.4
    ANGLE = 2.8
    SWAY_ANGLE = 2.2        # 穗子的附加摆角
    SWAY_LAG = 0.55

    ROPE = QColor('#8f6c37')
    RED_EDGE = QColor('#a9231c')
    RIB = QColor(150, 30, 24, 140)   # 深红经线：比金线更像灯笼骨架
    GOLD = QColor('#d9a94e')
    GLOW = QColor(207, 58, 48, 40)   # 极淡暖光，让它在浅底上不像一张贴纸

    def paint_ornament(self, p: QPainter):
        # 吊绳 + 顶部小铜环
        p.setPen(QPen(self.ROPE, 1.2))
        p.drawLine(QPointF(0, 1), QPointF(0, 15))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(0, 2.0), 1.8, 1.8)

        # 灯身：略宽于高的扁圆，收口压上下金边
        body = QPainterPath()
        body.moveTo(-9.5, 18)
        body.cubicTo(-19.5, 21.5, -19.5, 50, -9.5, 53)
        body.lineTo(9.5, 53)
        body.cubicTo(19.5, 50, 19.5, 21.5, 9.5, 18)
        body.closeSubpath()

        # 极淡暖光：只在灯身外一圈，浅底上不至于像贴纸
        glow = QRadialGradient(QPointF(0, 35.5), 28)
        glow.setColorAt(0.0, self.GLOW)
        glow.setColorAt(0.62, QColor(207, 58, 48, 18))
        glow.setColorAt(1.0, QColor(207, 58, 48, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QPointF(0, 35.5), 28, 28)

        # 灯身填充：中心偏亮、边缘压暗，一点点体积就够了
        fill = QRadialGradient(QPointF(-4.3, 29), 28)
        fill.setColorAt(0.0, QColor('#dd4a3c'))
        fill.setColorAt(0.55, QColor('#cf3025'))
        fill.setColorAt(1.0, QColor('#b92219'))
        p.setPen(QPen(self.RED_EDGE, 0.9))
        p.setBrush(fill)
        p.drawPath(body)

        # 经线：深红细弧，这是"灯笼"最直接的识别点
        p.save()
        p.setClipPath(body)
        p.setPen(QPen(self.RIB, 0.9))
        p.setBrush(Qt.NoBrush)
        for rx in (6.7, 12.8):
            p.drawEllipse(QPointF(0, 35.5), rx, 17.5)
        p.restore()

        # 上下金边（略宽于收口，压住接缝）
        p.setPen(Qt.NoPen)
        p.setBrush(self.GOLD)
        p.drawRoundedRect(QRectF(-10, 16, 20, 3), 1.5, 1.5)
        p.drawRoundedRect(QRectF(-10, 51.5, 20, 3), 1.5, 1.5)

        # 穗子：在灯身坐标系里再叠一层相位滞后的小摆动
        p.translate(0, 54)
        p.rotate(self._sway)
        p.setPen(QPen(self.GOLD, 1.1))
        p.drawLine(QPointF(0, 0), QPointF(0, 2.5))
        p.setPen(Qt.NoPen)
        p.setBrush(self.GOLD)
        p.drawEllipse(QPointF(0, 4.0), 1.8, 2.1)
        p.setPen(QPen(self.GOLD, 0.9, Qt.SolidLine, Qt.RoundCap))
        for dx in (-3.1, -1.55, 0.0, 1.55, 3.1):
            p.drawLine(QPointF(0, 5.8), QPointF(dx, 16.0))


# ---------------------------------------------------------------- 圣诞


class ChristmasScene(QWidget):
    """圣诞场景：分隔线上积雪、右侧一棵小树、顶部飘少量雪。

    覆盖在整个窗口上，只画透明内容；锚点全部来自分隔线的实际位置，所以窗口
    缩放、布局变化都能跟上。绘制区域限制在分隔线以上，动画不会带着整窗重绘。
    """

    TREE_RIGHT = 20       # 树中心距分隔线右端的距离

    SNOW = QColor('#ffffff')
    TREE = QColor('#2f7d4f')
    TREE_DARK = QColor('#256a41')
    TRUNK = QColor('#7a5230')
    STAR = QColor('#e6b45c')
    BERRY = QColor('#cf3a30')

    def __init__(self, host: QWidget, divider: QWidget):
        super().__init__(host)
        self._host = host
        self._divider = divider
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setGeometry(host.rect())

        self._flakes = []          # [x, y, 速度, 半径, 漂移相位]
        self._clock = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)

    # ---------------------------------------------------------- 生命周期

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setGeometry(self._host.rect())

    def showEvent(self, event):
        super().showEvent(event)
        self._clock.start()
        self._timer.start()

    def hideEvent(self, event):
        self._timer.stop()
        super().hideEvent(event)

    def _tick(self):
        dt = min(self._clock.restart() / 1000.0, 0.1)
        line_y = self._line_y()
        for flake in self._flakes:
            flake[1] += flake[2] * dt
            flake[0] += math.sin(flake[4]) * 6.0 * dt
            flake[4] += dt * 0.8
            if flake[1] > line_y - 2:
                flake[0] = random.uniform(0, self.width())
                flake[1] = random.uniform(-12, 0)
        # 只重绘分隔线以上，避免每个动画帧都整窗刷新
        self.update(0, 0, self.width(), int(line_y) + 4)

    # ---------------------------------------------------------- 几何

    def _divider_rect(self) -> QRectF:
        top_left = self._divider.mapTo(self._host, QPoint(0, 0))
        return QRectF(top_left.x(), top_left.y(),
                      self._divider.width(), self._divider.height())

    def _line_y(self) -> float:
        d = self._divider_rect()
        return d.y() + d.height() / 2.0

    def _ensure_flakes(self):
        if self._flakes:
            return
        line_y = max(self._line_y(), 40)
        self._flakes = [
            [random.uniform(0, max(self.width(), 1)),
             random.uniform(-line_y, line_y - 4),
             random.uniform(8, 16),
             random.uniform(1.1, 2.0),
             random.uniform(0, math.tau)]
            for _ in range(10)
        ]

    # ---------------------------------------------------------- 绘制

    def paintEvent(self, _event):
        self._ensure_flakes()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)

        d = self._divider_rect()
        if d.width() <= 0:
            p.end()
            return
        ground = d.y() + d.height() / 2.0

        self._paint_snow_line(p, d)
        self._paint_tree(p, d.right() - self.TREE_RIGHT, ground)
        self._paint_flakes(p, ground)
        p.end()

    def _paint_snow_line(self, p, d: QRectF):
        """分隔线上积一层连续的雪，下沿严格压在线上。

        不用分段：分段拼出来会像"病斑"。整条线上用两个不同波长的正弦叠出缓慢
        起伏，只在两端收口；底部停在线的位置，不向下溢出。
        """
        y = d.y() + d.height() / 2.0
        x0 = d.x()
        x1 = d.x() + d.width() * 0.90
        taper = 16.0

        ridge = QPainterPath()
        ridge.moveTo(x0, y)
        x = x0
        while x < x1:
            height = (2.6 + 1.1 * math.sin(x * 0.05 + 0.5)
                      + 0.5 * math.sin(x * 0.17 + 2.1))
            edge = min(1.0, max((x - x0) / taper, 0.0),
                       max((x1 - x) / taper, 0.0))
            ridge.lineTo(x, y - max(height, 1.0) * edge ** 0.7)
            x += 1.2
        ridge.lineTo(x1, y)
        ridge.closeSubpath()

        p.setPen(Qt.NoPen)
        snow = QLinearGradient(0, y - 4.5, 0, y)
        snow.setColorAt(0.0, QColor('#ffffff'))
        snow.setColorAt(1.0, QColor('#e8f0f7'))
        p.setBrush(snow)
        p.drawPath(ridge)

    def _paint_tree(self, p, cx: float, ground: float):
        """右侧圣诞树：四层枝 + 树干 + 金星，枝端压雪、挂几颗果子。"""
        p.setPen(Qt.NoPen)

        p.setBrush(self.TRUNK)
        p.drawRoundedRect(QRectF(cx - 2.0, ground - 6.0, 4.0, 6.0), 0.9, 0.9)

        layers = ((0.0, 34, 15), (10.0, 29, 14), (19.5, 23, 13), (28.0, 16, 12))
        for lift, width, height in layers:
            base = ground - 6.0 - lift
            path = QPainterPath()
            path.moveTo(cx - width / 2, base)
            path.lineTo(cx + width / 2, base)
            path.lineTo(cx, base - height)
            path.closeSubpath()
            p.setBrush(self.TREE)
            p.drawPath(path)
            p.setBrush(self.TREE_DARK)
            p.drawPath(self._left_shade(cx, base, width, height))

            # 枝端积雪：两个下角各一小撮，树尖一点
            p.setBrush(self.SNOW)
            p.drawEllipse(QPointF(cx - width / 2 + 1.6, base - 1.4), 2.2, 1.6)
            p.drawEllipse(QPointF(cx + width / 2 - 1.6, base - 1.4), 2.2, 1.6)
            p.drawEllipse(QPointF(cx, base - height + 0.8), 1.6, 1.2)

        top = ground - 6.0 - 46.0
        star = QPainterPath()
        star.moveTo(cx, top - 5.0)
        star.lineTo(cx + 2.1, top - 1.3)
        star.lineTo(cx + 5.6, top)
        star.lineTo(cx + 2.1, top + 1.3)
        star.lineTo(cx, top + 5.0)
        star.lineTo(cx - 2.1, top + 1.3)
        star.lineTo(cx - 5.6, top)
        star.lineTo(cx - 2.1, top - 1.3)
        star.closeSubpath()
        p.setBrush(self.STAR)
        p.drawPath(star)

        p.setBrush(self.BERRY)
        p.drawEllipse(QPointF(cx - 7.5, ground - 15.5), 1.9, 1.9)
        p.drawEllipse(QPointF(cx + 8.0, ground - 27.0), 1.7, 1.7)
        p.setBrush(self.STAR)
        p.drawEllipse(QPointF(cx - 1.5, ground - 36.0), 1.5, 1.5)

    @staticmethod
    def _left_shade(cx: float, base: float, width: float,
                    height: float) -> QPainterPath:
        shade = QPainterPath()
        shade.moveTo(cx - width / 2, base)
        shade.lineTo(cx, base)
        shade.lineTo(cx, base - height)
        shade.closeSubpath()
        return shade

    def _paint_flakes(self, p, ground: float):
        p.setPen(Qt.NoPen)
        for x, y, _speed, radius, _phase in self._flakes:
            if y < ground - 1:
                p.setBrush(QColor(255, 255, 255, 200))
                p.drawEllipse(QPointF(x, y), radius, radius)


# ---------------------------------------------------------------- 中秋


class MidAutumnScene(QWidget):
    """中秋场景：分隔线上坐一只兔子，深色模式下右上角补一轮满月。

    兔子的"活"只做三件事：耳朵各自微摆、身体呼吸、头部轻微起伏。动作幅度
    都压在 1~2px，避免在窗口角落变成蹦跳的卡通。
    """

    RABBIT_RIGHT = 36      # 兔子中心距分隔线右端的距离
    PERIOD = 3.4

    FUR = QColor('#f7f4ec')
    FUR_EDGE = QColor('#b9b0a0')
    EAR_INNER = QColor('#e8a8b0')
    EYE = QColor('#3b3a38')
    MOON = QColor('#f2e3b6')

    def __init__(self, host: QWidget, divider: QWidget):
        super().__init__(host)
        self._host = host
        self._divider = divider
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setGeometry(host.rect())
        self._clock = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)

    # ---------------------------------------------------------- 生命周期

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setGeometry(self._host.rect())

    def showEvent(self, event):
        super().showEvent(event)
        self._clock.start()
        self._timer.start()

    def hideEvent(self, event):
        self._timer.stop()
        super().hideEvent(event)

    def _tick(self):
        line_y = self._line_y()
        self.update(0, 0, self.width(), int(line_y) + 4)

    # ---------------------------------------------------------- 几何与主题

    def _divider_rect(self) -> QRectF:
        top_left = self._divider.mapTo(self._host, QPoint(0, 0))
        return QRectF(top_left.x(), top_left.y(),
                      self._divider.width(), self._divider.height())

    def _line_y(self) -> float:
        d = self._divider_rect()
        return d.y() + d.height() / 2.0

    def _is_dark(self) -> bool:
        window = self.window()
        palette = window.palette() if window is not None else QApplication.palette()
        bg = palette.color(QPalette.Window)
        return (bg.red() * 0.299 + bg.green() * 0.587 + bg.blue() * 0.114) < 128

    # ---------------------------------------------------------- 绘制

    def paintEvent(self, _event):
        d = self._divider_rect()
        if d.width() <= 0:
            return
        ground = d.y() + d.height() / 2.0
        dark = self._is_dark()

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        if dark:
            self._paint_moon(p, self.width() - 42.0, 28.0, 11.0)
        self._paint_rabbit(p, d.right() - self.RABBIT_RIGHT, ground)
        p.end()

    def _paint_moon(self, p: QPainter, cx: float, cy: float, radius: float):
        """深色模式下的一轮圆月：暖白光晕 + 略带层次的满月。"""
        glow = QRadialGradient(QPointF(cx, cy), radius * 2.4)
        glow.setColorAt(0.0, QColor(242, 227, 182, 52))
        glow.setColorAt(0.55, QColor(242, 227, 182, 20))
        glow.setColorAt(1.0, QColor(242, 227, 182, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QPointF(cx, cy), radius * 2.4, radius * 2.4)

        moon = QRadialGradient(QPointF(cx - radius * 0.3, cy - radius * 0.3),
                               radius * 1.15)
        moon.setColorAt(0.0, QColor('#fdf5d8'))
        moon.setColorAt(0.65, self.MOON)
        moon.setColorAt(1.0, QColor('#e3cf9a'))
        p.setBrush(moon)
        p.drawEllipse(QPointF(cx, cy), radius, radius)

    def _paint_rabbit(self, p: QPainter, cx: float, ground: float):
        seconds = self._clock.elapsed() / 1000.0
        phase = 2 * math.pi * seconds / self.PERIOD

        breathe = 1.0 + 0.02 * math.sin(phase)
        head_bob = 0.5 * math.sin(phase + 0.4)
        ear_sway = 4.0 * math.sin(2 * math.pi * seconds / 2.6)

        p.save()
        p.translate(cx, ground)
        p.scale(1.1, 1.1)

        # 落地的淡影
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 26 if not self._is_dark() else 60))
        p.drawEllipse(QPointF(0, -1.5), 8.5, 1.8)

        # 尾巴
        p.setBrush(self.FUR)
        p.setPen(QPen(self.FUR_EDGE, 0.8))
        p.drawEllipse(QPointF(7.0, -5.8), 2.2, 2.2)

        # 身体：下沿抬到脚背之上，避免肚子压住脚
        body_bottom = -1.8
        body = QRectF(-8.0, body_bottom - 14.5 * breathe,
                      16.0, 14.5 * breathe)
        p.drawEllipse(body)

        # 后脚与前爪：从身体下沿探出，踩在线上
        p.drawEllipse(QPointF(3.2, -1.5), 3.4, 1.5)
        p.drawEllipse(QPointF(-3.4, -1.6), 2.8, 1.4)

        # 头
        head_y = -18.4 + head_bob
        p.drawEllipse(QPointF(-5.0, head_y), 5.6, 5.4)

        # 耳朵：绕耳根旋转，左右相位略不同
        self._paint_ear(p, -7.4, head_y - 4.2, -12 + ear_sway)
        self._paint_ear(p, -3.0, head_y - 4.8, 6 + ear_sway * 0.7)

        # 眼睛与鼻子
        p.setPen(Qt.NoPen)
        p.setBrush(self.EYE)
        p.drawEllipse(QPointF(-7.4, head_y - 0.5), 0.95, 0.95)
        p.setBrush(self.EAR_INNER)
        p.drawEllipse(QPointF(-9.9, head_y + 1.3), 0.9, 0.75)

        p.restore()

    def _paint_ear(self, p: QPainter, root_x: float, root_y: float,
                   angle: float):
        p.save()
        p.translate(root_x, root_y)
        p.rotate(angle)
        p.setBrush(self.FUR)
        p.setPen(QPen(self.FUR_EDGE, 0.8))
        p.drawEllipse(QPointF(0, -6.2), 2.3, 6.4)
        p.setBrush(self.EAR_INNER)
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(0, -5.8), 1.1, 4.2)
        p.restore()


# ---------------------------------------------------------------- 端午


class DragonBoatZongzi(HangingOrnament):
    """吊在右上角的粽子：圆角三角粽身、明暗两片叶面、腰上一道捆绳。"""

    WIDTH, HEIGHT = 52, 72
    RIGHT_INSET = 30
    PERIOD = 2.8
    ANGLE = 2.6

    ROPE = QColor('#8f6c37')
    HULL_LIGHT = QColor('#8bbb70')
    HULL_DARK = QColor('#4e7c45')
    RIDGE = QColor('#3f6638')
    STRING = QColor('#d9b06a')

    def paint_ornament(self, p: QPainter):
        # 吊绳
        p.setPen(QPen(self.ROPE, 1.2))
        p.drawLine(QPointF(0, 1), QPointF(0, 14))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(0, 2.0), 1.8, 1.8)

        # 粽身：上尖下宽的圆角三角
        body = QPainterPath()
        body.moveTo(0, 14)
        body.lineTo(14.5, 41.5)
        body.quadTo(17.0, 46.0, 12.0, 46.5)
        body.lineTo(-12.0, 46.5)
        body.quadTo(-17.0, 46.0, -14.5, 41.5)
        body.closeSubpath()

        hull = QLinearGradient(-17, 30, 17, 30)
        hull.setColorAt(0.0, self.HULL_LIGHT)
        hull.setColorAt(0.55, QColor('#6fa15c'))
        hull.setColorAt(1.0, self.HULL_DARK)
        p.setPen(QPen(self.RIDGE, 0.9))
        p.setBrush(hull)
        p.drawPath(body)

        # 正面棱线
        p.setPen(QPen(self.RIDGE, 0.8))
        p.drawLine(QPointF(0, 14.5), QPointF(0, 46.0))

        # 腰上的捆绳：微弯，左侧略低
        p.setPen(QPen(self.STRING, 1.1, Qt.SolidLine, Qt.RoundCap))
        string = QPainterPath()
        string.moveTo(-15.0, 36.5)
        string.quadTo(0, 33.2, 15.2, 35.6)
        p.drawPath(string)

        # 绳结与两段绳头
        p.setPen(Qt.NoPen)
        p.setBrush(self.STRING)
        p.drawEllipse(QPointF(2.0, 34.4), 1.7, 1.7)
        p.setPen(QPen(self.STRING, 0.9, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(2.2, 35.6), QPointF(4.2, 40.6))
        p.drawLine(QPointF(1.6, 35.7), QPointF(-0.4, 40.8))


class DragonBoatScene(QWidget):
    """端午场景：分隔线左侧停着一条小龙舟，分隔线当作水面。

    桨只画到水面，水下不留线条——否则那几条斜线看起来像船桨的倒影。
    """

    POSITION = 0.24        # 船心在分隔线上的位置（0~1）
    PERIOD = 2.8

    HULL = QColor('#b8322a')
    HULL_DARK = QColor('#8e241b')
    TRIM = QColor('#d9a94e')
    HEAD = QColor('#d9a94e')
    HEAD_EDGE = QColor('#b8862f')
    OAR = QColor('#7a5a2e')
    FOAM = QColor(178, 200, 214, 170)

    def __init__(self, host: QWidget, divider: QWidget):
        super().__init__(host)
        self._host = host
        self._divider = divider
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setGeometry(host.rect())
        self._clock = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)

    # ---------------------------------------------------------- 生命周期

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setGeometry(self._host.rect())

    def showEvent(self, event):
        super().showEvent(event)
        self._clock.start()
        self._timer.start()

    def hideEvent(self, event):
        self._timer.stop()
        super().hideEvent(event)

    def _tick(self):
        line_y = self._line_y()
        self.update(0, 0, self.width(), int(line_y) + 4)

    # ---------------------------------------------------------- 几何

    def _divider_rect(self) -> QRectF:
        top_left = self.mapFromGlobal(self._divider.mapToGlobal(QPoint(0, 0)))
        return QRectF(top_left.x(), top_left.y(),
                      self._divider.width(), self._divider.height())

    def _line_y(self) -> float:
        d = self._divider_rect()
        return d.y() + d.height() / 2.0

    # ---------------------------------------------------------- 绘制

    def paintEvent(self, _event):
        d = self._divider_rect()
        if d.width() <= 0:
            return
        seconds = self._clock.elapsed() / 1000.0
        phase = 2 * math.pi * seconds / self.PERIOD

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.translate(d.x() + d.width() * self.POSITION,
                    d.y() + d.height() / 2.0)
        p.translate(0, 0.5 * math.sin(phase))
        p.rotate(1.4 * math.sin(phase + 0.9))

        self._paint_hull(p)
        self._paint_oars(p, seconds)
        self._paint_head(p)
        self._paint_tail(p)
        self._paint_foam(p)
        p.end()

    def _paint_hull(self, p: QPainter):
        hull = QPainterPath()
        hull.moveTo(-26.0, -5.0)
        hull.cubicTo(-16.0, 3.6, 16.0, 3.6, 26.0, -6.0)
        hull.cubicTo(14.0, -2.2, -14.0, -2.2, -26.0, -5.0)
        hull.closeSubpath()

        p.setPen(QPen(self.HULL_DARK, 0.8))
        p.setBrush(self.HULL)
        p.drawPath(hull)

        trim = QPainterPath()
        trim.moveTo(-26.0, -5.0)
        trim.cubicTo(-14.0, -2.2, 14.0, -2.2, 26.0, -6.0)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(self.TRIM, 1.0))
        p.drawPath(trim)

    def _paint_oars(self, p: QPainter, seconds: float):
        """三支桨只画到水面为止，水下不留任何线条。"""
        p.save()
        p.setClipRect(QRectF(-40.0, -20.0, 80.0, 20.0))
        p.setPen(QPen(self.OAR, 1.2, Qt.SolidLine, Qt.RoundCap))
        for i, x in enumerate((-8.0, 0.0, 8.0)):
            angle = 20.0 + 8.0 * math.sin(2 * math.pi * seconds / 1.7 - i * 0.8)
            p.save()
            p.translate(x, -11.0)
            p.rotate(angle)
            p.drawLine(QPointF(0, 0), QPointF(0, 11.0))
            p.restore()
        p.restore()

    def _paint_head(self, p: QPainter):
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(self.HEAD, 1.8, Qt.SolidLine, Qt.RoundCap))
        neck = QPainterPath()
        neck.moveTo(23.0, -5.5)
        neck.quadTo(28.6, -7.6, 28.2, -10.4)
        p.drawPath(neck)

        head = QPainterPath()
        head.moveTo(26.8, -12.6)
        head.lineTo(33.2, -11.2)
        head.lineTo(31.4, -8.0)
        head.lineTo(26.4, -8.8)
        head.closeSubpath()
        p.setPen(QPen(self.HEAD_EDGE, 0.8))
        p.setBrush(self.HEAD)
        p.drawPath(head)

        p.setPen(QPen(self.HEAD_EDGE, 1.0, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(28.2, -12.8), QPointF(25.8, -16.2))
        p.drawLine(QPointF(29.6, -12.6), QPointF(28.2, -15.6))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#3b2a1a'))
        p.drawEllipse(QPointF(30.6, -10.6), 0.9, 0.9)

    def _paint_tail(self, p: QPainter):
        tail = QPainterPath()
        tail.moveTo(-26.0, -4.6)
        tail.quadTo(-30.5, -7.0, -31.5, -11.0)
        tail.quadTo(-28.0, -9.0, -24.6, -5.6)
        tail.closeSubpath()
        p.setPen(QPen(self.TRIM, 0.9))
        p.setBrush(self.HULL)
        p.drawPath(tail)

    def _paint_foam(self, p: QPainter):
        p.setPen(QPen(self.FOAM, 1.0, Qt.SolidLine, Qt.RoundCap))
        for x0, x1 in ((-25.0, -18.0), (15.0, 22.0)):
            p.drawLine(QPointF(x0, 1.8), QPointF(x1, 1.8))


class DragonBoatDecor(QWidget):
    """端午的整体装饰：龙舟场景铺满，粽子单独吊在右上角。

    两个元素各自维护计时器，这里只负责铺满宿主并在尺寸变化时重新摆放。
    """

    def __init__(self, host: QWidget, divider: QWidget):
        super().__init__(host)
        self._host = host
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setGeometry(host.rect())
        self._boat = DragonBoatScene(self, divider)
        self._zongzi = DragonBoatZongzi(self)
        place_ornament(self._zongzi, self)
        self._zongzi.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setGeometry(self._host.rect())
        place_ornament(self._zongzi, self)


# ---------------------------------------------------------------- 万圣节


class HalloweenPumpkinScene(QWidget):
    """万圣节场景：分隔线右侧摆一只南瓜灯，刻口里透出会闪的火光。

    南瓜本身不动，全部的"活"都在光上：光晕和刻口的亮度用几个互不整除的
    频率叠加，闪得不规律但幅度很小。
    """

    POSITION = 0.86

    BODY = QColor('#e8842c')
    BODY_DARK = QColor('#c4651c')
    RIB = QColor('#b85a17')
    STEM = QColor('#5c7a3a')
    CUT = QColor('#3a1c07')

    def __init__(self, host: QWidget, divider: QWidget):
        super().__init__(host)
        self._host = host
        self._divider = divider
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setGeometry(host.rect())
        self._clock = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)

    # ---------------------------------------------------------- 生命周期

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setGeometry(self._host.rect())

    def showEvent(self, event):
        super().showEvent(event)
        self._clock.start()
        self._timer.start()

    def hideEvent(self, event):
        self._timer.stop()
        super().hideEvent(event)

    def _tick(self):
        line_y = self._line_y()
        self.update(0, 0, self.width(), int(line_y) + 4)

    # ---------------------------------------------------------- 几何

    def _divider_rect(self) -> QRectF:
        top_left = self._divider.mapTo(self._host, QPoint(0, 0))
        return QRectF(top_left.x(), top_left.y(),
                      self._divider.width(), self._divider.height())

    def _line_y(self) -> float:
        d = self._divider_rect()
        return d.y() + d.height() / 2.0

    # ---------------------------------------------------------- 绘制

    def paintEvent(self, _event):
        d = self._divider_rect()
        if d.width() <= 0:
            return
        seconds = self._clock.elapsed() / 1000.0
        flicker = (0.78
                   + 0.14 * math.sin(6.3 * seconds)
                   + 0.08 * math.sin(11.7 * seconds + 1.3))

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.translate(d.x() + d.width() * self.POSITION,
                    d.y() + d.height() / 2.0)
        p.scale(1.3, 1.3)

        self._paint_glow(p, flicker)
        self._paint_pumpkin(p)
        self._paint_face(p, flicker)
        p.end()

    def _paint_glow(self, p: QPainter, flicker: float):
        alpha = int(56 * flicker)
        glow = QRadialGradient(QPointF(0, -9), 30)
        glow.setColorAt(0.0, QColor(255, 150, 46, alpha))
        glow.setColorAt(0.55, QColor(255, 150, 46, alpha // 3))
        glow.setColorAt(1.0, QColor(255, 150, 46, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QPointF(0, -9), 30, 30)

    def _paint_pumpkin(self, p: QPainter):
        p.setPen(QPen(self.BODY_DARK, 0.8))
        p.setBrush(self.BODY)
        p.drawEllipse(QPointF(0, -9), 11.0, 9.3)
        p.drawEllipse(QPointF(-5.5, -9), 8.0, 8.6)
        p.drawEllipse(QPointF(5.5, -9), 8.0, 8.6)

        # 纵向棱线
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(self.RIB, 0.9))
        for offset in (-4.6, 0.0, 4.6):
            rib = QPainterPath()
            rib.moveTo(offset * 0.45, -17.6)
            rib.cubicTo(offset - 0.6, -13.0, offset - 0.6, -4.6,
                        offset * 1.35, -0.6)
            p.drawPath(rib)

        # 瓜蒂
        p.setPen(QPen(QColor('#4a632e'), 0.8))
        p.setBrush(self.STEM)
        stem = QPainterPath()
        stem.moveTo(-1.6, -17.6)
        stem.quadTo(-1.8, -21.4, 1.4, -21.8)
        stem.quadTo(2.0, -19.6, 1.5, -17.4)
        stem.closeSubpath()
        p.drawPath(stem)

    def _paint_face(self, p: QPainter, flicker: float):
        p.setPen(Qt.NoPen)
        p.setBrush(self.CUT)
        eyes = []
        for cx in (-4.4, 4.4):
            eye = QPainterPath()
            eye.moveTo(cx - 2.4, -13.2)
            eye.lineTo(cx + 2.4, -13.2)
            eye.lineTo(cx, -9.6)
            eye.closeSubpath()
            eyes.append(eye)
            p.drawPath(eye)
        # 锯齿嘴
        mouth = QPainterPath()
        mouth.moveTo(-5.2, -6.2)
        mouth.lineTo(-2.6, -8.0)
        mouth.lineTo(0.0, -6.0)
        mouth.lineTo(2.6, -8.0)
        mouth.lineTo(5.2, -6.2)
        mouth.lineTo(3.2, -3.8)
        mouth.lineTo(-3.2, -3.8)
        mouth.closeSubpath()
        p.drawPath(mouth)

        # 刻口内的火光
        p.setBrush(QColor(255, 196, 92, int(210 * flicker)))
        for eye in eyes:
            p.drawPath(eye)
        p.drawPath(mouth)


# ---------------------------------------------------------------- 注册与挂载


@dataclass(frozen=True)
class Festival:
    """一个节日装饰：生效区间 + 控件工厂。

    full_size 为 True 时控件铺满宿主（场景式，如圣诞），否则按 RIGHT_INSET
    挂在宿主右上角（挂件式，如灯笼）。
    """

    key: str
    name: str
    ornament: Callable[[QWidget], Optional[QWidget]]
    regions: tuple[str, ...] = ('china',)   # 归属地区，用于偏好过滤
    full_size: bool = False


# 日期一律来自远程 festival.json，本地不保留任何日期、也不做兜底：拉取失败
# 或当年未发布时就不显示装饰。这里只登记"有哪些装修"。
SPRING = Festival(
    key='spring',
    name='春节',
    ornament=FestivalLantern,
)


def _build_christmas(host: QWidget) -> Optional[QWidget]:
    """圣诞场景依赖主界面的分隔线，找不到就不显示。"""
    divider = host.findChild(QWidget, 'festival_divider')
    return ChristmasScene(host, divider) if divider is not None else None


CHRISTMAS = Festival(
    key='christmas',
    name='圣诞',
    ornament=_build_christmas,
    regions=('united states',),
    full_size=True,
)


def _build_mid_autumn(host: QWidget) -> Optional[QWidget]:
    """中秋场景同样以分隔线为锚点，找不到就不显示。"""
    divider = host.findChild(QWidget, 'festival_divider')
    return MidAutumnScene(host, divider) if divider is not None else None


MID_AUTUMN = Festival(
    key='mid_autumn',
    name='中秋',
    ornament=_build_mid_autumn,
    full_size=True,
)


def _build_dragon_boat(host: QWidget) -> Optional[QWidget]:
    """端午需要分隔线同时承载龙舟，找不到就不显示。"""
    divider = host.findChild(QWidget, 'festival_divider')
    return DragonBoatDecor(host, divider) if divider is not None else None


DRAGON_BOAT = Festival(
    key='dragon_boat',
    name='端午',
    ornament=_build_dragon_boat,
    full_size=True,
)


def _build_halloween(host: QWidget) -> Optional[QWidget]:
    """南瓜灯坐在分隔线上，找不到就不显示。"""
    divider = host.findChild(QWidget, 'festival_divider')
    return HalloweenPumpkinScene(host, divider) if divider is not None else None


HALLOWEEN = Festival(
    key='halloween',
    name='万圣节',
    ornament=_build_halloween,
    regions=('united states',),
    full_size=True,
)

FESTIVALS = {festival.key: festival
             for festival in (SPRING, MID_AUTUMN, DRAGON_BOAT,
                              HALLOWEEN, CHRISTMAS)}

# 本机调试用：LANSYNCBOX_FESTIVAL=spring 强制显示，=off 强制关闭，未设置按日期
ENV_KEY = 'LANSYNCBOX_FESTIVAL'


def active_festival(today: Optional[date] = None,
                    schedule: Optional[dict] = None,
                    preference: Optional[str] = None,
                    language: Optional[str] = None) -> Optional[str]:
    """返回今天应显示的节日 key；没有可用日期或不在区间内返回 None。

    日期全部来自远程表（schedule 缺省时读本地缓存）；地区偏好过滤后若有多个
    节日重叠，优先语言对应的地区（中文→中国，其余→美国），同地区再按注册顺序。
    """
    override = os.environ.get(ENV_KEY, '').strip().lower()
    if override:
        if override == 'off':
            return None
        return override if override in FESTIVALS else None

    day = today or date.today()
    if schedule is None:
        from utils.festival_schedule import get_schedule
        schedule = get_schedule()
    if not schedule:
        return None

    preference = (preference if preference is not None
                  else UserConfig.get_festival_region())
    language = language if language is not None else I18n.get_language()
    lang_region = ('china' if str(language).lower().startswith('zh')
                   else 'united states')

    if preference == 'all':
        allowed = None
    elif preference in ('china', 'united states'):
        allowed = {preference}
    else:                       # auto：跟随界面语言
        allowed = {lang_region}

    best = None                 # (排序键, key)
    for order, festival in enumerate(FESTIVALS.values()):
        if allowed is not None and not (set(festival.regions) & allowed):
            continue
        spans = schedule.get(festival.key, ())
        if not any(start <= day <= end for start, end in spans):
            continue
        rank = 0 if lang_region in festival.regions else 1
        candidate = ((rank, order), festival.key)
        if best is None or candidate[0] < best[0]:
            best = candidate
    return best[1] if best else None


def place_ornament(ornament: QWidget, host: QWidget):
    """把挂件贴到 host 右上角（挂件不参与布局，由外部定位）。"""
    inset = getattr(ornament, 'RIGHT_INSET', 30)
    ornament.move(host.width() - inset - ornament.width(), 0)


class _KeepPlaced(QObject):
    """host 尺寸变化时重新定位；随控件一同销毁。"""

    def __init__(self, ornament: QWidget, full_size: bool = False):
        super().__init__(ornament)
        self._ornament = ornament
        self._full_size = full_size

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Resize and self._ornament.parent() is watched:
            if self._full_size:
                self._ornament.setGeometry(watched.rect())
            else:
                place_ornament(self._ornament, watched)
        return False


def attach_ornament(window, host: Optional[QWidget] = None,
                    key: Optional[str] = None) -> Optional[QWidget]:
    """把当前节日（或指定 key）的装饰挂到 host 上。

    挂件式贴在 host 右上角；场景式（full_size）铺满 host。

    Args:
        window: 宿主窗口，host 缺省时取 window.centralWidget()
        host: 装饰的父控件（一般传窗口中心部件）
        key: 强制指定节日 key，用于预览；默认按日期判断

    Returns:
        装饰控件；当前无节日、key 不存在或缺依赖时返回 None。
    """
    host = host if host is not None else window.centralWidget()
    if host is None:
        return None

    festival = FESTIVALS.get(key or active_festival() or '')
    if festival is None:
        return None

    ornament = festival.ornament(host)
    if ornament is None:
        return None
    if festival.full_size:
        ornament.setGeometry(host.rect())
    else:
        place_ornament(ornament, host)
    # 过滤器挂在 host 上，但引用由控件持有：控件销毁时一并回收
    ornament._keep_placed = _KeepPlaced(ornament, festival.full_size)
    host.installEventFilter(ornament._keep_placed)
    ornament.show()
    ornament.raise_()
    return ornament
