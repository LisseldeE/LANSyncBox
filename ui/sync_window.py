"""
同步窗口
Copyright (c) 2026 Lisselde_E <Lisselde.E@outlook.com>.
Licensed under the GNU General Public License v3.0.
"""
import threading
import os
import json
import uuid
import time
import sys
from collections import deque

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, 
    QLabel, QPushButton, QTextEdit, QFrame, QSplitter, QMessageBox,
    QTableWidget, QTableWidgetItem, QProgressBar, QHeaderView, QApplication,
    QGraphicsOpacityEffect, QCheckBox
)
from PySide6.QtCore import Qt, Signal, QEvent, QMetaObject, Q_ARG, Slot, QTimer, QPropertyAnimation, QEasingCurve, QSize, QVariantAnimation, QAbstractAnimation, QRect, QRectF, QPointF, QPoint
from PySide6.QtGui import (QColor, QIcon, QPixmap, QCursor, QPalette, QKeySequence,
                           QShortcut, QPainter, QPainterPath, QPen)
from PySide6.QtSvg import QSvgRenderer
from pathlib import Path

from i18n import I18n
from config import Config, UserConfig
from ui.file_list_widget import FileListWidget
from ui.chat_panel import ChatPanel, SendPanel
from ui.capsule_notification import _RoundedProgressBar
from ui.widgets import AnimatedButton, BUTTON_STYLES, ToggleSwitch, DeliverySettingsPanel
from ui.about_dialog import AboutDialog
from network.server import SyncServer
from network.client import SyncClient
from network.discovery import RoomResponder, MeshPeerDiscovery
from utils.transfer_queue import TransferQueue
from utils.nickname import nickname
from network.file_provider import FileProvider, pull_file


def _preload_mobile_modules():
    """后台预热手机访问依赖（只 import，不创建 Qt 对象）。

    先导入轻量的调用桥与浮层模块，再导入 qrcode / web.service（约 1 秒），
    这样首次点图标只需创建控件，首次开开关也不必再等导入。
    """
    try:
        import web.bridge             # noqa: F401
        import ui.mobile_access_card  # noqa: F401
    except Exception:
        pass
    try:
        import qrcode
        import qrcode.image.svg  # noqa: F401
        import web.service       # noqa: F401
    except Exception:
        pass


def _render_mode_swap_icon() -> QIcon:
    """渲染模式切换按钮的双向箭头线条图标（同轴双头 ↔，白色正常态 / 浅灰禁用态）。

    注册 16px / 32px 两种位图：1 倍屏取 16px、2 倍屏取 32px，避免降采样导致
    线条发虚；QIcon 同时注册 Normal / Disabled 两种模式，按钮禁用（等待连接端
    确认）时自动切换为灰色版本。
    """
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
           'stroke="%C%" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
           '<line x1="3.5" y1="12" x2="20.5" y2="12"/>'
           '<polyline points="16.5 8.3 20.5 12 16.5 15.7"/>'
           '<polyline points="7.5 8.3 3.5 12 7.5 15.7"/></svg>')
    icon = QIcon()
    for mode, color in ((QIcon.Normal, '#ffffff'), (QIcon.Disabled, '#ced4da')):
        for size in (16, 32):
            renderer = QSvgRenderer(bytearray(svg.replace('%C%', color).encode('utf-8')))
            pix = QPixmap(size, size)
            pix.fill(Qt.transparent)
            painter = QPainter(pix)
            renderer.render(painter)
            painter.end()
            icon.addPixmap(pix, mode)
    return icon


class ModeSegmentedControl(QWidget):
    """双档分段切换胶囊（通用）

    - 圆角长条胶囊，内含左右两个选项；
    - 激活选项带一个可左右滑动的焦点气泡（QVariantAnimation 驱动，280ms OutCubic）；
    - 切换中（等待对端确认）禁用点击并切换光标；
    - 点击某一侧发起切换，是否执行由使用方决定。
    - 默认档位为同步/收集模式；传 values/labels 可复用为只读/读写权限胶囊。
    """

    mode_switch_requested = Signal(str)  # 目标档位（值取自 values）

    _MARGIN = 3    # 气泡内边距
    _HEIGHT = 26   # 胶囊高度（紧凑精致）

    def __init__(self, values=("sync", "collect"), labels=None, parent=None):
        super().__init__(parent)
        self.setFixedHeight(self._HEIGHT)
        self.setAttribute(Qt.WA_Hover, True)
        self.setMouseTracking(True)   # 无需按键即可跟踪鼠标，用于半区悬浮反馈
        self.setCursor(Qt.PointingHandCursor)
        self._values = values                      # 左右档位值
        self._labels = labels or (
            I18n.tr('mode_switch_to_sync'),
            I18n.tr('mode_switch_to_collect'),
        )                                          # 左右档位文案
        self._value = values[0]        # 当前激活档位
        self._pos = 0.0                # 气泡位置：0.0=左档，1.0=右档
        self._switching = False        # 切换进行中（等待对端确认）
        self._hovered = False
        self._hover_side = -1          # 悬浮所在半区：0=左，1=右，-1=无
        self._anim = None

    def set_mode(self, mode: str, animate: bool = True):
        """设置激活档位，气泡（可选）动画滑向对应侧（兼容旧调用）"""
        self.set_value(mode, animate)

    def set_value(self, value: str, animate: bool = True):
        """设置激活档位，气泡（可选）动画滑向对应侧"""
        if value not in self._values:
            return
        self._value = value
        target = 0.0 if value == self._values[0] else 1.0
        if animate and abs(target - self._pos) > 1e-3:
            self._animate_to(target)
        else:
            self._stop_anim()
            self._pos = target
            self.update()

    def set_switching(self, switching: bool):
        """切换进行中：禁止点击并切换光标（不加置灰，避免点击时闪一下）"""
        if self._switching != switching:
            self._switching = switching
            self.setCursor(Qt.ForbiddenCursor if switching else Qt.PointingHandCursor)
            self.update()

    def mode(self) -> str:
        """返回当前激活档位（兼容旧调用）"""
        return self._value

    def value(self) -> str:
        return self._value

    def is_switching(self) -> bool:
        return self._switching

    # ---------- 气泡动画 ----------

    def _animate_to(self, target: float):
        self._stop_anim()
        anim = QVariantAnimation(self)
        anim.setDuration(280)
        anim.setStartValue(self._pos)
        anim.setEndValue(target)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.valueChanged.connect(lambda v: self._set_pos(float(v)))
        anim.finished.connect(self._on_anim_finished)
        self._anim = anim
        anim.start()

    def _set_pos(self, v: float):
        self._pos = v
        self.update()

    def _stop_anim(self):
        if self._anim is not None:
            self._anim.stop()
            self._anim.deleteLater()
            self._anim = None

    def _on_anim_finished(self):
        self._anim = None

    # ---------- 事件 ----------

    def enterEvent(self, event):
        self._hovered = True
        self._update_hover_side(event.position().x())
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self._hover_side = -1
        self.update()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event):
        self._update_hover_side(event.position().x())
        self.update()
        super().mouseMoveEvent(event)

    def _update_hover_side(self, x: float):
        """更新悬浮所在半区（0=左/同步，1=右/收集）"""
        side = 0 if x < self.width() / 2.0 else 1
        if side != self._hover_side:
            self._hover_side = side

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and not self._switching:
            x = event.position().x()
            target = self._values[1] if x >= self.width() / 2.0 else self._values[0]
            if target != self._value:
                self.mode_switch_requested.emit(target)
        super().mousePressEvent(event)

    def _is_dark(self) -> bool:
        """当前是否为深色模式（依据顶层窗口背景亮度判断，避免被自身透明背景污染）"""
        win = self.window()
        pal = win.palette() if win is not None and win is not self else QApplication.palette()
        bg = pal.color(QPalette.Window)
        return (bg.red() * 0.299 + bg.green() * 0.587 + bg.blue() * 0.114) < 128

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        dark = self._is_dark()

        w, h = self.width(), self.height()
        r = h / 2.0

        # 胶囊底板（中性玻璃，悬浮效果不作用在此处）
        bg = QColor(15, 23, 42, 24) if not dark else QColor(255, 255, 255, 26)
        painter.setPen(Qt.NoPen)
        painter.setBrush(bg)
        painter.drawRoundedRect(QRectF(0, 0, w, h), r, r)

        # 未选中半区的悬浮反馈：鼠标悬浮在未选中的选项上时，其下垫一层淡淡灰底
        active_i = 0 if self._value == self._values[0] else 1
        if (self._hovered and not self._switching
                and self._hover_side >= 0 and self._hover_side != active_i):
            m0 = self._MARGIN
            hx = self._hover_side * w / 2.0
            hover_rect = QRectF(hx + m0, m0, w / 2.0 - 2 * m0, h - 2 * m0)
            hcol = QColor(15, 23, 42, 32) if not dark else QColor(255, 255, 255, 30)
            painter.setBrush(hcol)
            painter.drawRoundedRect(hover_rect, (h - 2 * m0) / 2.0, (h - 2 * m0) / 2.0)

        # 焦点气泡（随 _pos 左右滑动）：淡灰色系（浅色/深色模式均偏灰，不突兀），
        # 均配深色文字保证对比度；悬浮激活侧仅轻微提亮气泡本身，不改变几何位置（避免跳动）
        m = self._MARGIN
        bw = (w - 2 * m) / 2.0
        bx = m + self._pos * bw
        bubble = QRectF(bx, m, bw, h - 2 * m)
        radius = (h - 2 * m) / 2.0
        # 浅色模式用纯白气泡 + 淡阴影/描边：浅灰轨道上边界清晰，不再与底板糊在一起
        bcol = QColor("#ffffff") if not dark else QColor("#eceef2")
        if (self._hovered and not self._switching
                and self._hover_side == active_i):
            bcol = QColor("#ffffff") if not dark else QColor("#f3f5f8")
        if not dark:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(15, 23, 42, 22))
            painter.drawRoundedRect(QRectF(bx, m + 1, bw, h - 2 * m), radius, radius)
            painter.setPen(QPen(QColor(15, 23, 42, 18), 1))
        else:
            painter.setPen(Qt.NoPen)
        painter.setBrush(bcol)
        painter.drawRoundedRect(bubble, radius, radius)

        # 两个选项文字：激活侧深色（气泡为白系，深浅模式均易读），未激活侧灰
        for i, label in enumerate(self._labels):
            if i == active_i:
                painter.setPen(QColor("#1f2328"))
            else:
                painter.setPen(QColor("#6b7280" if not dark else "#a0a0a0"))
            painter.drawText(QRectF(i * w / 2.0, 0, w / 2.0, h),
                             Qt.AlignCenter, label)


class PermSegmentedControl(ModeSegmentedControl):
    """只读/读写 权限分段切换胶囊

    复用模式切换胶囊组件：左右滑动焦点气泡、纯文案双档（只读/读写），
    去 ⇄ 图标保持极简；切换中（等待对端 ACK）禁用点击，由使用方决定是否执行。
    """

    perm_switch_requested = Signal(str)  # 目标权限 "ro"（只读） / "rw"（读写）

    def __init__(self, parent=None):
        super().__init__(
            values=("ro", "rw"),
            labels=(I18n.tr('perm_read_only'), I18n.tr('perm_read_write')),
            parent=parent,
        )
        self.mode_switch_requested.connect(self.perm_switch_requested)

    def set_perm(self, perm: str, animate: bool = True):
        """设置激活权限档位，气泡（可选）动画滑向对应侧"""
        self.set_value(perm, animate)

    def perm(self) -> str:
        return self.value()


class PermManageButton(QPushButton):
    """权限管理按钮（胶囊形纯文字，无图标、无悬浮提示）

    与左侧模式切换胶囊等宽同高（宽度由使用方统一设置），文字水平居中，
    与「同步/收集」双档胶囊形成等宽节奏，均衡协调；
    透明底 + hover 浅灰反馈，文字随深浅模式适配。
    """

    _HEIGHT = 26  # 与模式切换胶囊同高，顶部对齐不割裂

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(self._HEIGHT)
        self.setCursor(Qt.PointingHandCursor)
        self.setFlat(True)
        self._hovered = False
        self.setText(I18n.tr('perm_manage_btn'))
        self.setAttribute(Qt.WA_Hover, True)
        self.setStyleSheet("border: none; background: transparent;")

    def _is_dark(self) -> bool:
        win = self.window()
        pal = win.palette() if win is not None and win is not self else QApplication.palette()
        bg = pal.color(QPalette.Window)
        return (bg.red() * 0.299 + bg.green() * 0.587 + bg.blue() * 0.114) < 128

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        dark = self._is_dark()
        w, h = self.width(), self.height()
        r = h / 2.0

        # 常驻底板：与模式切换胶囊底板一致的玻璃色，保证按钮有明确底样式
        bg = QColor(0, 0, 0, 12) if not dark else QColor(255, 255, 255, 26)
        painter.setPen(Qt.NoPen)
        painter.setBrush(bg)
        painter.drawRoundedRect(QRectF(0, 0, w, h), r, r)

        # 悬浮反馈：在常驻底板上再叠一层更明显的底（不被底板淹没，干扰悬浮样式）
        if self._hovered:
            painter.setBrush(QColor(0, 0, 0, 26) if not dark else QColor(255, 255, 255, 42))
            painter.drawRoundedRect(QRectF(0, 0, w, h), r, r)

        # 文字水平居中，颜色随深浅模式适配
        painter.setPen(QColor("#a0a0a0" if dark else "#666"))
        painter.setFont(self.font())
        painter.drawText(QRectF(0, 0, w, h), Qt.AlignCenter, self.text())

        painter.end()


class RoomManageCard(QFrame):
    """房间管理卡片（主机端专用，两行布局）

    状态卡与日志卡之间的窄卡片：第一行短标题「房间管理」居左，
    第二行 模式切换胶囊靠左、权限管理按钮靠右，中间 stretch 弹性撑开
    （沿用原版切换卡片的贴边对齐方式），左右留白由 margins 统一对称；
    紧凑精致，不挤占下方日志区。
    """

    _BTN_W = 120  # 模式切换胶囊与权限按钮等宽（略长于胶囊收敛宽度，视觉均衡）

    mode_switch_requested = Signal(str)   # 模式切换目标 "sync" / "collect"
    perm_manage_clicked = Signal()        # 点击权限管理按钮（弹出权限管理面板）

    def __init__(self, mode: str = "sync", parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.StyledPanel)  # 底板与其余卡片一致
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(5)

        # 第一行：短标题（居左，随深浅模式适配）
        self._title = QLabel(I18n.tr('room_manage_title'))
        self._title.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        layout.addWidget(self._title)

        # 第二行：seg 靠左、perm 靠右（原版右对齐方式），中间 stretch 弹性
        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 0, 0, 0)
        btn_row.setSpacing(8)
        self.seg = ModeSegmentedControl()
        self.seg.setFixedWidth(self._BTN_W)
        self.seg.mode_switch_requested.connect(self.mode_switch_requested)
        btn_row.addWidget(self.seg)

        btn_row.addStretch()

        self.perm_btn = PermManageButton()
        self.perm_btn.setFixedWidth(self._BTN_W)  # 与胶囊等宽，大小一致
        self.perm_btn.clicked.connect(self.perm_manage_clicked)
        btn_row.addWidget(self.perm_btn)
        layout.addLayout(btn_row)

        self._refresh_title_color()
        self.seg.set_mode(mode, animate=False)

    def _refresh_title_color(self):
        """标题颜色随深浅主题切换（浅色 #666，深色 #a0a0a0）"""
        dark = self.seg._is_dark()
        self._title.setStyleSheet(
            f"color: {'#a0a0a0' if dark else '#666'}; font-size: 11px;"
        )

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.PaletteChange:
            self._refresh_title_color()

    def set_mode(self, mode: str, animate: bool = True):
        self.seg.set_mode(mode, animate)

    def set_switching(self, switching: bool):
        self.seg.set_switching(switching)

    def mode(self) -> str:
        return self.seg.mode()


class DeliveryPopup(QFrame):
    """同步界面底部「投递设置」胶囊浮层

    弹出方式：窗口按完整尺寸一次性呈现，卡片固定在窗口内，展开时从下方
    12px 处淡入并平滑上移就位。全程不做窗口裁切、不改宽度，内容不会重排
    或出现跳动。
    - 打开：淡入 + 上移 12px；
    - 收起：淡出 + 下移 12px 后隐藏；
    - 不抢焦点（WA_ShowWithoutActivating），避免主同步窗口失活导致边缘
      阴影闪烁；
    - 展开/收起期间挂应用级事件过滤器处理点外、Esc 与应用失活。
    内容复用 DeliverySettingsPanel（与设置对话框「投递」页同一份配置）。
    """

    _ANIM_MS = 180
    _RISE = 12
    _FULL_W = 320

    def __init__(self, parent=None):
        # 禁用系统投影：Windows 原生投影按矩形窗口边界绘制，会在四角圆角外侧
        # 留下灰色/白色残边；改用卡片自身的 1px 边框承担层次区分
        super().__init__(parent, Qt.Tool | Qt.FramelessWindowHint
                         | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        # 不抢焦点：浮窗若激活自己，会让主同步窗口失活、边缘阴影随之闪烁
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedWidth(self._FULL_W)

        # 卡片不由布局托管：动画只改窗口 geometry，卡片始终保持完整尺寸，
        # 由窗口边界自然裁切，内容不会因尺寸变化而重排
        self._card = QFrame(self)
        self._card.setObjectName("deliveryCard")
        self._card.setStyleSheet(
            "QFrame#deliveryCard { background: palette(window);"
            " border: 1px solid palette(mid); border-radius: 10px; }"
        )

        lay = QVBoxLayout(self._card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)
        title = QLabel(I18n.tr('delivery_settings'))
        title.setStyleSheet(
            f"font-size: 11px; color: "
            f"{'#a0a0a0' if self._is_dark() else '#868e96'};"
        )
        lay.addWidget(title)
        self.panel = DeliverySettingsPanel(self._card)
        lay.addWidget(self.panel)

        self._hidden_ts = 0.0
        self._full_h = 1
        self._anchor_x = 0
        self._bottom = 0
        self._closing = False
        self._anim = None
        self._fade = None
        self._outside_filter = False

    # ---------- 展开/收起 ----------

    def prepare(self) -> int:
        """刷新配置并测量完整高度，返回目标高度"""
        self.panel.refresh()
        lay = self._card.layout()
        if lay is not None:
            lay.activate()
        self._full_h = max(1, self._card.sizeHint().height())
        # 卡片尺寸固定并贴在窗口左上角：窗口整体位移/淡入，内容不重排
        self._card.setGeometry(0, 0, self._FULL_W, self._full_h)
        return self._full_h

    def open_animated(self, x: int, bottom: int):
        """淡入并向上轻移就位：x 为左边缘，bottom 为底边 y

        窗口始终为完整尺寸，卡片固定不动；只对窗口整体做 12px 上移与
        透明度渐入，不裁切、不缩放，文字不发生任何重排或跳动。
        """
        self._closing = False
        self._anchor_x = x
        self._bottom = bottom
        end = QRect(x, bottom - self._full_h, self._FULL_W, self._full_h)
        start = end.translated(0, self._RISE)
        self._card.setGeometry(0, 0, self._FULL_W, self._full_h)
        self.setGeometry(start)
        self.setWindowOpacity(0.0)
        self.show()
        # 不调用 activateWindow/setFocus：焦点保留在主窗口，避免边缘阴影闪烁；
        # 点外、Esc、切换应用由应用级事件过滤器处理
        self._install_outside_filter()
        self._animate(start, end, 0.0, 1.0)

    def close_animated(self):
        """淡出并下移后隐藏"""
        if not self.isVisible() or self._closing:
            return
        self._closing = True
        end = QRect(self._anchor_x, self._bottom - self._full_h,
                    self._FULL_W, self._full_h)
        start = end.translated(0, self._RISE)
        self._animate(self.geometry(), start, self.windowOpacity(), 0.0,
                      on_end=self._after_collapse)

    def _animate(self, rect_from: QRect, rect_to: QRect,
                 opacity_from: float, opacity_to: float, on_end=None):
        self._stop_anim()
        geo = QPropertyAnimation(self, b"geometry", self)
        geo.setDuration(self._ANIM_MS)
        geo.setEasingCurve(QEasingCurve.OutCubic)
        geo.setStartValue(rect_from)
        geo.setEndValue(rect_to)
        fade = QPropertyAnimation(self, b"windowOpacity", self)
        fade.setDuration(self._ANIM_MS)
        fade.setEasingCurve(QEasingCurve.OutCubic)
        fade.setStartValue(float(opacity_from))
        fade.setEndValue(float(opacity_to))
        fade.finished.connect(self._on_anim_finished)
        if on_end is not None:
            fade.finished.connect(on_end)
        self._anim = geo
        self._fade = fade
        geo.start(QPropertyAnimation.DeleteWhenStopped)
        fade.start(QPropertyAnimation.DeleteWhenStopped)

    def _stop_anim(self):
        for anim in (self._anim, self._fade):
            if anim is not None:
                anim.stop()
        self._anim = None
        self._fade = None

    def _on_anim_finished(self):
        self._anim = None
        self._fade = None

    def _after_collapse(self):
        self._closing = False
        self._remove_outside_filter()
        self.hide()

    # ---------- 点外/Esc 关闭 ----------

    def _install_outside_filter(self):
        if self._outside_filter:
            return
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)
            self._outside_filter = True

    def _remove_outside_filter(self):
        if not self._outside_filter:
            return
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        self._outside_filter = False

    def eventFilter(self, obj, event):
        if self.isVisible() and not self._closing:
            if event.type() == QEvent.MouseButtonPress:
                if isinstance(obj, QWidget):
                    pos = event.globalPosition().toPoint()
                    if not self.frameGeometry().contains(pos):
                        self.close_animated()
            elif event.type() == QEvent.KeyPress and event.key() == Qt.Key_Escape:
                self.close_animated()
                return True
            elif event.type() == QEvent.ApplicationDeactivate:
                # 浮窗不抢焦点，切到其它应用时由应用失活事件收起
                self.close_animated()
        return super().eventFilter(obj, event)

    def event(self, e):
        # 切到其它应用窗口时（应用级过滤器收不到外部点击）同样先收起
        if e.type() == QEvent.WindowDeactivate and self.isVisible() and not self._closing:
            self.close_animated()
        return super().event(e)

    def hideEvent(self, event):
        # 记录关闭时刻：收起动画结束或窗口被动隐藏后，点击胶囊的 clicked
        # 仍会补发一次，需短暂屏蔽以免刚关闭就重新展开
        self._hidden_ts = time.monotonic()
        self._stop_anim()
        self._closing = False
        self._remove_outside_filter()
        super().hideEvent(event)

    def just_hidden(self) -> bool:
        return time.monotonic() - self._hidden_ts < 0.25

    def _is_dark(self) -> bool:
        pal = QApplication.palette()
        bg = pal.color(QPalette.Window)
        return (bg.red() * 0.299 + bg.green() * 0.587 + bg.blue() * 0.114) < 128


class SyncWindow(QMainWindow):
    """同步窗口"""
    
    # 信号
    closed = Signal()
    # 远程文件拉取进度（工作线程发射，经排队连接回主线程更新进度条）
    # 字节数用 64 位整型（'qlonglong'）：>2GB 文件在 32 位 int 信号中溢出为 0，
    # 导致大文件进度在约 2GB 处中断/进度条消失
    tcp_progress = Signal(str, 'qlonglong', 'qlonglong')  # (session_key, received_bytes, total_bytes)
    # 会话内单个文件拉取结束（工作线程发射，供胶囊收尾进度/播放完成对钩）
    tcp_file_done = Signal(str, bool)     # (session_key, ok)
    # 会话内单个文件拉取失败（工作线程发射，供胶囊弹"远程文件不可用"错误提示）
    tcp_file_error = Signal(str, str, str)  # (session_key, 文件名, 错误消息)
    # 退出时清理缓存开关变化（供设置面板回填，保持两处状态一致）
    clean_cache_toggled = Signal(bool)

    # 共享剪贴板回环识别窗口（秒）：本端复制后窗口期内收到同指纹通知视为回声
    _OWN_COPY_WINDOW = 8.0

    def __init__(self, is_host: bool, room_code: str, password: str = "", host_address: str = "", host_port: int = None, existing_client=None, silent_align: bool = False, is_create: bool = False):
        super().__init__()
        self.is_host = is_host
        self.room_code = room_code
        self.password = password
        # 创建新房间：跳过建房时的编号探活，省掉固定等待
        self._is_create = bool(is_create)
        self.host_address = host_address
        self.host_port = host_port
        self._existing_client = existing_client  # 由 JoinRoomDialog 预验证成功的 client（可选，避免重复连接）

        
        # 获取房间文件夹
        self.room_folder = Config.get_room_folder(room_code)
        # 主机建房/回归：db 缺失但目录有残留 → 同样进入静默对齐（§8）
        if is_host and not silent_align:
            try:
                from sync.room_instance import room_db_path
                if not os.path.isfile(room_db_path(room_code)) \
                        and self.room_folder.exists() \
                        and any(self.room_folder.iterdir()):
                    silent_align = True
            except OSError:
                pass
        # 阶段 D：清缓存回归后保留旧文件进入 → 网络侧进入静默对齐
        self._silent_align = bool(silent_align)

        # 网络组件
        self.server = None
        self.client = None
        self.responder = None
        self._peer_discovery = None   # 运行期对端自发现（主机仅"介绍一次"，之后各端自发现）

        # 模式状态（"sync"同步 / "collect"收集；主机端=server.mode，连接端=client.mode）
        self._mode = "sync"
        self._mode_switching = False  # 模式切换进行中（等待连接端 ACK）
        self._perm_dialog = None      # 权限管理面板（懒创建，仅主机端）

        # 顶部拖拽放置区（快捷添加文件）：仅在房间连接就绪后创建
        self._drop_zone = None

        # 投递设置：房间就绪标志 + 底部胶囊浮层（懒创建）
        self._room_ready = False
        self._delivery_popup = None
        self._delivery_btn = None

        # 手机网页访问：主线程调用桥与浮层（懒创建）
        self.web_bridge = None
        self._mobile_card = None
        
        # 传输进度跟踪
        self._transfer_rows = {}  # 文件名 -> 行号映射
        self._sync_pull_rows = {}  # 自同步接收进度（相对路径） -> 行号映射
        self._cancelled_transfers = set()  # 已取消的文件名（忽略残留进度信号）
        
        # 传输队列管理器（限制同时传输5个文件）
        self.transfer_queue = TransferQueue(max_concurrent=5)
        # 队列彻底空闲时刷新总体同步状态：任务来源不止 UI 文件操作（主机转发、
        # 连接端上传也入同一队列），逐个入队点挂回调必漏；只在队列真正排空时
        # 回主线程刷新，保证「同步中」不会残留（收集模式靠此回到「已同步」）
        self.transfer_queue.set_idle_callback(self._request_sync_state_refresh)

        # 总体同步状态（文件列表操作栏胶囊）：在途的自同步发送/接收会话
        self._sync_active_sends = set()   # "session_id:name:conn_id"
        self._sync_active_recvs = set()   # 相对路径

        # 总体同步状态防抖：进入「同步中」立即切换，退出延迟回落，
        # 避免频繁收发时状态图标在两个状态间来回闪烁
        self._sync_state_shown = None      # 当前已提交给胶囊的状态
        self._sync_state_pending = None    # 等待延迟应用的退出状态
        self._sync_state_timer = QTimer(self)
        self._sync_state_timer.setSingleShot(True)
        self._sync_state_timer.setInterval(600)
        self._sync_state_timer.timeout.connect(self._flush_sync_state)

        # 局域网剪切板监控（房间连接成功后才使能；本端复制→上报主机分发）
        from utils.clipboard_monitor import ClipboardMonitor
        self._monitor = ClipboardMonitor(self)
        self._monitor.clipboard_committed.connect(self._on_local_clipboard_committed)
        # 文件/图片复制：复制端建会话并上报（交给本端 FileProvider 提供字节）
        self._monitor.file_copy.connect(self._on_local_file_copy)

        # 远程文件粘贴：Ctrl+V（仅当文本框获得焦点时不拦截）
        self._paste_shortcut = QShortcut(QKeySequence(Qt.CTRL | Qt.Key_V), self)
        self._paste_shortcut.activated.connect(self._paste_remote_files)

        # 智能全局粘贴劫持（Windows Ctrl+V / macOS Cmd+V）：同步窗口非激活且"可用远程文件"
        # 胶囊悬浮时注册系统级热键，条件不满足立即释放——不做常驻，不影响正常粘贴。
        self._global_hotkey = None
        try:
            from utils.global_hotkey import GlobalPasteHotkey
            self._global_hotkey = GlobalPasteHotkey()
            self._global_hotkey.activated = self._on_global_paste
            QApplication.instance().installNativeEventFilter(self._global_hotkey)
        except Exception:
            self._global_hotkey = None

        # 关闭确认标志（避免 on_disconnect 确认后 close() 再次弹窗）
        self._close_confirmed = False

        # 主机端连接端详情浮层（在线状态显示）
        self._status_popup = None
        self._status_popup_effect = None
        self._status_popup_anim = None
        self._status_fade_out = False
        self._status_popup_hovered = False
        self._status_close_timer = None
        # 浮层定时刷新：后台接收线程维护 server.clients 字典（含心跳在线/离线），
        # 前台 GUI 用此 1 秒定时器读取字典重绘，避免高连接数下每秒数十次信号触发重绘。
        self._status_popup_refresh_timer = None

        # 隐藏的日志记录（不在表格显示，但导出时包含）
        self._hidden_logs = []

        # 局域网剪切板-文件/图片分布式传输
        self._provider = None          # 本机 FileProvider（复制端目录服务）
        self.tcp_queue = TransferQueue(max_concurrent=1)  # 远程文件拉取队列（串行接收，排队在胶囊显示）
        self._remote_files = None      # 本端"可用远程文件"元信息（最新复制覆盖旧）
        self._clipboard_rows = {}      # session_key -> 剪贴板进度行信息
        self._tcp_received = {}        # session_key -> 该会话已累计接收字节（多文件进度累加）
        self._tcp_error_names = {}     # session_key -> 该会话首个"远程文件不可用"的文件名（供错误胶囊）
        self._tcp_error_msgs = {}      # session_key -> 该会话首个非"文件不可用"类错误消息（连接失败/中断）
        self._send_rows = {}           # "session_id:name" -> 本机发送进度行信息（复制端）
        self._chat_recv_rows = {}      # 私信接收进度行：log_key -> {row, total}（与投递接收同款淡蓝进度条）
        self._pending_transfers = []   # [(session_id, 首文件名, 总字节), ...]：传输中又收到新粘贴时排队，
                                       # 等当前会话完成后按序接管胶囊进度（避免进度被重置回 0%）
        self._cancelled_recv_sessions = set()  # 已取消的接收会话 id（其残留 tcp_file_done 不再参与结算）
        self._recv_dirs = {}           # session_id -> 目标保存目录（取消时清理残留缓存用）
        self._pending_confirm = None   # 冲突询问待确认上下文（见 _paste_remote_files/_on_paste_confirm）
        self._self_temp_images = []    # 本端复制图片时生成的临时 PNG（下次复制时清理）
        self._own_copy_fps = []        # 本端最近复制文件指纹 [(名字集合, 时间戳)]，识别共享剪贴板回环
        self.tcp_progress.connect(self._update_tcp_progress)

        # 远程文件可用提示胶囊（系统级顶部通告）：图片/文件投递的接收端提示
        from ui.capsule_notification import CapsuleNotification
        self._capsule = CapsuleNotification()
        self._capsule.paste_requested.connect(self._paste_remote_files)
        # Linux/macOS"接收"按钮（仅二者存在，Windows 信号不发）：选择保存位置后接收
        self._capsule.receive_requested.connect(self._on_receive_requested)
        # 传输胶囊"取消"按钮：取消当前投递（接收）任务
        self._capsule.cancel_requested.connect(self._on_cancel_recv)
        # 可用胶囊收起/超时 → 释放系统级 Ctrl+V 劫持
        self._capsule.available_hidden.connect(self._update_global_hotkey)
        self.tcp_file_done.connect(self._on_tcp_file_done)
        self.tcp_file_error.connect(self._on_tcp_file_error)
        # 粘贴冲突询问（目标目录已有同名文件）的用户决策："替换"覆盖 / "取消"跳过
        self._capsule.replace_confirmed.connect(self._on_paste_confirm)
        self._transfer_session = None  # 胶囊传输态当前显示的会话 id
        self._pull_remaining = 0       # 全局尚未完成的远程拉取数（排队计数用）

        self.init_ui()
        self.init_network()
        # 应用持久化的投递配置（房间就绪前监听保持关闭）
        self._apply_delivery_settings()
        # 后台预热手机访问模块（只做 import，不建控件/不导入到主线程），
        # 避免进房间时同步导入 fastapi/uvicorn 造成界面卡顿
        threading.Thread(target=_preload_mobile_modules, daemon=True).start()
    
    def init_ui(self):
        """初始化界面"""
        # 窗口设置
        self.setWindowTitle(I18n.tr('app_name'))
        self.setMinimumSize(600, 400)
        
        # 创建中心部件
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        
        # 主布局
        main_layout = QVBoxLayout(central_widget)
        main_layout.setSpacing(10)
        main_layout.setContentsMargins(10, 10, 10, 10)
        
        # 分隔器（左侧：信息+日志，右侧：文件列表）
        splitter = QSplitter(Qt.Horizontal)
        
        # 左侧面板
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        left_layout.setSpacing(10)
        left_layout.setContentsMargins(0, 0, 0, 0)
        
        # 左侧上方：信息显示
        info_frame = QFrame()
        info_frame.setFrameShape(QFrame.StyledPanel)
        info_layout = QVBoxLayout(info_frame)
        info_layout.setContentsMargins(10, 10, 10, 10)
        info_layout.setSpacing(8)
        
        # 身份标签（仅显示主机端/连接端；模式由下方切换卡片直观呈现）
        self.mode_label = QLabel()
        self.mode_label.setAlignment(Qt.AlignCenter)
        info_layout.addWidget(self.mode_label)
        self._update_mode_label()
        
        # 房间号（可点击复制）
        self.room_label = QLabel(I18n.tr('room_info', code=self.room_code))
        self.room_label.setAlignment(Qt.AlignCenter)
        self.room_label.setCursor(Qt.PointingHandCursor)
        self.room_label.setToolTip(I18n.tr('click_to_copy_room'))
        self.room_label.mousePressEvent = self._copy_room_code
        info_layout.addWidget(self.room_label)

        # IP地址显示（点击可复制）
        self.ip_label = QLabel(self._get_local_ip_display())
        self.ip_label.setAlignment(Qt.AlignCenter)
        self.ip_label.setCursor(Qt.PointingHandCursor)
        self.ip_label.setToolTip(I18n.tr('click_to_copy_ip'))
        self.ip_label.setStyleSheet("color: #666; font-size: 11px;")
        self.ip_label.mousePressEvent = self._copy_ip_address
        info_layout.addWidget(self.ip_label)

        # 状态标签（主机端显示"已就绪 | 在线: X"，连接端显示"在线/离线"）
        if self.is_host:
            self.status_label = QLabel(f'<span style="color: green;">{I18n.tr("status_ready")}</span> | {I18n.tr("online_count")}: 0')
        else:
            self.status_label = QLabel(f'<span style="color: green;">{I18n.tr("status_online")}</span>')
        self.status_label.setAlignment(Qt.AlignCenter)
        info_layout.addWidget(self.status_label)

        # 主机端：连接数标签安装事件过滤器，悬停时显示连接端详情浮层
        if self.is_host:
            self._status_popup = None
            self.status_label.setAttribute(Qt.WA_Hover, True)
            self.status_label.installEventFilter(self)
        
        # 断开连接按钮（独立全宽显示）
        disconnect_btn = AnimatedButton(I18n.tr('disconnect'))
        disconnect_btn.clicked.connect(self.on_disconnect)
        disconnect_btn.setStyleSheet(BUTTON_STYLES['danger'])
        info_layout.addWidget(disconnect_btn)

        left_layout.addWidget(info_frame)

        # 房间管理卡片（仅主机端，位于状态卡与日志卡之间：标题行 + 模式切换/权限管理按钮行）
        if self.is_host:
            self.room_card = RoomManageCard(self._mode)
            self.room_card.mode_switch_requested.connect(self.on_mode_switch_clicked)
            self.room_card.perm_manage_clicked.connect(self.on_perm_manage_clicked)
            left_layout.addWidget(self.room_card)

        # 左侧下方：同步记录表格（使用 stretch=1 自动扩展）
        log_frame = QFrame()
        log_frame.setFrameShape(QFrame.StyledPanel)
        log_layout = QVBoxLayout(log_frame)
        log_layout.setContentsMargins(10, 10, 10, 10)
        log_layout.setSpacing(5)

        # 日志标题和导出按钮（水平布局）
        log_header_layout = QHBoxLayout()
        log_header_layout.setSpacing(10)

        log_title = QLabel(I18n.tr('transfer_log'))
        log_title.setStyleSheet("font-weight: bold;")
        log_header_layout.addWidget(log_title)

        log_header_layout.addStretch()

        # 导出日志按钮
        export_btn = QPushButton(I18n.tr('export_log'))
        export_btn.setFlat(True)
        export_btn.setCursor(Qt.PointingHandCursor)
        export_btn.setStyleSheet("""
            QPushButton {
                font-size: 12px;
                color: #495057;
                border: none;
                padding: 0px;
                background: transparent;
            }
            QPushButton:hover {
                color: #228be6;
            }
        """)
        export_btn.clicked.connect(self._export_log)
        log_header_layout.addWidget(export_btn)

        log_layout.addLayout(log_header_layout)
        
        # 同步记录表格
        self.records_table = QTableWidget()
        self.records_table.setColumnCount(2)
        self.records_table.setHorizontalHeaderLabels([
            I18n.tr('log_action'),
            I18n.tr('log_info')
        ])
        
        # 设置表格样式
        header = self.records_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Fixed)
        header.setSectionResizeMode(1, QHeaderView.Stretch)

        self.records_table.setColumnWidth(0, 60)
        self.records_table.setColumnWidth(1, 400)  # 信息列宽度，确保进度文本不被截断
        
        self.records_table.setAlternatingRowColors(True)
        self.records_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.records_table.setSelectionMode(QTableWidget.NoSelection)  # 无选择模式
        self.records_table.setFocusPolicy(Qt.NoFocus)  # 无焦点策略
        self.records_table.verticalHeader().setVisible(False)
        self.records_table.setShowGrid(False)
        self.records_table.verticalHeader().setDefaultSectionSize(25)
        self.records_table.setStyleSheet("""
            QTableWidget {
                border: none;
                gridline-color: transparent;
            }
            QTableWidget::item {
                padding: 2px;
                border-bottom: 1px solid #e9ecef;
            }
            QTableWidget::item:selected {
                background: transparent;
            }
            QHeaderView::section {
                font-weight: bold;
                padding: 4px;
                border: none;
                border-bottom: 1px solid #dee2e6;
            }
        """)
        log_layout.addWidget(self.records_table)

        # 添加 log_frame 到左侧布局，使用 stretch=1 自动扩展
        left_layout.addWidget(log_frame, 1)

        splitter.addWidget(left_widget)
        
        # 右侧：文件列表
        self.file_list = FileListWidget(self.room_folder)
        # 连接文件操作信号
        self.file_list.file_added.connect(self.on_file_added)
        self.file_list.file_deleted.connect(self.on_file_deleted)
        self.file_list.file_renamed.connect(self.on_file_renamed)
        self.file_list.dir_created.connect(self.on_dir_created)
        # 顶栏手机图标：展开手机网页访问浮层
        self.file_list.mobile_access_requested.connect(self._toggle_mobile_access)
        # 设置取消传输回调（直接调用，避免 Qt 信号异步性问题）
        self.file_list.set_cancel_transfer_callback(self.on_cancel_transfer)
        splitter.addWidget(self.file_list)
        
        # 设置分隔器比例
        splitter.setSizes([280, 720])
        
        main_layout.addWidget(splitter)
        
        # 底部状态栏（行高减小）
        bottom_frame = QFrame()
        bottom_frame.setFixedHeight(28)
        bottom_layout = QHBoxLayout(bottom_frame)
        bottom_layout.setContentsMargins(10, 2, 10, 2)

        # 同步文件夹路径（前缀显示版本号.串号，竖线分隔、垂直居中）
        folder_widget = QWidget()
        folder_layout = QHBoxLayout(folder_widget)
        folder_layout.setContentsMargins(0, 0, 0, 0)
        folder_layout.setSpacing(6)

        serial_label = QLabel(Config.APP_VERSION_SERIAL)
        folder_layout.addWidget(serial_label, 0, Qt.AlignVCenter)

        # 竖线（用 VLine 绘制，固定高度保证垂直居中不越界）
        vline = QFrame()
        vline.setFrameShape(QFrame.VLine)
        vline.setFrameShadow(QFrame.Plain)
        vline.setFixedHeight(12)
        folder_layout.addWidget(vline, 0, Qt.AlignVCenter)

        path_label = QLabel(I18n.tr('sync_folder_path', path=str(self.room_folder)))
        path_label.setToolTip(str(self.room_folder))  # 长路径悬浮查看完整
        folder_layout.addWidget(path_label, 0, Qt.AlignVCenter)

        bottom_layout.addWidget(folder_widget)

        bottom_layout.addStretch()

        # 投递设置胶囊按钮（点击展开浮层；与设置对话框「投递」页共用配置）
        self._delivery_btn = QPushButton(I18n.tr('delivery_settings'))
        self._delivery_btn.setCursor(Qt.PointingHandCursor)
        self._delivery_btn.setFixedHeight(22)
        self._delivery_btn.setToolTip(I18n.tr('delivery_settings'))
        self._delivery_btn.setStyleSheet(
            "QPushButton { background: palette(alternate-base); color: palette(text);"
            " border: 1px solid palette(mid); border-radius: 11px;"
            " font-size: 11px; padding: 0 12px; }"
            "QPushButton:hover { background: palette(midlight); }"
        )
        self._delivery_btn.clicked.connect(self._toggle_delivery_popup)
        bottom_layout.addWidget(self._delivery_btn)
        bottom_layout.addSpacing(8)

        # 清理缓存文件开关
        clean_cache_label = QLabel(I18n.tr('clean_cache_label'))
        bottom_layout.addWidget(clean_cache_label)

        # 开关组件
        self.clean_cache_switch = ToggleSwitch()
        # 从配置加载开关状态
        clean_cache_enabled = UserConfig.get_clean_cache_enabled()
        self.clean_cache_switch.setChecked(clean_cache_enabled, animate=False)
        # 设置悬浮提示
        self.clean_cache_switch.setToolTip(I18n.tr('clean_cache_tooltip'))
        # 连接状态改变信号
        self.clean_cache_switch.stateChanged.connect(self._on_clean_cache_changed)
        bottom_layout.addWidget(self.clean_cache_switch)

        main_layout.addWidget(bottom_frame)

        # 私信浮层（悬浮于同步界面之上，不进入布局、不挤压底层内容）
        self.chat_panel = ChatPanel(self, parent=central_widget)
        # 多选发送窄栏（拖至同步列表右侧 1/3 松手 → 独立窄栏勾选接收端）
        self.send_panel = SendPanel(self, self.chat_panel, parent=central_widget)
        # 拖至同步列表右侧 1/3 松手 → 多选发送窄栏
        self.file_list.chat_files_dropped.connect(self.send_panel.open)
        # 拖拽悬停私信分区（右 1/3）→ 预展开私信手柄（仅视觉，不打开面板，拖离即收起）
        self.file_list.chat_zone_hover.connect(self.chat_panel.auto_expand_handle)
        self.chat_panel.relayout()
        self.send_panel.relayout()

    def resizeEvent(self, event):
        """窗口尺寸变化：同步重定位私信浮层、发送窄栏与手柄。"""
        super().resizeEvent(event)
        panel = getattr(self, 'chat_panel', None)
        if panel is not None:
            panel.relayout()
            # central widget 布局可能在本次 resize 后才落定，延迟再定位一次
            QTimer.singleShot(0, panel.relayout)
        send_panel = getattr(self, 'send_panel', None)
        if send_panel is not None:
            send_panel.relayout()
            QTimer.singleShot(0, send_panel.relayout)

    def init_network(self):
        """初始化网络"""
        if self.is_host:
            # 主机端：启动服务器和响应服务
            self.server = SyncServer(self.room_code, self.password,
                                     probe_instance=not self._is_create)
            self.server.silent_align = self._silent_align
            self.server.client_connected.connect(self.on_client_connected)
            self.server.client_disconnected.connect(self.on_client_disconnected)
            self.server.error_occurred.connect(self.on_network_error)
            self.server.file_receive_start.connect(self.on_file_receive_start)
            self.server.file_receive_progress.connect(self.on_file_receive_progress)
            self.server.file_received.connect(self.on_remote_file_received)
            self.server.file_receive_cancelled.connect(self.on_remote_file_cancelled)
            self.server.file_deleted.connect(self.on_remote_file_deleted)
            self.server.file_renamed.connect(self.on_remote_file_renamed)
            self.server.dir_created.connect(self.on_remote_dir_created)
            self.server.log_message.connect(self.add_log_from_network)
            # 主机端发送文件的进度信号
            self.server.file_send_progress.connect(self.on_file_send_progress)
            self.server.file_sent.connect(self.on_file_sent)
            # 主机端转发文件的进度信号（包含目标IP）
            self.server.file_forward_progress.connect(self.on_file_forward_progress)
            self.server.file_forward_sent.connect(self.on_file_forward_sent)
            # 主机端转发文件被取消（目标连接端取消接收 / 转发中断）
            self.server.file_forward_cancelled.connect(self.on_file_forward_cancelled)
            # 主机端接收剪切板内容（写主机自身系统剪贴板）
            self.server.clipboard_received.connect(self.on_server_clipboard_received)
            # 主机端收到文件会话通知（展示远程文件胶囊；文件字节不经主机）
            self.server.files_notify_received.connect(self.on_files_notify)
            # 主机端模式切换信号
            self.server.mode_switching.connect(self.on_server_mode_switching)
            self.server.mode_changed.connect(self.on_server_mode_changed)
            # 自同步链路（阶段 2）：端到端对比完成通知 + 拉取落盘刷新
            self.server.state_sync_done.connect(self.on_state_sync_done)
            self.server.file_state_added.connect(self.on_file_state_added)
            self.server.sync_pull_progress.connect(self._on_sync_pull_progress)
            self.server.sync_pull_done.connect(self._on_sync_pull_done)
            # 私信帧（端到端 mesh 直连）→ 私信面板
            self.server.chat_message.connect(self.chat_panel.on_chat_message)

            # 先启动房间响应服务（占用发现端口）：应答携带本端端点与已知对端清单，
            # 供探测端无需主机介绍即可直连本端（去中心化发现）
            self.responder = RoomResponder(
                self,
                endpoint_provider=self._local_endpoint,
                peers_provider=self._mesh_peer_list,
                has_password_provider=lambda: bool(self.password))
            if not self.responder.start(self.room_code):
                self._add_record("启动发现服务失败", "错误", "")
                return
            self._add_record(f"发现服务 端口: {self.responder.discovery_port}", "启动", "")

            # 然后启动服务器（避开已占用的发现端口）
            if self.server.start(exclude_port=self.responder.discovery_port):
                self._add_record(f"服务器 端口: {self.server.port}", "启动", "")
                # 更新发现服务的同步端口
                self.responder.port = self.server.port
                # 先创建顶部拖拽放置区：不依赖下方 provider/monitor 是否成功
                self._init_drop_zone()
                # 房间就绪：开启局域网剪切板分发 + 启动本端目录服务（复制端 serve 用）
                self._start_provider()
                self._room_ready = True
                self._apply_delivery_settings()
                # 房间就绪：启动对端自发现（周期广播 + 定向 TCP 查询）
                self._start_peer_discovery()
                # 房间就绪：mesh 已建，接私信上下线信号
                self._ensure_chat_wired()
            else:
                self._add_record("启动失败", "错误", "")
                self.responder.stop()
        else:
            # 客户端：连接到服务器
            if self._existing_client is not None:
                # 复用 JoinRoomDialog 预验证成功的 client（已建立连接并通过验证）
                self.client = self._existing_client
                self._existing_client = None
            else:
                # 自行创建并连接
                self.client = SyncClient(self.room_code, self.password)
            self.client.silent_align = self._silent_align
            self.client.connected.connect(self.on_connected)
            self.client.disconnected.connect(self.on_disconnected)
            self.client.error_occurred.connect(self.on_network_error)
            self.client.auth_failed.connect(self.on_auth_failed)
            self.client.file_receive_start.connect(self.on_file_receive_start)
            self.client.file_receive_progress.connect(self.on_file_receive_progress)
            self.client.file_received.connect(self.on_remote_file_received)
            self.client.file_receive_cancelled.connect(self.on_remote_file_cancelled)
            self.client.file_deleted.connect(self.on_remote_file_deleted)
            self.client.file_renamed.connect(self.on_remote_file_renamed)
            self.client.dir_created.connect(self.on_remote_dir_created)
            # 网状数据面启动失败：回投一条可见告警，避免"离线"被误读为对端不在线
            self.client.mesh_start_failed.connect(self._on_mesh_start_failed)
            self.client.log_message.connect(self.add_log_from_network)
            # 客户端发送文件的进度信号
            self.client.file_send_progress.connect(self.on_file_send_progress)
            self.client.file_sent.connect(self.on_file_sent)
            # 客户端文件列表接收信号
            self.client.file_list_received.connect(self.on_file_list_received)
            # 手动同步相关信号
            self.client.sync_requested.connect(self.on_sync_requested)
            self.client.sync_result.connect(self.on_sync_result)
            # 连接端接收剪切板内容（写本端系统剪贴板）
            self.client.clipboard_received.connect(self.on_client_clipboard_received)
            # 连接端收到主机转发的文件会话通知（展示远程文件胶囊）
            self.client.files_notify_received.connect(self.on_files_notify)
            # 连接端模式变更信号
            self.client.mode_changed.connect(self.on_client_mode_changed)
            # 连接端权限变更信号（只读/读写热切换 → UI 禁用/恢复列表修改入口）
            self.client.perm_changed.connect(self.on_client_perm_changed)
            # 自同步链路（阶段 2）：端到端对比完成通知 + 拉取落盘刷新
            self.client.state_sync_done.connect(self.on_state_sync_done)
            self.client.file_state_added.connect(self.on_file_state_added)
            self.client.sync_pull_progress.connect(self._on_sync_pull_progress)
            self.client.sync_pull_done.connect(self._on_sync_pull_done)
            # 私信帧（端到端 mesh 直连）→ 私信面板
            self.client.chat_message.connect(self.chat_panel.on_chat_message)

            # 连接到服务器（复用模式下 client 已验证通过，直接记录日志）
            host = self.host_address or "127.0.0.1"
            port = self.host_port or Config.DEFAULT_PORT
            if self.client.authenticated:
                self._add_record(f"{host}:{port}", "连接", "")
                # 加入决策（清缓存/保留文件）已完成：此刻才启动延迟的数据面，
                # 确保 FileStateStore 以最终 silent_align 模式构造、残留不被误广播；
                # 且须在 on_connected 之前，使 mgmt_port() 返回真实监听端口。
                self.client.begin_after_join(self._silent_align)
                self.on_connected()
                # 复用连接：MODE_RESP 可能早于 UI 信号连接已到达，补偿模式状态与初始差异同步
                if self.client.mode_received:
                    self.on_client_mode_changed(self.client.mode)
                    if self.client.mode == "sync":
                        # 阶段 4：网状就绪走端到端对比；未就绪回退旧路径（上报列表由主机仲裁）
                        if self._mesh_sync_active():
                            self.client.request_state_sync()
                        else:
                            self._perform_full_sync()
                # 复用连接：PERM_UPDATE 同样早于 UI 信号连接，补偿只读/读写 UI 状态
                if self.client.perm_received:
                    self.on_client_perm_changed(self.client.perm)
            elif self.client.connect_to_server(host, port):
                self._add_record(f"{host}:{port}", "连接", "")
            else:
                self._add_record("连接失败", "错误", "")
    
    def add_log_from_network(self, message: str):
        """从网络层添加日志（线程安全）"""
        # 使用 QMetaObject.invokeMethod 确保在主线程执行
        QMetaObject.invokeMethod(self, "add_log", Qt.QueuedConnection,
                                 Q_ARG(str, "网络"), Q_ARG(str, message))

    def _on_mesh_start_failed(self):
        """网状数据面启动失败：记一条可见告警，避免"离线"被误读为对端不在线"""
        self.add_log("错误", I18n.tr('mesh_listen_start_fail'))

    def _on_local_clipboard_committed(self, mime_type: str, data: bytes):
        """本端系统剪贴板新增文本：沿网状直连广播投递给各对端（去中心化）"""
        if mime_type != "text" or not data:
            return
        # 投递总开关/文本开关关闭时不发送
        if not (UserConfig.is_delivery_send_enabled()
                and UserConfig.get_delivery_text_enabled()):
            return
        # 本端新复制内容：用户的下一次 Ctrl+V 应留给前台应用，释放全局劫持；
        # 旧"可用远程文件"意图被本次本机复制取代，一并清空避免后续重新劫持
        self._release_global_hotkey()
        self._remote_files = None
        # 投递去中心化（纯 mesh）：文本沿网状直连广播给各对端（含主机），不经主机转发；
        # mesh 未就绪（无直连对端）即失败记日志，不回退主机。
        emitter = self.server if self.is_host else self.client
        if emitter is None or not emitter.emit_clipboard_text(mime_type, data):
            self.add_log("投递", I18n.tr('clipboard_mesh_unavailable'))

    def _apply_system_clipboard(self, mime_type: str, data: bytes) -> bool:
        """将接收到的剪切板文本写入本端系统剪贴板，并记录摘要以抑制回环。"""
        if mime_type != "text" or not data:
            return False
        # 投递总开关/文本开关关闭时不接收
        if not (UserConfig.is_delivery_recv_enabled()
                and UserConfig.get_delivery_text_enabled()):
            return False
        # 远程同步新文字剪贴板：用户的下一次 Ctrl+V 应粘贴该文本，释放全局劫持；
        # 远程文件意图被本次文字投递取代，清空可用状态
        self._release_global_hotkey()
        self._remote_files = None
        # 先记录摘要，使随后的 dataChanged 被识别为本端写回，不重复上报
        self._monitor.set_written_hash(mime_type, data)
        from utils.clipboard_monitor import ClipboardMonitor
        written = ClipboardMonitor.apply_to_clipboard(mime_type, data)
        if not written:
            return False
        self.add_log("投递", I18n.tr("clipboard_text_synced"))
        return True

    def on_server_clipboard_received(self, mime_type: str, data: bytes):
        """主机端收到连接端上报的剪切板内容：写入主机自身剪贴板"""
        self._apply_system_clipboard(mime_type, data)

    def on_client_clipboard_received(self, mime_type: str, data: bytes):
        """连接端收到主机分发的剪切板内容：写入本端系统剪贴板"""
        self._apply_system_clipboard(mime_type, data)

    # ---- 局域网剪切板：文件/图片 分布式传输 ----

    def _start_provider(self):
        """启动本机 FileProvider（复制端目录服务），房间就绪/连接后调用。"""
        if self._provider is not None:
            return
        self._provider = FileProvider(self)
        self._provider.send_progress.connect(self._on_tcp_send_progress)
        self._provider.send_finished.connect(self._on_tcp_send_finished)
        # 接收端主动取消拉取：优雅显示"已取消"（显式取消握手）
        self._provider.send_cancelled.connect(self._on_tcp_send_cancelled)
        if not self._provider.start():
            self._add_record(I18n.tr('tcp_provider_start_fail', port=self._provider.DEFAULT_START_PORT or ""), "错误", "")
        # 自同步链路（阶段 2）需要本端具备会话服务能力：注入 provider 供对端端到端拉取
        if self.server is not None:
            self.server.set_file_provider(self._provider)
        if self.client is not None:
            self.client.set_file_provider(self._provider)

    def _stop_provider(self):
        """停止本机 FileProvider，并清理其登记的全部会话。"""
        if self._provider is not None:
            self._provider.stop()
            self._provider = None

    def _remove_temp_self_images(self):
        """删除本端复制图片时生成的临时 PNG。"""
        for path in self._self_temp_images:
            try:
                if os.path.exists(path):
                    os.remove(path)
            except OSError:
                pass
        self._self_temp_images = []

    def _on_local_file_copy(self, entries: list):
        """本端复制了文件/图片：建会话、登记到本机目录服务、立即上报主机分发。

        与同步文件传输同一套思路：不预检查、不等待，按当前真实大小直接广播；
        文件在本端复制时已完整存在，流式传输由 FileProvider 取真实大小兜底，
        通知里的元数据大小仅作展示初值。

        Args:
            entries: [{'name', 'path'}, ...]（图片已由 monitor 存为临时 PNG）
        """
        # 投递总开关/文件开关关闭时不发送
        if not (UserConfig.is_delivery_send_enabled()
                and UserConfig.get_delivery_file_enabled()):
            return
        if self._provider is None or not entries:
            return
        # 本端新复制文件：用户的下一次 Ctrl+V 应留给前台应用，释放全局劫持；
        # 旧"可用远程文件"意图被本次本机复制取代，一并清空避免后续重新劫持
        self._release_global_hotkey()
        self._remote_files = None
        # 网络组件未就绪时不投递（纯 mesh：不依赖主机管理连接，mesh 就绪由广播处判定）
        if self.is_host:
            if self.server is None:
                return
        else:
            if self.client is None:
                return

        files_map = {}
        files_meta = []
        new_temp = []  # 本次复制涉及的临时图片
        occupied = set()  # 已生成条目名（原始名与派生名都算）：不同目录同名文件生成
        skipped = 0  # 文件夹等非文件条目：投递是单文件流，不支持，仅跳过并提示
        # 唯一条目名（1.txt / 1 (1).txt / 1 (2).txt ...），派生名若也撞上原始名
        # （如同时复制 "1 (1).txt"）则继续递增，保证会话内条目名唯一
        for ent in entries:
            path = ent['path']
            if not os.path.isfile(path):
                skipped += 1
                continue
            size = self._safe_size(path)
            if size < 0:
                continue
            original = os.path.basename(ent['path'])
            candidate = original
            i = 1
            while candidate in occupied:
                stem, ext = os.path.splitext(original)
                candidate = f"{stem} ({i}){ext}"
                i += 1
            occupied.add(candidate)
            files_map[candidate] = path
            files_meta.append({'name': candidate, 'size': size})
            # 追踪本端生成的临时图片，下次复制/关闭时清理
            if 'ClipboardImages' in path:
                new_temp.append(path)
        if skipped:
            self.add_log("投递", I18n.tr('clipboard_folder_unsupported'))
        if not files_map:
            return

        # 记录本端复制指纹：识别虚拟机共享剪贴板把本端复制回环成"远程可用"的回声
        self._record_own_copy(files_meta)

        # 新会话顶掉旧会话：清理上一轮遗留的临时图片，再登记本轮
        self._remove_temp_self_images()
        self._self_temp_images = new_temp

        # 立即广播（最新为主：新复制直接取代上一轮会话）
        self._broadcast_file_session(files_map, files_meta)

    @staticmethod
    def _safe_size(path: str) -> int:
        """读取文件大小，文件不存在/不可读返回 -1。"""
        try:
            return os.path.getsize(path)
        except OSError:
            return -1

    def _broadcast_file_session(self, files_map: dict, files_meta: list):
        """登记文件会话并按元信息广播（生成 session_id/token，由复制端目录服务提供字节）。"""
        if not self._provider or not self._provider.port:
            # 投递服务未就绪（启动失败/端口被占）：不广播，避免接收端拿到无效会话
            # 点击后静默失败；在复制端日志里明确暴露原因
            self.add_log("投递", I18n.tr('clipboard_provider_not_ready'))
            return
        session_id = uuid.uuid4().hex
        token = uuid.uuid4().hex
        # 文件在复制时已完整存在（复制的是原文件路径），登记即可；流式传输时
        # FileProvider 会重新取真实大小作为 FILE_BEGIN 的 file_size（与同步传输一致）
        self._provider.register_session(session_id, token, files_map)
        notify = {
            'session_id': session_id,
            'token': token,
            'files': files_meta,
            'source_ip': self._provider.host,
            'source_port': self._provider.port,
        }
        # 投递去中心化（纯 mesh）：投递通知沿网状直连广播给各对端（含主机），不经
        # 主机转发；mesh 未就绪（无直连对端）即失败记日志，不回退主机。
        emitter = self.server if self.is_host else self.client
        if emitter is None or not emitter.emit_files_notify(notify):
            self.add_log("投递", I18n.tr('clipboard_mesh_unavailable'))
        self.add_log("投递", I18n.tr('clipboard_files_copied', count=len(files_meta)))

    def _record_own_copy(self, files_meta: list):
        """记录本端最近复制文件的指纹（用于识别共享剪贴板回环，见 _is_own_copy_echo）。"""
        now = time.time()
        names = frozenset(f['name'] for f in files_meta)
        self._own_copy_fps.append((names, now))
        # 清理过期指纹，控制列表长度
        self._own_copy_fps = [(n, t) for n, t in self._own_copy_fps
                              if now - t <= self._OWN_COPY_WINDOW]

    def _is_own_copy_echo(self, notify: dict) -> bool:
        """通知中的文件与本端最近复制为同名集合 → 是共享剪贴板回环回声，应抑制展示。

        场景：虚拟机共享剪贴板把本端复制的文件同步进宿主机剪贴板，宿主机当成
        新复制广播回来，导致本端收到自己的复制回环。只按**名字集合**匹配、
        不比较大小；窗口期内名字集合一致即判定为回声，避免错误尺寸的通知顶替
        正确的可用文件。
        """
        if not self._own_copy_fps:
            return False
        now = time.time()
        names = frozenset(f.get('name') for f in notify['files'])
        return any(t >= now - self._OWN_COPY_WINDOW and own == names
                   for own, t in self._own_copy_fps)

    def on_files_notify(self, content: bytes):
        """收到远程文件会话通知（主机/连接端共用）：更新"可用远程文件"（最新为主）。"""
        if not content:
            return
        try:
            notify = json.loads(content.decode('utf-8'))
        except Exception:
            return
        if not notify.get('session_id') or not notify.get('files'):
            return
        # 投递总开关/文件开关关闭时不接收（不展示可用胶囊，也不劫持 Ctrl+V）
        if not (UserConfig.is_delivery_recv_enabled()
                and UserConfig.get_delivery_file_enabled()):
            return
        # 共享剪贴板回环抑制：本端刚复制过相同文件，该通知是回声（如虚拟机共享剪贴板同步），不展示
        if self._is_own_copy_echo(notify):
            return
        # 最新复制覆盖旧的可用远程文件状态
        self._remote_files = notify
        names = " · ".join(f"{f.get('name')}" for f in notify['files'])
        self.add_log("投递", I18n.tr('clipboard_files_available', names=names))

        # 顶部胶囊提示"有可用的远程文件"（最新为主）
        if self._capsule is not None:
            total = sum(int(f.get('size', 0) or 0) for f in notify['files'])
            count = len(notify['files'])
            if count > 1:
                name = I18n.tr('clipboard_files_multi', count=count)
            else:
                name = str(notify['files'][0].get('name', ''))
            self._capsule.show_available(name, total, notify.get('session_id'))
        # 窗口非激活时借全局 Ctrl+V 让"按 Ctrl+V 粘贴"在后台也能生效
        self._update_global_hotkey()

    # ---- 智能全局 Ctrl+V 劫持（窗口非激活时把系统级 Ctrl+V 接回本窗口） ----

    def _on_global_paste(self):
        """系统级热键触发（窗口非激活时的 Ctrl+V）。

        热键在"可用远程文件"待命期间注册（_update_global_hotkey，不受胶囊 2.5s
        悬浮期限制），而"还给系统"的场景（本端新复制 / 远程文字同步 / 粘贴执行等）
        都在事件发生时由 _release_global_hotkey + 清空可用状态即时解除劫持——
        所以按键时不需要再判别剪贴板内容，直接按系统级粘贴逻辑定位目标目录
        （焦点文件夹），下载远程文件。
        """
        self._paste_remote_files()

    def _update_global_hotkey(self):
        """按当前状态同步全局 Ctrl+V 劫持：
        - 注册：存在"可用远程文件"（尚未被本端复制/远程文字/粘贴消费）且同步窗口非激活；
        - 释放：无可用远程文件，或窗口激活（此时窗口内 QShortcut 接管，文本框原生粘贴）。

        劫持不受可用胶囊 2.5s 悬浮期限制：收到文件消息即开始，直到被消费/覆盖，
        避免用户稍后才按 Ctrl+V 时快捷键已还给系统、粘贴到旧剪贴板内容。
        """
        hotkey = self._global_hotkey
        if hotkey is None:
            return
        if (self._remote_files is not None
                and UserConfig.is_delivery_recv_enabled()
                and UserConfig.get_delivery_file_enabled()
                and not self.isActiveWindow()):
            hotkey.register()
        else:
            hotkey.unregister()

    def _release_global_hotkey(self):
        """立即释放全局 Ctrl+V 劫持（幂等）。

        触发点：本端新复制内容 / 文件、远程文字剪贴板同步、粘贴执行、
        窗口关闭——这些时刻用户的下一次 Ctrl+V 应留给前台应用正常粘贴。
        """
        if self._global_hotkey is not None:
            self._global_hotkey.unregister()

    def changeEvent(self, event):
        super().changeEvent(event)
        # 窗口激活/失活（含最小化、被其他应用遮挡）都会改变劫持前提
        if event.type() == QEvent.ActivationChange:
            self._update_global_hotkey()

    def _get_system_paste_dir(self):
        """获取系统级粘贴目标目录（当前焦点文件管理器所在目录）。

        跨平台探测“用户当前所在文件夹”，失败返回 None（无效的粘贴位置）：
        - Windows：前台资源管理器窗口的当前浏览目录（不使用选中项，避免把
          目录内自动聚焦的首个条目误当目标，如 A/B/C 中在 B 粘贴却进 C），
          comtypes 为可选依赖，不可用时再探测前台是否为桌面，是则以真实
          桌面目录为目标；
        - macOS：AppleScript 问 Finder 前台窗口目录（osascript 系统自带）；
        - Linux / 其他：无统一文件管理器接口，返回 None。

        不做同步目录回退：探测不到就是“无效的粘贴位置”，由调用方明确
        提示，避免文件被静默下载到错误位置。
        """
        if sys.platform == "win32":
            p = self._windows_explorer_dir()
            if p:
                return p
            # 前台是桌面（无资源管理器窗口）：以真实桌面目录为目标
            return self._windows_desktop_dir()
        if sys.platform == "darwin":
            return self._macos_finder_dir()
        return None

    def _windows_explorer_dir(self):
        """Windows：资源管理器窗口的当前浏览目录（comtypes 可选，失败返回 None）。

        粘贴目标固定取窗口当前浏览目录（doc.Folder.Self.Path），不使用选中项
        FocusedItem：资源管理器打开/导航目录时会把首个条目自动聚焦/选中
        （如 A/B/C 中在 B 粘贴会把 C 误当目标；桌面首项同理），一律以当前
        浏览目录为准，避免文件被错放进子文件夹或桌面首项。

        候选句柄按顺序尝试，任一命中即返回：
        1. 前台窗口（键盘焦点）——标准粘贴语义；
        2. 鼠标指针所在窗口——键盘焦点在应用/其它窗口但鼠标已移到文件
           管理器上时同样命中，避免"鼠标在文件夹却提示无效位置"。
        """
        fg_hwnd = 0
        try:
            import ctypes
            fg_hwnd = int(ctypes.windll.user32.GetForegroundWindow())
        except Exception:
            return None
        candidates = []
        if fg_hwnd:
            candidates.append(fg_hwnd)
        pt_hwnd = self._window_at_cursor()
        if pt_hwnd:
            candidates.append(pt_hwnd)
        if not candidates:
            return None
        try:
            import comtypes.client
            shell = comtypes.client.CreateObject("Shell.Application")
            for w in shell.Windows():
                try:
                    if not str(w.FullName).lower().endswith("explorer.exe"):
                        continue
                    if int(w.HWND) not in candidates:
                        continue
                    doc = w.Document
                    # 固定取当前浏览目录，不用 FocusedItem（首项自动聚焦会被误当目标）
                    p = None
                    try:
                        p = str(doc.Folder.Self.Path)
                    except Exception:
                        pass
                    if not (p and os.path.isdir(p)):
                        # 新版资源管理器（Win11）doc.Folder.Self 可能抛异常不可用，
                        # 回退用 LocationURL（file:///C:/...）解析本地路径
                        try:
                            p = self._path_from_location_url(w.LocationURL)
                        except Exception:
                            p = None
                    if p and os.path.isdir(p):
                        return p
                except Exception:
                    continue
        except Exception:
            pass
        return None

    @staticmethod
    def _path_from_location_url(url):
        """把资源管理器 LocationURL 解析为本地路径；非文件位置返回 None。

        新版资源管理器（Win11）上 doc.Folder.Self 不可用时回退使用：
        - file:///C:/foo/bar → C:/foo/bar（含 %20 等转义，unquote 还原）；
        - file://server/share/foo → \\\\server\\share\\foo（UNC 共享）；
        - 快速访问/库/回收站等虚拟位置（shell:...、无 scheme 等）→ None，
          由调用方提示"无效的粘贴位置"，不静默回退。
        """
        if not url:
            return None
        from urllib.parse import urlparse, unquote
        try:
            u = urlparse(str(url))
        except Exception:
            return None
        if u.scheme.lower() != "file":
            return None
        p = unquote(u.path)
        netloc = (u.netloc or "").lower()
        if netloc and netloc not in ("", "localhost"):
            # UNC 共享：file://server/share/foo → \\server\share\foo
            return "\\\\" + netloc + ("\\" + p.lstrip("/").replace("/", "\\")
                                      if p else "")
        if sys.platform == "win32" and len(p) > 2 and p[0] == "/" and p[2] == ":":
            p = p[1:]  # "/C:/foo" → "C:/foo"
        return p or None

    @staticmethod
    def _window_at_cursor():
        """鼠标指针所在位置对应的顶层窗口句柄（GetCursorPos + WindowFromPoint）。

        WindowFromPoint 可能返回子窗口句柄，用 GetAncestor(GA_ROOT) 归一化到
        顶层窗口后再返回；失败返回 0。用于键盘焦点与鼠标位置不一致时，
        定位用户鼠标实际指向的文件管理器窗口。
        """
        try:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.windll.user32
            user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
            user32.GetCursorPos.restype = wintypes.BOOL
            user32.WindowFromPoint.argtypes = [wintypes.POINT]
            user32.WindowFromPoint.restype = wintypes.HWND
            user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
            user32.GetAncestor.restype = wintypes.HWND
            pt = wintypes.POINT()
            if not user32.GetCursorPos(ctypes.byref(pt)):
                return 0
            hwnd = int(user32.WindowFromPoint(pt))
            if not hwnd:
                return 0
            top = int(user32.GetAncestor(hwnd, 2))  # GA_ROOT = 2
            return top or hwnd
        except Exception:
            return 0

    def _windows_desktop_dir(self):
        """Windows：前台为桌面（Progman/WorkerW，无资源管理器窗口）时返回真实桌面目录。

        桌面不在 shell.Windows() 集合里（不是资源管理器窗口），单独按前台窗口
        类名识别；目录取 SHGetKnownFolderPath(FOLDERID_Desktop)，能正确处理
        桌面重定向（如 OneDrive 移动桌面）。探测失败返回 None（调用方提示
        “无效的粘贴位置”）。
        """
        try:
            import ctypes
            fg_hwnd = int(ctypes.windll.user32.GetForegroundWindow())
            if not fg_hwnd:
                return None
            buf = ctypes.create_unicode_buffer(64)
            ctypes.windll.user32.GetClassNameW(fg_hwnd, buf, 64)
            if buf.value not in ("Progman", "WorkerW"):
                return None
            return self._known_folder_desktop()
        except Exception:
            return None

    @staticmethod
    def _known_folder_desktop():
        """SHGetKnownFolderPath 取 FOLDERID_Desktop 真实路径（失败返回 None）。"""
        try:
            import ctypes
            from ctypes import wintypes
            # FOLDERID_Desktop: {B4BFCC3A-DB2C-424C-B029-7FE99A87C641}
            guid_bytes = (ctypes.c_byte * 16)(
                0x3A, 0xCC, 0xBF, 0xB4,  # Data1 (LE)
                0x2C, 0xDB,              # Data2 (LE)
                0x4C, 0x42,              # Data3 (LE)
                0xB0, 0x29, 0x7F, 0xE9, 0x9A, 0x87, 0xC6, 0x41  # Data4 (BE)
            )
            shgfp = ctypes.windll.shell32.SHGetKnownFolderPath
            shgfp.restype = ctypes.c_long
            shgfp.argtypes = [
                ctypes.POINTER(ctypes.c_byte * 16),
                wintypes.DWORD,
                wintypes.HANDLE,
                ctypes.POINTER(wintypes.LPWSTR),
            ]
            path_ptr = wintypes.LPWSTR()
            if shgfp(ctypes.byref(guid_bytes), 0, None, ctypes.byref(path_ptr)) != 0:
                return None
            try:
                path = path_ptr.value
            finally:
                ctypes.windll.ole32.CoTaskMemFree(path_ptr)
            if path and os.path.isdir(path):
                return path
            return None
        except Exception:
            return None

    def _macos_finder_dir(self):
        """macOS：Finder 前台窗口的当前目录（osascript 系统自带，失败返回 None）。"""
        try:
            import subprocess
            out = subprocess.check_output(
                ["osascript", "-e",
                 'tell application "Finder" to get POSIX path of (target of front window as alias)'],
                timeout=3, stderr=subprocess.DEVNULL)
            p = out.decode("utf-8", "ignore").strip()
            if p and os.path.isdir(p):
                return p
        except Exception:
            pass
        return None

    def _paste_remote_files(self, target_dir=None):
        """Ctrl+V / 点胶囊：把"可用远程文件"下载到目标目录。

        target_dir: 传入时表示显式指定保存目录（Linux"接收"按钮弹选择框后传入），
        此时跳过焦点劫持判断（按钮点击即明确接收意图，不受输入框焦点影响），
        也跳过系统级粘贴目录探测；为 None 时（Windows 热键 / 点胶囊 / 窗口内
        Ctrl+V）按系统级粘贴逻辑定位目标目录。Windows/macOS 路径保持不变。

        目标目录统一按系统级粘贴逻辑定位（_get_system_paste_dir）：当前焦点
        文件管理器所在文件夹（Windows 前台资源管理器 / macOS Finder）。
        探测不到（焦点不是文件管理器 / 平台不支持）时明确提示"无效的粘贴位置"，
        不做桌面或同步目录回退，避免文件被下载到错误位置。
        三种入口（点胶囊 / 窗口内 Ctrl+V / 后台全局 Ctrl+V）共用该逻辑。

        仅当存在可用远程文件且焦点不在**可编辑**文本框时触发；否则放行文本粘贴。
        只读文本框（如路径栏）不拦截，避免 Ctrl+V 静默失效。

        目标目录已有同名文件时弹胶囊询问"替换/取消"（空闲时）；正在传输中则
        跳过冲突文件并记日志，避免打断传输。决策前不创建进度行，确保进度行
        计数与实际入队数一致，不残留卡死的进度行。
        """
        # 已有待确认的冲突询问（询问胶囊悬浮中）时不重复触发
        if self._pending_confirm is not None:
            return
        # 本次粘贴已消费可用会话：释放系统级劫持，后续 Ctrl+V 留给前台应用
        self._release_global_hotkey()
        if target_dir is None:
            focus = QApplication.focusWidget()
            from PySide6.QtWidgets import QLineEdit, QTextEdit
            if isinstance(focus, (QLineEdit, QTextEdit)) and not focus.isReadOnly():
                return  # 输入框中正常粘贴文本，不劫持
        notify = self._remote_files
        if not notify or not notify.get('files'):
            return
        session_id = notify['session_id']
        token = notify['token']
        source_ip = notify.get('source_ip', '127.0.0.1')
        source_port = int(notify.get('source_port', 0) or 0)
        if source_port <= 0:
            if self._capsule is not None:
                self._capsule.dismiss()
            return

        if target_dir is None:
            target_dir = self._get_system_paste_dir()
            if not target_dir:
                # 无效的粘贴位置：不静默回退，明确提示（胶囊轻提示 + 日志）
                self.add_log("投递", I18n.tr('clipboard_invalid_paste_dir'))
                if self._capsule is not None:
                    self._capsule.show_hint(I18n.tr('clipboard_invalid_paste_dir'))
                return

        files = notify['files']
        # 分类：目标目录已有同名文件 → 需用户确认是否覆盖（避免静默覆盖本地文件）
        conflicts = []
        non_conflicts = []
        for f in files:
            name = os.path.basename(f.get('name', ''))
            if not name:
                continue
            if os.path.exists(os.path.join(target_dir, name)):
                conflicts.append(f)
            else:
                non_conflicts.append(f)

        if conflicts:
            if self._capsule is not None and self._capsule.is_transferring():
                # 传输中不打断：跳过冲突文件并记日志，只投递无冲突部分
                self.add_log("投递", I18n.tr('clipboard_conflict_skipped', count=len(conflicts)))
                files = non_conflicts
                if not files:
                    return
            else:
                # 空闲：弹胶囊询问"替换/取消"，等用户决策后统一入队
                self._pending_confirm = {
                    'notify': notify,
                    'target_dir': target_dir,
                    'session_id': session_id,
                    'conflicts': conflicts,
                    'non_conflicts': non_conflicts,
                }
                if self._capsule is not None:
                    first_name = os.path.basename(conflicts[0].get('name', '')) \
                        or 'unnamed'
                    # 副标题：单冲突直接点名；多冲突用"文件{name} 等 N 个已存在"
                    subtitle = (I18n.tr('clipboard_conflict_subtitle_single', name=first_name)
                                if len(conflicts) == 1
                                else I18n.tr('clipboard_conflict_subtitle_multi',
                                             name=first_name, count=len(conflicts)))
                    self._capsule.ask_replace(
                        I18n.tr('clipboard_conflict_title'),
                        subtitle,
                        session_id)
                return

        self._start_paste(notify, target_dir, session_id, files)

    def _on_receive_requested(self):
        """Linux / macOS：点击"可用远程文件"胶囊的"接收"按钮 → 选择保存位置 → 接收。

        仅当 Config.IS_LINUX / IS_MACOS 时该按钮存在并触发（全局 Ctrl+V 热键为 Windows
        专用，Linux/macOS 无可靠全局热键，投递改由应用内按钮 + 保存位置选择完成）；
        Windows 该信号永不发射，不受影响。复用 _paste_remote_files 的冲突判断
        与入队内核，仅传入用户所选显式目录（并因此跳过系统级目录探测）。
        用户取消选择时恢复可用胶囊（重启超时计时），保持可再次点击。
        """
        notify = self._remote_files
        if not notify or not notify.get('files'):
            return
        source_port = int(notify.get('source_port', 0) or 0)
        if source_port <= 0:
            if self._capsule is not None:
                self._capsule.dismiss()
            return
        from PySide6.QtWidgets import QFileDialog
        # Linux：不绑定同步主窗口为父（同步界面收起/最小化时模态框仍可见可操作）。
        # 无父窗口的静态 QFileDialog 默认应用模态，由窗口管理器居中显示。
        parent = None if Config.IS_LINUX else self
        target_dir = QFileDialog.getExistingDirectory(
            parent, I18n.tr('choose_save_dir'))
        if not target_dir:
            # 用户取消：恢复可用胶囊的展示与超时计时，可再次点击"接收"
            total = sum(int(f.get('size', 0) or 0) for f in notify['files'])
            count = len(notify['files'])
            name = (I18n.tr('clipboard_files_multi', count=count) if count > 1
                    else str(notify['files'][0].get('name', '')))
            if self._capsule is not None:
                self._capsule.show_available(
                    name, total, notify.get('session_id'), play_sound=False)
            return
        # 传入显式目录：_paste_remote_files 据此跳过焦点劫持判断与系统级目录探测
        self._paste_remote_files(target_dir)

    def _on_paste_confirm(self, replace: bool):
        """用户对"目标已有同名文件"询问的决策：替换（全部覆盖）或取消（跳过冲突）。"""
        pending = self._pending_confirm
        self._pending_confirm = None
        if not pending:
            return
        files = (pending['conflicts'] + pending['non_conflicts']) if replace \
            else pending['non_conflicts']
        if not files:
            # 全部文件都是冲突且用户选择取消：无内容可投递，记日志并放弃本会话
            self.add_log("投递", I18n.tr('clipboard_conflict_cancelled',
                                         count=len(pending['conflicts'])))
            self._remote_files = None
            self._update_global_hotkey()   # 无可用会话：确保系统级劫持保持释放
            return
        self._start_paste(pending['notify'], pending['target_dir'],
                          pending['session_id'], files)

    def _start_paste(self, notify: dict, target_dir: str, session_id: str, files: list):
        """入队拉取会话内的文件（可能为全部或经冲突决策后的子集）。

        进度行计数、胶囊进度均以**实际入队数**为准，避免同名/冲突被去重后
        进度行残留卡死。队列去重键用 session_id:name，不同会话同名文件可并存。
        """
        # 防御：按条目名去重（上游唯一名生成已保证，这里兜底避免任何重复名
        # 导致进度行 remaining 计数与实际入队数不一致而残留卡死）
        seen = set()
        uniq = []
        for f in files:
            nm = os.path.basename(f.get('name', ''))
            if not nm or nm in seen:
                continue
            seen.add(nm)
            uniq.append(f)
        files = uniq
        if not files:
            return
        count = len(files)
        total_bytes = sum(int(f.get('size', 0)) for f in files)
        self.add_log("投递", I18n.tr('clipboard_files_dispatching', count=count))
        self._add_tcp_progress(session_id, count, total_bytes)
        # 记录本会话目标目录：点击"取消"时清理该目录下本次接收残留的 .part 缓存
        # （getattr 兜底：测试以 mock 构建 SyncWindow 时可能未走 __init__）
        self._recv_dirs = getattr(self, '_recv_dirs', {})
        self._recv_dirs[session_id] = target_dir

        # 胶囊进入传输态：同一会话已在传输（如重复 Ctrl+V）时不重置。
        # 已有**其他**会话在传输时，新粘贴排队等待，等当前会话完成后按序接管
        # 胶囊进度——避免进度条被新会话瞬间重置回 0%（旧 50%→0% 问题）。
        if self._capsule is not None:
            if (self._transfer_session is not None
                    and self._capsule.is_transferring()
                    and session_id != self._transfer_session):
                first = files[0].get('name', '') if files else ''
                self._pending_transfers.append((session_id, first, total_bytes))
            elif not (self._transfer_session == session_id
                      and self._capsule.is_transferring()):
                first = files[0].get('name', '') if files else ''
                self._capsule.begin_transfer(first, total_bytes, session_id)
                self._transfer_session = session_id

        added = 0
        for f in files:
            name = os.path.basename(f.get('name', ''))
            if not name:
                continue
            # 去重键用 session_id:name：不同会话的同名文件不会被互相顶掉
            if self.tcp_queue.add_task(
                    'tcp_pull', self._pull_remote_file, f"{session_id}:{name}",
                    notify, name, target_dir, session_id):
                added += 1
        if added:
            self._pull_remaining += added
            # 本会话已被 Ctrl+V 消费：清空可用状态，防止可用胶囊收起/激活变化时重新劫持
            self._remote_files = None

        # 刷新胶囊排队等待数（全局在途数减去正在传输的 1 个）
        if self._capsule is not None:
            self._capsule.set_queue_waiting(max(0, self._pull_remaining - 1))

    def _pull_remote_file(self, stop_event, notify: dict, name: str, target_dir: str, session_key: str):
        """远程单文件拉取（TransferQueue 工作线程）。

        失败不重发（PRD）：记日志、不做重试；临时文件由 pull_file 内部清理。
        进度按会话累计：本文件之前已完成的字节数(base) + 本文件已收字节，随信号
        上报，进度条分母恒为会话元数据总大小——多文件时不会因切换文件而跳回 0%。
        stop_event 置位（窗口关闭/传输取消）时：pull_file 中止拉取并清理临时文件，
        仅收尾不弹错误胶囊。
        """
        if stop_event.is_set():
            self.tcp_file_done.emit(session_key, False)
            return
        dest = os.path.join(target_dir, name)
        sid = notify['session_id']
        token = notify['token']
        base = self._tcp_received.get(session_key, 0)
        try:
            ok, total, err = pull_file(
                notify.get('source_ip', '127.0.0.1'),
                int(notify.get('source_port', 0)),
                sid, token, name, dest,
                progress_cb=lambda recv, size: self.tcp_progress.emit(session_key, base + recv, size),
                stop_event=stop_event,
            )
        except Exception as e:
            ok, total, err = False, 0, str(e)
        if stop_event.is_set():
            # 拉取被取消（窗口关闭等）：不弹错误胶囊，仅收尾本文件
            self.tcp_file_done.emit(session_key, False)
            return
        if ok:
            self._tcp_received[session_key] = base + total
            self._log_worker("投递", I18n.tr('clipboard_file_received', name=name))
        else:
            self._log_worker("投递", I18n.tr('clipboard_file_pull_fail', name=name, msg=err))
            # 供主线程在会话收尾时弹"远程文件不可用"错误胶囊
            self.tcp_file_error.emit(session_key, name, err)
        # 单文件拉取结束（成功/失败都算）：供胶囊收尾本会话进度
        self.tcp_file_done.emit(session_key, ok)

    @Slot(str, str, str)
    def _on_tcp_file_error(self, session_key: str, name: str, err: str):
        """单文件拉取失败（工作线程 → 主线程）：识别"复制端未提供数据"（源文件
        已被删除/移动/会话失效）类错误，记下文件名，供会话收尾时弹错误胶囊。
        其他错误（如连接失败/网络中断）记下错误消息，收尾时弹"投递失败"提示，
        不再静默收起——网络差时用户能明确看到失败原因而不是"没反应"。
        """
        if '复制端未提供数据' in (err or ''):
            self._tcp_error_names.setdefault(session_key, name)
        else:
            self._tcp_error_msgs.setdefault(session_key, err or '')

    def _on_tcp_file_done(self, session_key: str, ok: bool):
        """单文件拉取结束（成功/失败均计入）：刷新排队等待数，全部完成后胶囊播放对勾。"""
        # 已被"取消当前投递"同步清账过的会话：其残留收尾信号不再参与结算，
        # 避免双重扣除 _pull_remaining / 二次驱动胶囊去向
        if session_key in getattr(self, '_cancelled_recv_sessions', ()):
            return
        self._pull_remaining = max(0, self._pull_remaining - 1)
        # 会话内统计：全部拉取结束后把进度行转为"已完成"状态（不再残留进度条）
        info = self._clipboard_rows.get(session_key)
        session_done = False
        if info:
            info['remaining'] = max(0, info.get('remaining', 1) - 1)
            if ok:
                info['ok_count'] = info.get('ok_count', 0) + 1
            if info['remaining'] <= 0:
                self._finish_tcp_progress(session_key)
                session_done = True
        if self._capsule is None:
            return
        # 当前会话全部拉完且仍有排队会话：按序接管胶囊进度（避免被新粘贴重置回 0%）
        if session_done and self._pending_transfers:
            self._tcp_error_names.pop(session_key, None)  # 失败提示让位排队会话，不打断传输
            next_session_id, next_file, next_total = self._pending_transfers.pop(0)
            self._capsule.begin_transfer(next_file, next_total, next_session_id)
            self._transfer_session = next_session_id
            self._capsule.set_queue_waiting(max(0, self._pull_remaining - 1))
            return
        if self._pull_remaining > 0:
            self._capsule.set_queue_waiting(max(0, self._pull_remaining - 1))
        else:
            self._transfer_session = None
            # 仅传输态弹完成对勾（若已被更新的"可用"提示顶掉则不打扰）；
            # 会话内任一文件失败都不播对勾（失败只记日志/弹错误胶囊）
            if self._capsule.is_transferring():
                fail_name = self._tcp_error_names.pop(session_key, None)
                err_msg = self._tcp_error_msgs.pop(session_key, None)
                failed = (not ok) or (info is not None
                                      and info['count'] - info.get('ok_count', 0) > 0)
                if failed:
                    self._capsule.dismiss()
                    if fail_name:
                        # 源文件已被删除/移动：收掉残留传输态并弹错误胶囊
                        # （轻量提示，1s 自动收起）
                        self._capsule.show_error(
                            I18n.tr('clipboard_file_unavailable', name=fail_name),
                            I18n.tr('clipboard_file_unavailable_hint'),
                            duration_ms=1000)
                    elif err_msg:
                        # 连接失败/网络中断等：明确提示失败原因，不再静默收起
                        self._capsule.show_error(
                            I18n.tr('clipboard_deliver_send_fail'), err_msg)
                else:
                    self._capsule.complete()
            else:
                self._tcp_error_names.pop(session_key, None)
                self._tcp_error_msgs.pop(session_key, None)

    def _on_cancel_recv(self):
        """点击传输胶囊"取消"按钮：取消当前投递（接收）会话。

        中止 tcp_queue 中该会话的全部任务（在途任务置 stop_event，其 .part
        缓存由 pull_file 的取消路径清理；排队中未启动的任务直接出队），同步修正
        _pull_remaining 与进度行计数，清理该会话残留缓存；随后把胶囊移交给
        下一排队会话继续投递，或显示"投递已取消"完成样式胶囊。

        本条路径同步清账，因此本会话其后到达的 tcp_file_done（在途 worker
        收尾）在 _on_tcp_file_done 中被跳过，避免双扣/二次驱动胶囊。
        """
        session = self._transfer_session
        if not session:
            if self._capsule is not None:
                self._capsule.dismiss()
            return
        # 1) 取消旗帜：其残留 tcp_file_done 不再参与结算（本路径已同步清账）
        self._cancelled_recv_sessions = getattr(self, '_cancelled_recv_sessions', set())
        self._cancelled_recv_sessions.add(session)
        # 2) 取消 tcp_queue 中该会话全部任务；removed = 排队中未启动的被移除数
        removed = self._cancel_recv_tasks(session)
        active = self._recv_active_count(session)
        # 3) 同步清账：扣掉本会话全部任务（在途 + 排队未启动，均已计出数）
        total = removed + active
        self._pull_remaining = max(0, self._pull_remaining - total)
        info = self._clipboard_rows.get(session)
        if info:
            info['remaining'] = max(0, info.get('remaining', 1) - total)
            self._finish_tcp_progress(session, cancelled=True)
        # 4) 清理本会话接收残留的 .part 缓存
        self._cleanup_recv_cache(session)
        getattr(self, '_recv_dirs', {}).pop(session, None)
        self._tcp_received.pop(session, None)   # 残留进度清零（已取消，不再展示）
        self._tcp_error_names.pop(session, None)   # 残留错误提示随取消一起丢弃
        self._tcp_error_msgs.pop(session, None)
        if self._capsule is None:
            return
        # 5) 有排队会话 → 立即移交下一项（其任务已在其 _start_paste 时入队，
        #    tcp_queue 会在此后自动接续拉取）
        if self._pending_transfers:
            next_session_id, next_file, next_total = self._pending_transfers.pop(0)
            self._transfer_session = next_session_id
            self._capsule.begin_transfer(next_file, next_total, next_session_id)
            self._capsule.set_queue_waiting(max(0, self._pull_remaining - 1))
            return
        # 6) 无排队 → 显示"投递已取消"完成样式胶囊
        self._transfer_session = None
        self._capsule.show_cancelled()

    def _cancel_recv_tasks(self, session: str) -> int:
        """取消 tcp_queue 中会话 session 的全部拉取任务。

        在途任务置 stop_event（其 .part 缓存由 pull_file 取消路径清理）；
        排队中未启动的任务直接出队并计数返回。
        """
        prefix = f"{session}:"
        q = self.tcp_queue
        with q.lock:
            for task_key, ev in list(q.active_tasks.items()):
                if task_key == session or task_key.startswith(prefix):
                    ev.set()
            kept = []
            removed = 0
            for task in q.queue:
                key = task.get('filename', '')
                if key == session or key.startswith(prefix):
                    removed += 1
                else:
                    kept.append(task)
            q.queue = deque(kept)
        return removed

    def _recv_active_count(self, session: str) -> int:
        """该会话当前在 tcp_queue 中在途（active）的任务数（串行接收，实为 0/1）。"""
        prefix = f"{session}:"
        with self.tcp_queue.lock:
            return sum(1 for k in self.tcp_queue.active_tasks
                       if k == session or k.startswith(prefix))

    def _cleanup_recv_cache(self, session: str):
        """清理本次接收在目标目录留下的 .tcp_*.part 半截缓存文件。

        在途拉取的 .part 会由 pull_file 的取消路径自行删除；此处兜底清扫同目录
        残余半截文件（pull_file 线程尚未到达清理点或被中断的瞬间），避免垃圾残留。
        仅清理属于本会话的 .part 尾巴，不动目标目录已有/已完成的最终文件。
        """
        target_dir = getattr(self, '_recv_dirs', {}).get(session)
        if not target_dir or not os.path.isdir(target_dir):
            return
        try:
            for name in os.listdir(target_dir):
                if not name.startswith('.tcp_') or not name.endswith('.part'):
                    continue
                try:
                    os.remove(os.path.join(target_dir, name))
                except Exception:
                    pass
        except Exception:
            pass

    def _finish_tcp_progress(self, session_key: str, cancelled: bool = False):
        """投递会话全部结束后：进度条行移出钉住区，完成记录进入上方历史区流转。

        与同步传输的 _finish_transfer_progress 对应：完成态以文本留在历史区。
        投递完成使用淡蓝色（#74c0fc，同进度条）；部分失败则显示失败数（橙色）；
        cancelled=True 表示用户主动取消，显示灰色"已取消"。
        """
        info = self._clipboard_rows.pop(session_key, None)
        self._tcp_received.pop(session_key, None)
        getattr(self, '_recv_dirs', {}).pop(session_key, None)
        if not info:
            return
        row = info['row']
        self.records_table.removeRow(row)   # 移出钉住区（进度条随行销毁，不复用）
        # 在钉住区之上插入完成记录，使其进入上方历史区流转
        pinned = self._pinned_count()
        insert_row = max(0, self.records_table.rowCount() - pinned)
        self.records_table.insertRow(insert_row)
        action_item = QTableWidgetItem(I18n.tr('clipboard_deliver'))
        action_item.setTextAlignment(Qt.AlignCenter)
        self.records_table.setItem(insert_row, 0, action_item)
        fail = info['count'] - info.get('ok_count', 0)
        if cancelled:
            status_item = QTableWidgetItem(I18n.tr('clipboard_deliver_cancelled'))
            status_item.setForeground(QColor("#94a3b8"))
        elif fail > 0:
            status_item = QTableWidgetItem(I18n.tr('clipboard_deliver_partial', fail=fail))
            status_item.setForeground(QColor("#ff922b"))
        else:
            status_item = QTableWidgetItem(I18n.tr('clipboard_deliver_done', count=info['count']))
            status_item.setForeground(QColor("#74c0fc"))
        self.records_table.setItem(insert_row, 1, status_item)
        self.records_table.scrollToBottom()
        self._trim_history()

    # ---- 复制端发送进度（FileProvider 服务线程信号 → 本机同步界面，淡蓝同接收端） ----

    @Slot(str, str, str, 'qlonglong', 'qlonglong')
    def _on_tcp_send_progress(self, conn_id: str, session_id: str, name: str,
                              sent: int, total: int):
        """发送进度（FileProvider 信号）：单文件一行，键为 session_id:name:连接标识
        （多接收端同文件各占一行，互不打架）；进度条文本带对端 IP 前缀，与旧版
        "转发进度含目标 IP"同款，肉眼即可区分各接收端；分母为开流时确认的真实大小。

        session_id 区分两条链路：sync_ 前缀 = 自同步拉取（绿色同步样式），
        否则 = 投递（淡蓝投递样式）。
        """
        sync = session_id.startswith("sync_")
        act = I18n.tr('sync_transfer_send') if sync else I18n.tr('clipboard_deliver_send')
        color = "#51cf66" if sync else "#74c0fc"
        key = f"{session_id}:{name}:{conn_id}"
        if sync:
            # 断点续传接管：同文件的新连接会接管旧连接，而旧连接（superseded）
            # 按设计不上报 send_finished，其 conn_id 键会永久残留、总体状态卡在
            # "同步中"。这里按"会话:文件名"清理同文件的旧连接键。
            prefix = f"{session_id}:{name}:"
            for stale in [k for k in self._sync_active_sends
                          if k != key and k.startswith(prefix)]:
                self._sync_active_sends.discard(stale)
            if key not in self._sync_active_sends:
                self._sync_active_sends.add(key)
                self._refresh_sync_state()
        # 连接标识 = "对端IP:端口"：进度条带 IP 前缀区分不同接收端（防互串），
        # 与旧版"转发进度含目标 IP"同款；IPv6 用 rsplit 取 IP 段
        peer_ip = conn_id.rsplit(':', 1)[0]
        display = os.path.basename(name)
        if len(display) > 25:
            display = display[:22] + "..."
        info = self._send_rows.get(key)
        if info is None:
            row_count = self.records_table.rowCount()
            self.records_table.insertRow(row_count)
            action_item = QTableWidgetItem(act)
            action_item.setTextAlignment(Qt.AlignCenter)
            self.records_table.setItem(row_count, 0, action_item)
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(0)
            bar.setTextVisible(True)
            bar.setFormat(f"{act} [{peer_ip}] {display} - 0%")
            bar.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            bar.setStyleSheet(f"""
                QProgressBar {{ border: none; text-align: left; background-color: transparent; }}
                QProgressBar::chunk {{ background-color: {color}; }}
            """)
            self.records_table.setCellWidget(row_count, 1, bar)
            self.records_table.setRowHeight(row_count, 25)
            self._send_rows[key] = {'row': row_count, 'total': int(total)}
            self.records_table.scrollToBottom()
            self._trim_history()
            info = self._send_rows[key]
        bar = self.records_table.cellWidget(info['row'], 1)
        if not bar or not isinstance(bar, QProgressBar):
            return
        total_locked = info['total'] or int(total)
        # 分母恒为 FILE_BEGIN 携带的真实大小（与同步传输一致，不随上报变化）
        shown = min(int(sent), total_locked)
        percent = max(0, min(100, int(shown / total_locked * 100))) if total_locked > 0 else 0
        bar.setValue(percent)
        cur_m = shown / 1024 / 1024
        tot_m = total_locked / 1024 / 1024
        bar.setFormat(f"{act} [{peer_ip}] {display} - {percent}% ({cur_m:.1f}/{tot_m:.1f}M)")

    @Slot(str, str, str, bool)
    def _on_tcp_send_finished(self, conn_id: str, session_id: str, name: str, ok: bool,
                              cancelled: bool = False):
        """发送结束（FileProvider 信号）：进度行移出钉住区，完成记录进入上方历史区流转。

        sync_ 会话（自同步拉取）用同步样式：动作"发送"、状态"完成/失败"、绿色；
        投递会话保持淡蓝投递样式。cancelled=True 表示接收端主动取消拉取（显式
        取消握手），状态字与颜色用"取消"而非"失败"。现有调用（ok 布尔）不受影响。
        """
        sync = session_id.startswith("sync_")
        act = I18n.tr('sync_transfer_send') if sync else I18n.tr('clipboard_deliver_send')
        key = f"{session_id}:{name}:{conn_id}"
        if sync and key in self._sync_active_sends:
            self._sync_active_sends.discard(key)
            self._refresh_sync_state()
        info = self._send_rows.pop(key, None)
        if not info:
            return
        row = info['row']
        self.records_table.removeRow(row)   # 移出钉住区（进度条随行销毁，不复用）
        # 在钉住区之上插入完成记录，使其进入上方历史区流转
        pinned = self._pinned_count()
        insert_row = max(0, self.records_table.rowCount() - pinned)
        self.records_table.insertRow(insert_row)
        action_item = QTableWidgetItem(act)
        action_item.setTextAlignment(Qt.AlignCenter)
        self.records_table.setItem(insert_row, 0, action_item)
        # 与接收端同款：完成记录带文件名前缀；IP 存 tooltip（同文件多接收端区分）
        peer_ip = conn_id.rsplit(':', 1)[0]
        display = os.path.basename(name)
        if len(display) > 25:
            display = display[:22] + "..."
        if sync:
            if cancelled:
                suffix = I18n.tr('sync_transfer_cancel')
                color = "#94a3b8"
            else:
                suffix = I18n.tr('sync_transfer_done') if ok else I18n.tr('sync_transfer_fail')
                color = "#51cf66" if ok else "#ff922b"
        else:
            if cancelled:
                suffix = I18n.tr('clipboard_deliver_cancelled')
                color = "#94a3b8"
            else:
                suffix = I18n.tr('clipboard_deliver_sent') if ok else I18n.tr('clipboard_deliver_send_fail')
                color = "#74c0fc" if ok else "#ff922b"
        status_item = QTableWidgetItem(f"{display} - {suffix}")
        status_item.setToolTip(f"{name} ({peer_ip}) - {suffix}")  # 完整路径+对端 IP，供导出使用
        status_item.setForeground(QColor(color))
        self.records_table.setItem(insert_row, 1, status_item)
        self.records_table.scrollToBottom()
        self._trim_history()

    def _on_tcp_send_cancelled(self, conn_id: str, session_id: str, name: str):
        """接收端主动取消拉取（显式取消握手）：复用完成记录流转，状态置"已取消"。"""
        self._on_tcp_send_finished(conn_id, session_id, name, False, cancelled=True)

    def _log_worker(self, section: str, message: str):
        """工作线程中安全地追加日志（排队回主线程）。"""
        QMetaObject.invokeMethod(self, "add_log", Qt.QueuedConnection,
                                 Q_ARG(str, section), Q_ARG(str, message))

    # ---- 自同步接收进度（绿色，旧版"接收"样式；FileStateStore 拉取线程信号 → 主线程） ----

    @Slot(str, 'qlonglong', 'qlonglong')
    def _on_sync_pull_progress(self, name: str, received: int, total: int):
        """自同步拉取（接收端）进度：单文件一行绿色进度条，动作"接收"。

        行在首次收到进度时创建（此时才得知真实总字节），之后仅更新；
        与同步发送进度行同区（投递区之上），键为相对路径（每文件一行）。
        """
        if name not in self._sync_active_recvs:
            self._sync_active_recvs.add(name)
            self._refresh_sync_state()
        act = I18n.tr('sync_transfer_receive')
        info = self._sync_pull_rows.get(name)
        if info is None:
            # 插在投递进度行（最底部钉住区）之上，与同步发送进度行同区
            row_count = max(0, self.records_table.rowCount() - self._delivery_count())
            self.records_table.insertRow(row_count)
            action_item = QTableWidgetItem(act)
            action_item.setTextAlignment(Qt.AlignCenter)
            self.records_table.setItem(row_count, 0, action_item)
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(0)
            bar.setTextVisible(True)
            bar.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            bar.setStyleSheet("""
                QProgressBar { border: none; text-align: left; background-color: transparent; }
                QProgressBar::chunk { background-color: #51cf66; }
            """)
            self.records_table.setCellWidget(row_count, 1, bar)
            self.records_table.setRowHeight(row_count, 25)
            self._sync_pull_rows[name] = {'row': row_count, 'total': int(total)}
            self.records_table.scrollToBottom()
            self._trim_history()
            info = self._sync_pull_rows[name]
        bar = self.records_table.cellWidget(info['row'], 1)
        if not bar or not isinstance(bar, QProgressBar):
            return
        total_locked = info['total'] or int(total)
        shown = min(int(received), total_locked)
        percent = max(0, min(100, int(shown / total_locked * 100))) if total_locked > 0 else 0
        bar.setValue(percent)
        display = os.path.basename(name)
        if len(display) > 25:
            display = display[:22] + "..."
        cur_m = shown / 1024 / 1024
        tot_m = total_locked / 1024 / 1024
        bar.setFormat(f"{act} {display} - {percent}% ({cur_m:.1f}/{tot_m:.1f}M)")

    @Slot(str, bool)
    def _on_sync_pull_done(self, name: str, ok: bool):
        """自同步拉取结束（接收端）：进度行移出钉住区，完成记录进入上方历史区流转。

        与旧版"文件名 - 完成"同款：动作"接收"、绿色完成 / 橙色失败。
        无进度行（文件极小/拉取立即失败）时同样新增完成/失败记录。
        """
        if name in self._sync_active_recvs:
            self._sync_active_recvs.discard(name)
            self._refresh_sync_state()
        act = I18n.tr('sync_transfer_receive')
        info = self._sync_pull_rows.pop(name, None)
        if info:
            self.records_table.removeRow(info['row'])   # 移出钉住区（进度条随行销毁）
        # 在钉住区之上插入完成记录，使其进入上方历史区流转
        pinned = self._pinned_count()
        insert_row = max(0, self.records_table.rowCount() - pinned)
        self.records_table.insertRow(insert_row)
        action_item = QTableWidgetItem(act)
        action_item.setTextAlignment(Qt.AlignCenter)
        self.records_table.setItem(insert_row, 0, action_item)
        display = os.path.basename(name)
        if len(display) > 25:
            display = display[:22] + "..."
        suffix = I18n.tr('sync_transfer_done') if ok else I18n.tr('sync_transfer_fail')
        status_item = QTableWidgetItem(f"{display} - {suffix}")
        status_item.setToolTip(f"{name} - {suffix}")  # 完整路径存入 tooltip，供导出使用
        status_item.setForeground(QColor("#51cf66") if ok else QColor("#ff922b"))
        self.records_table.setItem(insert_row, 1, status_item)
        self.records_table.scrollToBottom()
        self._trim_history()

    # ---- 远程文件进度条（淡蓝色，钉在已传输进度条下方） ----

    def _add_tcp_progress(self, session_key: str, count: int, total_bytes: int):
        """为一次"投递N个文件"新增一行淡蓝进度条。"""
        display = I18n.tr('clipboard_deliver_count', count=count)
        row_count = self.records_table.rowCount()
        self.records_table.insertRow(row_count)
        action_item = QTableWidgetItem(I18n.tr('clipboard_deliver'))
        action_item.setTextAlignment(Qt.AlignCenter)
        self.records_table.setItem(row_count, 0, action_item)

        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setValue(0)
        bar.setTextVisible(True)
        bar.setFormat(f"{display} - 0% (0/{(total_bytes / 1024 / 1024):.1f}M)")
        bar.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        bar.setStyleSheet("""
            QProgressBar { border: none; text-align: left; background-color: transparent; }
            QProgressBar::chunk { background-color: #74c0fc; }
        """)
        self.records_table.setCellWidget(row_count, 1, bar)
        self.records_table.setRowHeight(row_count, 25)
        self._clipboard_rows[session_key] = {'row': row_count, 'count': count,
                                             'meta_total': int(total_bytes),
                                             'remaining': count, 'ok_count': 0}
        self.records_table.scrollToBottom()
        self._trim_history()

    # ---- 私信文件接收进度（接收端；与投递接收同款淡蓝进度条，主线程调用） ----

    def chat_recv_progress(self, log_key: str, name: str, received: int, total: int):
        """私信文件接收进度：首次到达建行，其后就地更新（分母恒为 FILE_BEGIN 真实大小）。"""
        info = self._chat_recv_rows.get(log_key)
        if info is None:
            row_count = self.records_table.rowCount()
            self.records_table.insertRow(row_count)
            action_item = QTableWidgetItem(I18n.tr('clipboard_deliver'))
            action_item.setTextAlignment(Qt.AlignCenter)
            self.records_table.setItem(row_count, 0, action_item)
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(0)
            bar.setTextVisible(True)
            bar.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            bar.setStyleSheet("""
                QProgressBar { border: none; text-align: left; background-color: transparent; }
                QProgressBar::chunk { background-color: #74c0fc; }
            """)
            self.records_table.setCellWidget(row_count, 1, bar)
            self.records_table.setRowHeight(row_count, 25)
            self._chat_recv_rows[log_key] = {'row': row_count, 'total': int(total)}
            self.records_table.scrollToBottom()
            self._trim_history()
            info = self._chat_recv_rows[log_key]
        bar = self.records_table.cellWidget(info['row'], 1)
        if not bar or not isinstance(bar, QProgressBar):
            return
        total_locked = info['total'] or int(total)
        shown = min(int(received), total_locked) if total_locked > 0 else int(received)
        percent = max(0, min(100, int(shown / total_locked * 100))) if total_locked > 0 else 0
        bar.setValue(percent)
        display = os.path.basename(name)
        if len(display) > 25:
            display = display[:22] + "..."
        bar.setFormat(f"{I18n.tr('chat_title')} {display} - {percent}% "
                      f"({shown / 1024 / 1024:.1f}/{total_locked / 1024 / 1024:.1f}M)")

    def chat_recv_finished(self, log_key: str, name: str, ok: bool):
        """私信文件接收结束：进度行移出钉住区，转为历史记录（完成/失败）。"""
        info = self._chat_recv_rows.pop(log_key, None)
        if not info:
            return
        self.records_table.removeRow(info['row'])
        pinned = self._pinned_count()
        insert_row = max(0, self.records_table.rowCount() - pinned)
        self.records_table.insertRow(insert_row)
        action_item = QTableWidgetItem(I18n.tr('clipboard_deliver'))
        action_item.setTextAlignment(Qt.AlignCenter)
        self.records_table.setItem(insert_row, 0, action_item)
        display = os.path.basename(name)
        if len(display) > 25:
            display = display[:22] + "..."
        suffix = I18n.tr('chat_file_done') if ok else I18n.tr('chat_file_failed')
        status_item = QTableWidgetItem(f"{display} - {suffix}")
        status_item.setToolTip(f"{name} - {suffix}")
        # 完成用投递同款淡蓝（绿色是同步专用色，私信接收属投递语义）
        status_item.setForeground(QColor("#74c0fc") if ok else QColor("#ff922b"))
        self.records_table.setItem(insert_row, 1, status_item)
        self.records_table.scrollToBottom()
        self._trim_history()

    def _update_tcp_progress(self, session_key: str, received: int, total: int):
        """主线程更新淡蓝进度条（来自工作线程的排队信号）。

        与同步传输同一套：分母取信号 total（FILE_BEGIN 携带的真实大小，恒定），
        通知元数据大小（meta_total）与之相等，仅作兜底；已收字节从不超过分母。
        """
        info = self._clipboard_rows.get(session_key)
        if not info:
            return
        meta_total = info.get('meta_total') or 0
        if meta_total <= 0:
            return
        received = max(0, int(received))
        live_total = max(meta_total, int(total))
        if received > live_total:
            live_total = received   # 兜底：真实接收量超过一切已知分母时跟进
        # 同步驱动顶部胶囊的传输进度（当前传输态会话，且胶囊确在传输态时）
        if (self._capsule is not None and session_key == self._transfer_session
                and self._capsule.is_transferring()):
            self._capsule.set_progress(received, live_total)
        bar = self.records_table.cellWidget(info['row'], 1)
        if not bar or not isinstance(bar, QProgressBar):
            return
        shown = min(received, live_total)
        percent = max(0, min(100, int(shown / live_total * 100)))
        bar.setValue(percent)
        cur_m = shown / 1024 / 1024
        tot_m = live_total / 1024 / 1024
        bar.setFormat(f"{I18n.tr('clipboard_deliver_count', count=info['count'])} - {percent}% ({cur_m:.1f}/{tot_m:.1f}M)")

    def on_client_connected(self, client_id: str):
        """客户端连接"""
        self._add_record(client_id, "连接", "")
        self._update_clients_count()
    
    def on_client_disconnected(self, client_id: str):
        """客户端断开"""
        self._add_record(client_id, "断开", "")
        self._update_clients_count()
    
    def _update_clients_count(self):
        """更新连接数"""
        if self.is_host and self.server:
            with self.server._lock:
                count = len([c for c in self.server.clients.values() if c['authenticated']])
            # 主机端显示"已就绪 | 在线: X"，"已就绪"为绿色，其余为系统默认颜色
            self.status_label.setText(f'<span style="color: green;">{I18n.tr("status_ready")}</span> | {I18n.tr("online_count")}: {count}')
        self._refresh_sync_state()

    def _on_status_label_hover(self, enter: bool):
        """主机端连接数标签悬停：显示/隐藏连接端详情浮层"""
        if not self.is_host:
            return
        if enter:
            self._show_status_popup()
        else:
            self._hide_status_popup()

    def _status_popup_content(self) -> str:
        """生成主机端浮层的 HTML 内容：每行「昵称 IP    状态」两列对齐。

        用 HTML 表格实现：左列昵称为主、其后灰色小字 IP，状态右列右对齐；已认证
        连接端即在线（离线端由心跳超时踢出，不在连接表中），绿色圆点 + "在线"
        一眼可辨。无连接端时显示提示。
        """
        with self.server._lock:
            entries = [(cid, info) for cid, info in list(self.server.clients.items())
                       if info.get('authenticated')]
        if not entries:
            return I18n.tr('no_clients_connected')
        rows = []
        for cid, info in entries:
            ip = info.get('ip') or cid.split(':')[0]
            nick = nickname(info.get('end_id') or '')
            left = (f"<b>{nick}</b> <span style='color:#8a8a8a;'>{ip}</span>"
                    if nick else ip)
            rows.append(
                f"<tr><td style='padding-right: 24px;'>{left}</td>"
                f"<td align='right' style='white-space: nowrap;'>"
                f"<span style='color: #008000;'>●</span> "
                f"<span style='color: #008000;'>{I18n.tr('status_online')}</span></td></tr>"
            )
        return (f"<table style='margin: 0;'>{''.join(rows)}</table>")

    def _show_status_popup(self):
        """在连接数标签鼠标位置显示连接端详情浮层"""
        if not self.is_host or self.server is None:
            return
        if self._status_popup is None:
            # 作为主窗口的子控件（与同步界面 toast 完全一致的渲染方式），
            # 避免顶层窗口自带方形底板导致"圆角卡+方底"。
            self._status_popup = QLabel(self)
            pal = self.window().palette() if self.window() is not None else QApplication.palette()
            win_color = pal.color(QPalette.Window)
            luminance = win_color.red() * 0.299 + win_color.green() * 0.587 + win_color.blue() * 0.114
            if luminance > 128:  # 浅色主题
                bg, fg, border = QColor(255, 255, 255), QColor(34, 38, 42), QColor(140, 140, 146)
            else:  # 深色主题
                bg, fg, border = QColor(58, 60, 64), QColor(244, 244, 244), QColor(108, 108, 114)
            self._status_popup.setStyleSheet(
                f"QLabel {{"
                f"  background-color: {bg.name()};"
                f"  color: {fg.name()};"
                f"  border: 1px solid {border.name()};"
                f"  border-radius: 8px;"
                f"  padding: 8px 14px;"
                f"  font-size: 13px;"
                f"}}"
            )
            self._status_popup.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            self._status_popup.setTextFormat(Qt.RichText)
            # 浮层对鼠标事件透明，避免它抢走状态标签上的悬停/离开事件；
            # 否则浮层出现瞬间，状态标签收到 Leave → 浮层立即消失。
            self._status_popup.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            # 渐入渐出效果（子控件不能用 windowOpacity，需用 QGraphicsOpacityEffect）
            self._status_popup_effect = QGraphicsOpacityEffect()
            self._status_popup_effect.setOpacity(1.0)
            self._status_popup.setGraphicsEffect(self._status_popup_effect)
            self._status_popup_anim = QPropertyAnimation(self._status_popup_effect, b"opacity", self)
            self._status_popup_anim.setDuration(150)
            self._status_popup_anim.setEasingCurve(QEasingCurve.OutQuad)
            # 动画 finished 只连接一次（用 flag 区分渐入/渐出），避免 hide() 反复 append 连接
            self._status_popup_anim.finished.connect(self._on_status_popup_anim_finished)
        self._status_popup.setText(self._status_popup_content())
        self._status_popup.adjustSize()
        self._status_popup.raise_()
        # 固定定位：居中显示在"在线人数"状态标签下方（窗口内坐标，随窗口移动/缩放保持相对位置，
        # 且不受屏幕 DPI/缩放比例影响产生偏移）
        anchor = self.status_label.mapTo(self, self.status_label.rect().topLeft())
        x = anchor.x() + (self.status_label.width() - self._status_popup.width()) // 2
        # 昵称 + IP 两列后浮层可能宽于状态标签：居中会使 x 为负、左侧被窗口边线切断。
        # 夹回窗口内（左右各留 8px）。
        x = max(8, min(x, self.width() - self._status_popup.width() - 8))
        y = anchor.y() + self.status_label.height() + 6
        self._status_popup.move(x, y)
        # 停止未完成的关闭定时器（鼠标重新进入时取消即将的隐藏）
        if self._status_close_timer is not None and self._status_close_timer.isActive():
            self._status_close_timer.stop()
        # 若正在渐出，直接中断并回到完全不透明，便于立即反向渐入
        self._status_popup_anim.stop()
        self._status_popup_effect.setOpacity(1.0)
        self._status_fade_out = False
        if not self._status_popup.isVisible():
            self._status_popup.show()
            self._status_popup_anim.setStartValue(0.0)
            self._status_popup_anim.setEndValue(1.0)
            self._status_popup_anim.start()
        # 浮层可见期间启动 1 秒定时刷新（从字典缓冲读取重绘）
        if self._status_popup_refresh_timer is None:
            self._status_popup_refresh_timer = QTimer(self)
            self._status_popup_refresh_timer.setInterval(1000)
            self._status_popup_refresh_timer.timeout.connect(self._refresh_status_popup_from_buffer)
        self._status_popup_refresh_timer.start()

    def _refresh_status_popup_from_buffer(self):
        """前台定时刷新：从 server.clients 字典缓冲读取各连接端延迟并重绘浮层。
        
        后台各接收线程负责把延迟写入字典，本方法只读并重建浮层内容，
        将 GUI 重绘收敛为每秒一次，规避高连接数下高频信号触发重绘。
        """
        popup = self._status_popup
        if popup is None or not popup.isVisible():
            return
        popup.setText(self._status_popup_content())
        popup.adjustSize()

    def _on_status_popup_anim_finished(self):
        """浮层动画结束：仅当是渐出时真正隐藏（渐入结束不隐藏）"""
        if self._status_fade_out:
            self._status_fade_out = False
            self._status_popup.hide()

    def _hide_status_popup(self):
        """隐藏主机端连接端详情浮层（渐出后隐藏）。

        使用延迟定时器：鼠标短暂移出又立刻移入时不误隐藏，只有确认
        离开后才执行渐出，解决"移出移入呼不出面板"的问题。
        """
        if self._status_close_timer is None:
            self._status_close_timer = QTimer(self)
            self._status_close_timer.setSingleShot(True)
            self._status_close_timer.timeout.connect(self._do_hide_status_popup)
        # 重启延迟关闭计时器：极短防抖，光标扫过标签边缘不误收，又接近即时收起
        self._status_close_timer.start(100)

    def _do_hide_status_popup(self):
        """延迟确认后真正执行渐出隐藏"""
        popup = self._status_popup
        if popup is None or not popup.isVisible():
            return
        # 浮层将隐藏，停止 1 秒定时刷新，避免空转
        if self._status_popup_refresh_timer is not None:
            self._status_popup_refresh_timer.stop()
        anim = self._status_popup_anim
        effect = self._status_popup_effect
        if anim is not None and effect is not None:
            anim.stop()
            self._status_fade_out = True
            anim.setStartValue(effect.opacity())
            anim.setEndValue(0.0)
            anim.start()
        else:
            popup.hide()

    def eventFilter(self, obj, event):
        """事件过滤器：捕获主机端连接数标签的悬停事件（带防抖）"""
        if self.is_host and obj is self.status_label:
            etype = event.type()
            if etype == QEvent.Type.Enter:
                self._status_popup_hovered = True
                self._show_status_popup()
                return False
            elif etype == QEvent.Type.Leave:
                self._status_popup_hovered = False
                self._hide_status_popup()
                return False
        return super().eventFilter(obj, event)

    def _show_client_online(self):
        """重建连接端状态标签：在线指示由 mesh 数据面（同步状态）驱动。"""
        if self.is_host:
            return
        self._refresh_client_online()

    def _refresh_client_online(self):
        """连接端在线指示 = 同步（数据面 mesh）健康度，而非管理连接。

        控制面只连主机：主机离线进入静默待机时管理连接断开，但只要 mesh 数据面
        仍与任一网状对端直连（可交换文件状态），连接端依然"在线"（同步中）；
        仅当 mesh 全断（无任何可同步对端）才判"离线"。"""
        if self.is_host:
            return
        self._ensure_mesh_status_signals()
        mesh_ok = bool(self.client and self.client.mesh
                       and self.client.mesh.connected_end_ids())
        if mesh_ok:
            self.status_label.setText(
                f'<span style="color: green;">{I18n.tr("status_online")}</span>')
        else:
            self.status_label.setText(
                f'<span style="color: red;">{I18n.tr("status_offline")}</span>')
        self.status_label.setStyleSheet("")
        self._refresh_sync_state()

    def _has_sync_peer(self) -> bool:
        """是否存在可同步的在线对端（主机端=已认证连接端；连接端=mesh 直连对端）。"""
        if self.is_host:
            if not self.server:
                return False
            with self.server._lock:
                return any(c.get('authenticated')
                           for c in self.server.clients.values())
        mesh = getattr(self.client, 'mesh', None)
        return bool(mesh and mesh.connected_end_ids())

    @Slot()
    def _refresh_sync_state(self):
        """刷新文件列表操作栏的总体同步状态。

        等待中 = 仅本端在线（无对端可同步）；同步中 = 有在途的自同步发送/接收
        （收集模式下另计本端传输队列的在途 + 排队任务）；已同步 = 空闲。
        """
        file_list = getattr(self, 'file_list', None)
        if file_list is None:
            return
        if not self._has_sync_peer():
            state = 'waiting'
        elif self._sync_active_sends or self._sync_active_recvs:
            state = 'syncing'
        elif self._mode != "sync" and (
                self.transfer_queue.get_active_count()
                + self.transfer_queue.get_queue_size()
                + (1 if self._collect_recv_active() else 0)) > 0:
            # 收集模式没有 sync_ 会话：以本端传输队列（在途 + 排队）为准；
            # 对端上传到本端由网络线程直接落盘、不占队列，按接收进度行判定
            state = 'syncing'
        else:
            state = 'synced'
        self._apply_sync_state_debounced(state)

    def _apply_sync_state_debounced(self, state: str):
        """同步状态防抖：立即进入「同步中」，退出延迟 0.6s，避免图标频繁闪烁。"""
        if state == self._sync_state_shown:
            self._sync_state_pending = None
            self._sync_state_timer.stop()
            return
        if self._sync_state_shown is None or state == 'syncing':
            # 首次显示与开始同步都即时生效，保证反馈不延迟
            self._sync_state_timer.stop()
            self._sync_state_pending = None
            self._sync_state_shown = state
            file_list = getattr(self, 'file_list', None)
            if file_list is not None:
                file_list.set_sync_state(state)
            return
        # 退出「同步中」：挂起目标状态，0.6s 内若又回到同步中则取消回落
        self._sync_state_pending = state
        self._sync_state_timer.start()

    @Slot()
    def _flush_sync_state(self):
        """防抖超时：持续空闲满 0.6s 后才真正切换到退出状态。"""
        state = self._sync_state_pending
        self._sync_state_pending = None
        if not state or state == self._sync_state_shown:
            return
        file_list = getattr(self, 'file_list', None)
        if file_list is None:
            return
        self._sync_state_shown = state
        file_list.set_sync_state(state)

    def _collect_recv_active(self) -> bool:
        """收集模式是否有在途的文件接收（上传不经过本端传输队列）。"""
        return any(info.get('action') == '接收'
                   for info in self._transfer_rows.values())

    def _request_sync_state_refresh(self):
        """工作线程任务结束后请求刷新：排队回主线程执行，避免跨线程改 UI"""
        QMetaObject.invokeMethod(self, "_refresh_sync_state", Qt.QueuedConnection)

    def _ensure_mesh_status_signals(self):
        """连接 mesh 数据面上下线信号 → 刷新在线指示（同步状态驱动）。

        mesh 在认证成功后（connected.emit 前）即已创建，此处一次性接线，
        用 _mesh_status_wired 防重复连接。"""
        if self.is_host:
            return
        mesh = self.client.mesh if self.client else None
        if mesh is None or getattr(self, '_mesh_status_wired', False):
            return
        mesh.peer_connected.connect(self._refresh_client_online)
        mesh.peer_disconnected.connect(self._refresh_client_online)
        self._mesh_status_wired = True

    def _ensure_chat_wired(self):
        """mesh 上下线信号 → 私信面板（在线状态点 / 断线过期）。

        mesh 在认证成功后才创建，故在房间就绪点懒接线，用 _chat_wired 防重复。
        """
        mesh = self._mesh_of()
        if mesh is None or getattr(self, '_chat_wired', False):
            return
        mesh.peer_connected.connect(self.chat_panel.on_peer_connected)
        mesh.peer_disconnected.connect(self.chat_panel.on_peer_disconnected)
        self._chat_wired = True
        self.chat_panel._sync_peers()

    def on_connected(self):
        """连接成功"""
        if self.is_host:
            # 主机端显示"已就绪 | 在线: X"，"已就绪"为绿色，其余为系统默认颜色
            self.status_label.setText(f'<span style="color: green;">{I18n.tr("status_ready")}</span> | {I18n.tr("online_count")}: 0')
        else:
            # 连接端显示绿色"在线"（由 mesh 数据面 / 同步状态驱动）
            self._show_client_online()
            # 首次全量差异同步改由模式确认后触发（sync 模式下收到 MODE_RESP 自动上报）
            # 连接就绪：开启局域网剪切板分发 + 启动本端目录服务（复制端 serve 用）
            self._start_provider()
            self._room_ready = True
            self._apply_delivery_settings()
            # 去中心化房间发现：本连接端也是房间存活成员，认证后就绪即启动 UDP
            # 应答服务。只上报自身端点（自身 mgmt 端口 = 共享管理监听端口），绝不上报
            # 主机在线状态/地址；host 亲和由 mesh 既有回探机制负责。只要房间里任意
            # 一端存活应答，新端即可据此加入，消除"仅主机应答"的单点依赖。
            if self.responder is None:
                # 连接端应答时上报"本房间真主机"的 end_id（client.room_host_id()：当前
                # 已认证主机优先，主机离线时用受信引导端下发的线索），而非本端自身 id
                # ——否则宿主设备在创建里查"宿主即本机"永远不匹配，无法变"回归为主机"。
                # END_INFO 在 join 之后才到达，故用 provider 每次应答现行取。
                self.responder = RoomResponder(
                    self, host_id_provider=self.client.room_host_id,
                    endpoint_provider=self._local_endpoint,
                    peers_provider=self._mesh_peer_list,
                    has_password_provider=lambda: bool(getattr(self.client, 'password', '')))
                # 广播本端真实管理监听端口：reuse 下 9527 被占会顺延，写死 9527
                # 会让本端虽存活却无法被新端发现（单点盲区）。mgmt_port() 取实际绑定值。
                if self.responder.start(self.room_code, self.client.mgmt_port()):
                    self._add_record(f"发现服务 端口: {self.responder.discovery_port}", "启动", "")
            # 房间就绪：启动对端自发现（主机仅"介绍一次"，之后各端自发现自扩散）
            self._start_peer_discovery()
        
        # 房间就绪：mesh 已建，接私信上下线信号
        self._ensure_chat_wired()
        # 房间就绪：启用顶部拖拽放置区（快捷添加文件到当前同步列表/根目录）
        self._init_drop_zone()
        # 房间就绪：刷新总体同步状态（主机端无连接端 → 等待中）
        self._refresh_sync_state()

    # ========== 模式切换（同步/收集） ==========

    def _update_mode_label(self):
        """更新信息面板身份标签：本端昵称做主位，主机/连接端角色为灰色副标。"""
        role = I18n.tr('host_mode') if self.is_host else I18n.tr('client_mode')
        nick = nickname(UserConfig.get_end_id())
        role_html = f"<span style='color:#8a8a8a; font-size:11px;'>{role}</span>"
        if nick:
            self.mode_label.setText(
                f"<b style='font-size:14px;'>{nick}</b> {role_html}")
        else:
            self.mode_label.setText(f"<b>{role}</b>")

    def _mode_name(self, mode: str) -> str:
        """模式显示名（中文，用于日志记录）"""
        return I18n.tr('mode_sync') if mode == "sync" else I18n.tr('mode_collect')

    def on_mode_switch_clicked(self, target_mode: str):
        """模式切换卡片点击：主机端发起切换（由服务端判定能否执行）"""
        if not self.is_host or self.server is None:
            return
        if self.server.switch_mode(target_mode):
            # 乐观更新：气泡立即滑向目标侧，随后的切换中置灰持续到全部 ACK 到齐
            if hasattr(self, 'room_card'):
                self.room_card.set_mode(target_mode, animate=True)

    def on_server_mode_switching(self, new_mode: str):
        """主机端模式切换发起（等待连接端 ACK 期间）"""
        self._mode_switching = True
        # 切换中：置灰分段胶囊，等待全部连接端 ACK
        if self.is_host and hasattr(self, 'room_card'):
            self.room_card.set_switching(True)

    def on_server_mode_changed(self, old_mode: str, new_mode: str):
        """主机端模式切换完成（全部连接端确认后触发）"""
        self._mode_switching = False
        self._mode = new_mode
        self._update_mode_label()
        self._add_record(f"{self._mode_name(old_mode)} → {self._mode_name(new_mode)}", "系统")
        # 本端 UI 传输队列同步处理：收集转同步取消全部，同步转收集仅清空排队
        if new_mode == "sync":
            self.transfer_queue.cancel_all_tasks()
        else:
            with self.transfer_queue.lock:
                self.transfer_queue.queue.clear()
        # 切换完成：恢复分段胶囊可点击；若乐观动画未对齐目标（如被拒绝/异常），
        # 再以动画补位，避免打断进行中的气泡过渡
        if self.is_host and hasattr(self, 'room_card'):
            self.room_card.set_switching(False)
            if self.room_card.mode() != new_mode:
                self.room_card.set_mode(new_mode, animate=True)
        self._refresh_sync_state()

    def on_client_mode_changed(self, new_mode: str):
        """连接端模式变更（收到主机 MODE_RESP/MODE_SWITCH）"""
        self._mode = new_mode
        self._update_mode_label()
        # 本端 UI 传输队列同步处理：收集转同步取消全部，同步转收集仅清空排队
        if new_mode == "sync":
            self.transfer_queue.cancel_all_tasks()
        else:
            with self.transfer_queue.lock:
                self.transfer_queue.queue.clear()
        self._refresh_sync_state()

    def on_client_perm_changed(self, perm: str):
        """连接端权限变更（收到主机 PERM_UPDATE）：应用只读/读写 UI 状态

        - 只读：禁用添加/新建/复制/剪切/粘贴/重命名/删除等全部列表修改入口
          （_reject_readonly 提示 + 操作栏禁用），拖拽保存/右键保存不受限；
        - 读写：恢复全部操作。
        """
        self.file_list.set_readonly(perm == "ro")

    def on_perm_manage_clicked(self):
        """房间管理卡片「权限」按钮：打开权限管理面板（懒创建，非模态）"""
        if not self.is_host or self.server is None:
            return
        if self._perm_dialog is None:
            from ui.perm_dialog import PermManageDialog
            self._perm_dialog = PermManageDialog(self.server, self)
        self._perm_dialog.show()
        self._perm_dialog.raise_()
        self._perm_dialog.activateWindow()

    def _init_drop_zone(self):
        """创建屏顶放置条，启用「把文件/文件夹拖到屏幕顶部」快捷添加。

        放置条是独立置顶的 OLE drop-target：用户把文件拖到屏幕顶部时，系统派发
        dragEnterEvent，放置条随即展开 visible 胶囊；在胶囊上松手即加入同步列表
        （根目录即房间目录）。不依赖任何全局钩子。
        设置中关闭该功能后不再创建；已在显示时由 apply_drop_zone_enabled 移除。
        """
        if not UserConfig.get_drop_zone_enabled():
            return
        if self._drop_zone is not None:
            return
        from ui.drop_zone import DropZone
        self._drop_zone = DropZone(add_callback=self.file_list.add_files)
        # 同步窗口最小化时，由放置胶囊承接替换确认/复制进度/完成动画
        self.file_list.set_drop_zone(self._drop_zone)
        # 胶囊若已集成（或测试中注入），传入以便放置条避让悬浮胶囊
        capsule = getattr(self, "_capsule", None)
        self._drop_zone.set_capsule(capsule)
        self._drop_zone.show()

    def apply_drop_zone_enabled(self, enabled: bool):
        """应用「屏幕顶部快捷添加」开关：关闭时立即移除放置条，开启时在房间就绪后重建"""
        if not enabled:
            if self._drop_zone is not None:
                self._drop_zone.close()
                self._drop_zone = None
                self.file_list.set_drop_zone(None)
            return
        if self._room_ready:
            self._init_drop_zone()

    def _perform_full_sync(self):
        """连接端执行一次全量差异同步：上报本地文件列表给主机端仲裁

        初次加入、自动重连、手动同步、响应主机端 SYNC_REQUEST 均复用到此方法。
        主机端收到后做差异仲裁并回传同步结果（列表一致/补齐差异项）。
        """
        if not self.client or not self.client.authenticated:
            return
        from sync.file_manager import FileManager
        from pathlib import Path

        file_manager = FileManager(Path(self.room_folder))
        local_file_list = file_manager.get_file_list_for_sync()
        local_empty_dirs = file_manager.get_empty_directory_list()
        self._send_file_list_to_server(local_file_list, local_empty_dirs)
    
    def _send_file_list_to_server(self, file_list: list, empty_dirs: list = None):
        """发送文件列表给主机端
        
        Args:
            file_list: 文件列表，格式为 [{"filename": "test.txt", "size": 1024, "mtime": 1234567890.123}, ...]
            empty_dirs: 空目录列表，格式为 ["subdir1", "subdir1/subdir2", ...]

        注意：文件列表内容以 {"files": [...], "empty_dirs": [...]} 结构上报，
        让主机端能感知连接端的空目录并同步补建。
        """
        if not self.client or not self.client.authenticated:
            return
        
        # 发送文件列表响应消息（实际上是发送自己的文件列表）
        import json
        content = json.dumps({
            'files': file_list,
            'empty_dirs': empty_dirs or []
        }).encode('utf-8')
        
        from network.protocol import Protocol, MessageType
        message = Protocol.pack_message(MessageType.FILE_LIST_RESP, '', len(content), False, content)
        self.client.send_bytes(message)
        
        self._add_record(f"发送文件列表: {len(file_list)} 个文件", "发送")
    
    def on_auth_failed(self, message: str):
        """验证失败"""
        # 显示错误提示
        QMessageBox.critical(self, I18n.tr('auth_failed'), I18n.tr('auth_failed_msg', msg=message))

        # 关闭窗口（标记已确认，避免触发 closeEvent 的"确认离开"弹窗）
        self._close_confirmed = True
        self.close()
    
    def on_disconnected(self):
        """断开连接（含心跳超时判定离线）"""
        self._add_record("", I18n.tr('disconnected'), "")
        self._sync_active_sends.clear()
        self._sync_active_recvs.clear()
        if self.is_host:
            # 主机端统一显示红色"离线"；恢复默认样式以便下次"在线"绿色正常渲染
            self.status_label.setText(f'<span style="color: red;">{I18n.tr("status_offline")}</span>')
            self.status_label.setStyleSheet("")
        else:
            # 连接端：在线 = mesh 数据面（同步状态）。管理连接（仅连主机）断开不代表
            # 同步不可用，仅当 mesh 无任何可同步对端时才判"离线"。
            self._refresh_client_online()
        self._refresh_sync_state()

    def on_state_sync_done(self, has_diff: bool):
        """一轮端到端状态对比结束：仅在有差异时写日志（周期对账/建连自动补齐/
        手动轮次统一不弹全局通知，避免频繁打扰）。「列表一致」不再刷日志——
        对账每 20s 一轮，一致是常态，逐轮记录会淹没日志面板。"""
        if has_diff:
            self.add_log("同步", I18n.tr('manual_sync_diff'))

    def on_file_state_added(self, rel_path: str):
        """自同步拉取完成落盘：刷新文件列表（阶段 2）。"""
        self.file_list.refresh()

    def on_sync_requested(self):
        """收到主机端 SYNC_REQUEST：触发一次全量差异同步（仅连接端）

        阶段 4：同步模式 + 网状就绪 → 端到端对比（请求各网状对端状态并补齐）；
        无 mesh（旧版本混连/链路未就绪）时回退旧路径：上报列表由主机仲裁。
        """
        if self.is_host:
            return
        if self._mesh_sync_active():
            self.client.request_state_sync()
            return
        self._perform_full_sync()

    def on_sync_result(self, has_diff: bool):
        """收到主机端同步结果：仅在有差异时写日志（列表一致不打扰）"""
        if has_diff:
            self.add_log("同步", I18n.tr('manual_sync_diff'))
    
    def on_file_list_received(self, remote_file_list: list):
        """收到文件列表响应（连接端）
        
        Args:
            remote_file_list: 远程文件列表，格式为 [{"filename": "test.txt", "size": 1024, "mtime": 1234567890.123}, ...]
        """
        # 获取本地文件列表
        from sync.file_manager import FileManager
        from pathlib import Path
        
        file_manager = FileManager(Path(self.room_folder))
        local_file_list = file_manager.get_file_list_for_sync()
        
        # 对比文件列表，找出需要同步的文件
        files_to_request = self._compare_file_lists(local_file_list, remote_file_list)
        
        if files_to_request:
            self._add_record(f"需要同步 {len(files_to_request)} 个文件", "同步")
            
            # 将文件请求加入传输队列
            for filename in files_to_request:
                self._request_file_from_server(filename)
        else:
            self._add_record("无需同步", "同步")
    
    def _compare_file_lists(self, local_files: list, remote_files: list) -> list:
        """对比文件列表，找出需要请求的文件
        
        Args:
            local_files: 本地文件列表
            remote_files: 远程文件列表
        
        Returns:
            需要请求的文件名列表
        """
        # 创建本地文件字典（文件名 -> 文件信息）
        local_dict = {f['filename']: f for f in local_files}
        
        # 创建远程文件字典（文件名 -> 文件信息）
        remote_dict = {f['filename']: f for f in remote_files}
        
        # 找出需要请求的文件
        files_to_request = []
        
        for filename, remote_info in remote_dict.items():
            if filename not in local_dict:
                # 本地缺失的文件，需要请求
                files_to_request.append(filename)
            else:
                # 文件存在，比较大小和修改时间
                local_info = local_dict[filename]
                if remote_info['size'] != local_info['size']:
                    # 文件大小不同，需要同步（请求远程版本）
                    files_to_request.append(filename)
                elif remote_info['mtime'] > local_info['mtime']:
                    # 远程文件更新，需要请求
                    files_to_request.append(filename)
        
        return files_to_request
    
    def _request_file_from_server(self, filename: str):
        """从服务器请求文件（加入传输队列）
        
        Args:
            filename: 文件名（相对路径）
        """
        if not self.client:
            return
        
        # 添加到传输队列
        self.transfer_queue.add_task(
            'file_request',
            self._do_request_file,
            filename,
            filename
        )
    
    def _do_request_file(self, stop_event: threading.Event, filename: str):
        """实际执行：请求文件
        
        Args:
            stop_event: 停止标志
            filename: 文件名（相对路径）
        """
        # 检查是否需要停止
        if stop_event.is_set():
            return
        
        # 请求文件
        if self.client and self.client.authenticated:
            self.client.request_file(filename)
    
    def on_network_error(self, error: str):
        """网络错误"""
        self.add_log("错误", error)
    
    def _copy_room_code(self, event):
        """复制房间号到剪贴板"""
        clipboard = QApplication.clipboard()
        clipboard.setText(self.room_code)

        # 显示提示
        self.room_label.setToolTip(I18n.tr('copied'))
        QTimer.singleShot(2000, lambda: self.room_label.setToolTip(I18n.tr('click_to_copy_room')))

    def _get_local_ip_display(self) -> str:
        """获取本机IP地址并格式化显示"""
        import socket
        try:
            # 创建临时socket获取本机IP
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            local_ip = s.getsockname()[0]
            s.close()
            return f"{I18n.tr('ip_prefix')}{local_ip}"
        except Exception:
            return I18n.tr('ip_unknown')

    def _copy_ip_address(self, event):
        """复制IP地址到剪贴板"""
        import socket
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            local_ip = s.getsockname()[0]
            s.close()

            clipboard = QApplication.clipboard()
            clipboard.setText(local_ip)

            # 显示提示
            self.ip_label.setToolTip(I18n.tr('copied'))
            QTimer.singleShot(2000, lambda: self.ip_label.setToolTip(I18n.tr('click_to_copy_ip')))
        except Exception:
            pass
    
    def on_file_receive_start(self, filename: str, file_size: int):
        """开始接收远程文件（线程安全）"""
        # 使用 QMetaObject.invokeMethod 确保在主线程执行
        QMetaObject.invokeMethod(self, "_do_file_receive_start", Qt.QueuedConnection,
                                 Q_ARG(str, filename), Q_ARG('qlonglong', file_size))
    
    @Slot(str, 'qlonglong')
    def _do_file_receive_start(self, filename: str, file_size: int):
        """实际执行：开始接收远程文件

        Args:
            filename: 文件名（相对路径）
            file_size: 文件大小（字节）
        """
        # 标记文件正在同步，避免循环同步
        file_path = str(self.room_folder / filename)
        self.file_list.mark_syncing(file_path)

        # 清除取消标记，让新接收能添加新进度条
        self._cancelled_transfers.discard(filename)

        # 所有文件都显示进度条（统一逻辑）
        # 如果已有同名进度行（可能是发送进度残留），重置为接收进度行
        if filename in self._transfer_rows:
            transfer_info = self._transfer_rows[filename]
            row = transfer_info['row']
            # 更新操作列为"接收"
            action_item = self.records_table.item(row, 0)
            if action_item:
                action_item.setText("接收")
            # 重置信息列为"接收 文件名"
            from pathlib import Path
            display_name = Path(filename).name
            if len(display_name) > 25:
                display_name = display_name[:22] + "..."
            info_item = self.records_table.item(row, 1)
            if info_item:
                info_item.setText(f"接收 {display_name}")
            # 更新传输信息
            transfer_info['action'] = '接收'
            transfer_info['target_ip'] = ''
        else:
            # 在表格中添加进度行（接收）
            self._add_transfer_progress(filename, 0, 0, "接收")
        # 收集模式：接收在途 → 总体状态「同步中」
        self._refresh_sync_state()
    
    def on_file_receive_progress(self, filename: str, current: int, total: int):
        """文件接收进度（线程安全）"""
        # 使用 QMetaObject.invokeMethod 确保在主线程执行
        QMetaObject.invokeMethod(self, "_do_file_receive_progress", Qt.QueuedConnection,
                                 Q_ARG(str, filename), Q_ARG(int, current), Q_ARG(int, total))
    
    @Slot(str, int, int)
    def _do_file_receive_progress(self, filename: str, current: int, total: int):
        """实际执行：更新文件接收进度"""
        self._update_transfer_progress(filename, current, total)
    
    def on_remote_file_received(self, filename: str):
        """收到远程文件（线程安全）"""
        # 使用 QMetaObject.invokeMethod 确保在主线程执行
        QMetaObject.invokeMethod(self, "_do_remote_file_received", Qt.QueuedConnection,
                                 Q_ARG(str, filename))
    
    @Slot(str)
    def _do_remote_file_received(self, filename: str):
        """实际执行：收到远程文件"""
        # 取消同步标记
        file_path = str(self.room_folder / filename)
        self.file_list.unmark_syncing(file_path)

        # 更新进度为完成
        self._finish_transfer_progress(filename)

        # 刷新文件列表（不会触发同步信号）
        self.file_list.refresh()

        # 只有当没有其他文件正在同步时，才重建状态为"在线"
        if not self._transfer_rows:
            if self.is_host:
                self._update_clients_count()
            else:
                self._show_client_online()
        self._refresh_sync_state()

    def on_remote_file_cancelled(self, filename: str):
        """远程文件接收被取消（线程安全）"""
        QMetaObject.invokeMethod(self, "_do_remote_file_cancelled", Qt.QueuedConnection,
                                 Q_ARG(str, filename))

    @Slot(str)
    def _do_remote_file_cancelled(self, filename: str):
        """实际执行：远程文件接收被取消"""
        # 取消同步标记
        file_path = str(self.room_folder / filename)
        self.file_list.unmark_syncing(file_path)

        # 标记进度条为"已取消"并清理占位
        self._cancel_transfer_progress(filename)

        # 刷新文件列表
        self.file_list.refresh()

        # 只有当没有其他文件正在同步时，才重建状态为"在线"（连接端）
        if not self._transfer_rows:
            if self.is_host:
                self._update_clients_count()
            else:
                self._show_client_online()
        self._refresh_sync_state()
    
    def on_remote_file_deleted(self, filename: str):
        """远程文件已删除（线程安全）"""
        # 使用 QMetaObject.invokeMethod 确保在主线程执行
        QMetaObject.invokeMethod(self, "_do_remote_file_deleted", Qt.QueuedConnection,
                                 Q_ARG(str, filename))
    
    @Slot(str)
    def _do_remote_file_deleted(self, filename: str):
        """实际执行：远程文件已删除"""
        # 刷新文件列表
        self.file_list.refresh()
        
        from pathlib import Path
        self._add_record(Path(filename).name, "删除", "")
        # 只有当没有其他文件正在同步时，才重建状态为"在线"（连接端）
        if not self._transfer_rows:
            if self.is_host:
                self._update_clients_count()
            else:
                self._show_client_online()
    
    def on_file_send_progress(self, filename: str, current: int, total: int):
        """主机端发送文件进度（线程安全）"""
        # 使用 QMetaObject.invokeMethod 确保在主线程执行
        QMetaObject.invokeMethod(self, "_do_file_send_progress", Qt.QueuedConnection,
                                 Q_ARG(str, filename), Q_ARG(int, current), Q_ARG(int, total))
    
    @Slot(str, int, int)
    def _do_file_send_progress(self, filename: str, current: int, total: int):
        """实际执行：更新发送进度

        Args:
            filename: 文件名（相对路径）
            current: 当前已发送的KB数
            total: 总KB数
        """
        # 忽略已取消传输的残留进度信号
        if filename in self._cancelled_transfers:
            return

        # 所有文件都显示进度条（统一逻辑）
        if filename not in self._transfer_rows:
            self._add_transfer_progress(filename, current, total, "发送")
            # 收集模式下任务也可能由主机转发/连接端上传入队（不经过本窗口的
            # 入队点）：首个进度到达即点亮「同步中」，收尾由队列空闲回调负责
            self._refresh_sync_state()
        else:
            # 更新进度
            self._update_transfer_progress(filename, current, total)
    
    def on_file_sent(self, filename: str):
        """主机端发送文件完成（线程安全）"""
        # 使用 QMetaObject.invokeMethod 确保在主线程执行
        QMetaObject.invokeMethod(self, "_do_file_sent", Qt.QueuedConnection,
                                 Q_ARG(str, filename))
    
    @Slot(str)
    def _do_file_sent(self, filename: str):
        """实际执行：发送文件完成"""
        # 完成进度条（发送）
        self._finish_transfer_progress(filename, "发送")
        # 只有当没有其他文件正在同步时，才重建状态为"在线"（连接端）
        if not self._transfer_rows:
            if self.is_host:
                self._update_clients_count()
            else:
                self._show_client_online()

    def on_file_forward_progress(self, target_ip: str, filename: str, current: int, total: int):
        """主机端转发文件进度（线程安全）"""
        # 使用 QMetaObject.invokeMethod 确保在主线程执行
        QMetaObject.invokeMethod(self, "_do_file_forward_progress", Qt.QueuedConnection,
                                 Q_ARG(str, target_ip), Q_ARG(str, filename), Q_ARG(int, current), Q_ARG(int, total))

    @Slot(str, str, int, int)
    def _do_file_forward_progress(self, target_ip: str, filename: str, current: int, total: int):
        """实际执行：更新转发进度

        Args:
            target_ip: 目标IP地址
            filename: 文件名（相对路径）
            current: 当前已发送的KB数
            total: 总KB数
        """
        # 忽略已取消传输的残留进度信号
        # 使用复合键 client_id:filename 来判断是否已取消
        # 但这里只有 target_ip，所以需要构建复合键（但这可能不准确）
        # 暂时使用 filename 判断
        if filename in self._cancelled_transfers:
            return

        # 所有文件都显示进度条（统一逻辑）
        # 使用复合键来区分不同目标的转发
        transfer_key = f"{target_ip}:{filename}"
        if transfer_key not in self._transfer_rows:
            self._add_transfer_progress(filename, current, total, "发送", target_ip)
            # 转发任务同样由队列驱动：首个进度到达即刷新（收集模式）
            self._refresh_sync_state()
        else:
            # 更新进度
            self._update_transfer_progress(filename, current, total, target_ip)

    def on_file_forward_sent(self, target_ip: str, filename: str):
        """主机端转发文件完成（线程安全）"""
        QMetaObject.invokeMethod(self, "_do_file_forward_sent", Qt.QueuedConnection,
                                 Q_ARG(str, target_ip), Q_ARG(str, filename))

    def on_file_forward_cancelled(self, target_ip: str, filename: str):
        """主机端转发文件被取消（线程安全）"""
        QMetaObject.invokeMethod(self, "_do_file_forward_cancelled", Qt.QueuedConnection,
                                 Q_ARG(str, target_ip), Q_ARG(str, filename))

    @Slot(str, str)
    def _do_file_forward_cancelled(self, target_ip: str, filename: str):
        """实际执行：主机端转发文件被取消，清理对应转发进度条（ip:filename 复合键）"""
        self._cancel_transfer_progress(filename, target_ip)

    @Slot(str, str)
    def _do_file_forward_sent(self, target_ip: str, filename: str):
        """实际执行：转发文件完成"""
        self._finish_transfer_progress(filename, "发送", target_ip)
        # 只有当没有其他文件正在同步时，才重建状态为"在线"（连接端）
        if not self._transfer_rows:
            if self.is_host:
                self._update_clients_count()
            else:
                self._show_client_online()

    def on_remote_file_renamed(self, old_name: str, new_name: str):
        """远程文件已重命名（线程安全）"""
        # 使用 QMetaObject.invokeMethod 确保在主线程执行
        QMetaObject.invokeMethod(self, "_do_remote_file_renamed", Qt.QueuedConnection,
                                 Q_ARG(str, old_name), Q_ARG(str, new_name))
    
    @Slot(str, str)
    def _do_remote_file_renamed(self, old_name: str, new_name: str):
        """实际执行：远程文件已重命名"""
        # 刷新文件列表
        self.file_list.refresh()
        
        self._add_record(f"{old_name} → {new_name}", I18n.tr("log_change"), "")
        # 只有当没有其他文件正在同步时，才重建状态为"在线"（连接端）
        if not self._transfer_rows:
            if self.is_host:
                self._update_clients_count()
            else:
                self._show_client_online()
    
    def on_remote_dir_created(self, dirname: str):
        """远程目录已创建（线程安全）"""
        # 使用 QMetaObject.invokeMethod 确保在主线程执行
        QMetaObject.invokeMethod(self, "_do_remote_dir_created", Qt.QueuedConnection,
                                 Q_ARG(str, dirname))
    
    @Slot(str)
    def _do_remote_dir_created(self, dirname: str):
        """实际执行：远程目录已创建"""
        # 刷新文件列表
        self.file_list.refresh()
        
        from pathlib import Path
        self._add_record(Path(dirname).name, "创建目录", "")
        # 只有当没有其他文件正在同步时，才重建状态为"在线"（连接端）
        if not self._transfer_rows:
            if self.is_host:
                self._update_clients_count()
            else:
                self._show_client_online()
    
    def _add_record(self, content: str, action: str, status: str = ""):
        """添加同步记录
        
        Args:
            content: 内容（文件名/IP等）
            action: 操作（连接、添加、删除等）
            status: 状态/进度（可选）
        """
        from pathlib import Path
        
        # 组合内容和状态
        display_text = content
        if status:
            display_text = f"{content} - {status}"
        
        # 截断显示文本
        if len(display_text) > 40:
            display_text = display_text[:37] + "..."
        
        # 添加新行：普通记录插在活动进度行"钉住区"之上，保证进度行始终位于表格底部
        pinned = self._pinned_count()
        row_count = max(0, self.records_table.rowCount() - pinned)
        self.records_table.insertRow(row_count)
        
        # 操作
        action_item = QTableWidgetItem(action)
        action_item.setTextAlignment(Qt.AlignCenter)
        self.records_table.setItem(row_count, 0, action_item)
        
        # 内容
        content_item = QTableWidgetItem(display_text)
        # 完整内容存入 tooltip，供导出时使用
        full_text = f"{content} - {status}" if status else content
        content_item.setToolTip(full_text)
        self.records_table.setItem(row_count, 1, content_item)
        
        # 滚动到底部
        self.records_table.scrollToBottom()
        
        # 只裁剪顶部历史记录，活动进度行"钉住区"始终不被裁剪
        self._trim_history()

    def _export_log(self):
        """导出传输日志到文件"""
        from datetime import datetime
        from PySide6.QtWidgets import QFileDialog

        # 生成默认文件名：日志[当前日期和时间].txt
        now = datetime.now()
        default_name = f"日志[{now.strftime('%Y-%m-%d %H-%M-%S')}].txt"

        # 弹出保存对话框
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            I18n.tr('export_log'),
            default_name,
            "文本文件 (*.txt);;所有文件 (*)"
        )

        if not file_path:
            return  # 用户取消

        try:
            # 收集表格内容
            lines = []
            # 日志文件第一行写入完整串号（名称.版本号.串号）
            lines.append(Config.APP_SERIAL_FULL)
            # 第二行写入导出时间（精确到秒，无标题）
            lines.append(now.strftime('%Y-%m-%d %H:%M:%S'))
            # 本端角色、房间号与房间内部编号：排障时用于区分是哪一端导出的日志。
            # 房间号是六位数字（用户可见）；房间内部编号用于校验同号房间是否仍是
            # 之前那一间（换实例后缓存需要重新对齐），两者概念不同，不能混用。
            lines.append(f"角色: {'主机端' if self.is_host else '连接端'}")
            lines.append(f"房间号: {self.room_code}")
            room_rid = ''
            try:
                if self.is_host and self.server is not None:
                    rid = getattr(self.server, '_room_instance_id', '') or ''
                    if not rid and hasattr(self.server, 'ensure_room_instance_id'):
                        rid = self.server.ensure_room_instance_id()
                    room_rid = str(rid or '')
                elif not self.is_host and self.client is not None:
                    room_rid = str(getattr(self.client, 'room_instance_id', '') or '')
            except Exception:
                room_rid = ''
            if room_rid:
                lines.append(f"房间内部编号: {room_rid}")
            for row in range(self.records_table.rowCount()):
                action_item = self.records_table.item(row, 0)
                info_item = self.records_table.item(row, 1)

                action = action_item.text() if action_item else ""
                # 优先使用 tooltip（完整内容），没有则回退到显示文本
                info = info_item.toolTip() if info_item and info_item.toolTip() else (info_item.text() if info_item else "")

                # 格式化为一行
                lines.append(f"{action}\t{info}")

            # 追加隐藏日志（广播文件等）
            for log_type, message in self._hidden_logs:
                lines.append(f"{log_type}\t{message}")

            # 写入文件
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write('\n'.join(lines))

            self._add_record(f"日志已导出: {file_path}", "导出")

        except Exception as e:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.warning(self, I18n.tr('export_log'), f"导出失败: {e}")

    def _add_transfer_progress(self, filename: str, current: int, total: int, action: str = "接收", target_ip: str = ""):
        """添加传输进度行（使用进度条控件）

        Args:
            filename: 文件名（相对路径）
            current: 当前进度（KB）
            total: 总大小（KB）
            action: 操作类型（"发送" / "接收"）
            target_ip: 目标IP（可选，用于转发时显示）
        """
        from pathlib import Path

        # 截断文件名
        display_name = Path(filename).name
        if len(display_name) > 25:
            display_name = display_name[:22] + "..."

        # 构建显示文本（开始状态）
        if target_ip:
            display_text = f"发送至 {target_ip} {display_name}"
        else:
            display_text = f"{action} {display_name}"

        # 添加新行：同步进度行插在投递进度行（最底部钉住区）之上，
        # 使钉住区顺序恒为"同步在上、投递在下"
        row_count = max(0, self.records_table.rowCount() - self._delivery_count())
        self.records_table.insertRow(row_count)

        # 操作
        action_item = QTableWidgetItem(action)
        action_item.setTextAlignment(Qt.AlignCenter)
        self.records_table.setItem(row_count, 0, action_item)

        # 创建进度条控件
        progress_bar = QProgressBar()
        progress_bar.setRange(0, 100)
        progress_bar.setValue(0)
        progress_bar.setTextVisible(True)  # 显示百分比文本
        progress_bar.setFormat(f"{display_text} - %p%")  # 显示"文件名 - 百分比%"
        progress_bar.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)  # 文本左对齐
        
        # 设置进度条样式（绿色填充，背景透明）
        progress_bar.setStyleSheet("""
            QProgressBar {
                border: none;
                text-align: left;
                background-color: transparent;
            }
            QProgressBar::chunk {
                background-color: #51cf66;
            }
        """)

        # 设置进度条到表格的第二列
        self.records_table.setCellWidget(row_count, 1, progress_bar)

        # 调整行高以适应进度条
        self.records_table.setRowHeight(row_count, 25)

        # 构建复合键（如果有目标IP，使用复合键；否则使用文件名）
        transfer_key = f"{target_ip}:{filename}" if target_ip else filename

        # 记录行号和传输信息（用于后续更新）
        self._transfer_rows[transfer_key] = {
            'row': row_count,
            'action': action,
            'target_ip': target_ip,
            'filename': filename
        }

        # 滚动到底部，并裁剪历史区、校正钉住区行号
        self.records_table.scrollToBottom()
        self._trim_history()

    def _update_transfer_progress(self, filename: str, current: int, total: int, target_ip: str = ""):
        """更新传输进度（更新进度条控件）

        Args:
            filename: 文件名（相对路径）
            current: 当前已传输的KB数
            total: 总KB数
            target_ip: 目标IP（可选，用于转发时显示）
        """
        # 构建复合键（如果有目标IP，使用复合键；否则使用文件名）
        transfer_key = f"{target_ip}:{filename}" if target_ip else filename

        # 忽略已取消传输的残留进度信号
        if transfer_key in self._cancelled_transfers:
            return

        if transfer_key in self._transfer_rows:
            transfer_info = self._transfer_rows[transfer_key]
            row = transfer_info['row']
            action = transfer_info['action']

            # 获取进度条控件
            progress_bar = self.records_table.cellWidget(row, 1)
            if progress_bar and isinstance(progress_bar, QProgressBar):
                # 计算进度百分比
                progress_percent = int(current / total * 100) if total > 0 else 0

                # 截断文件名
                from pathlib import Path
                display_name = Path(filename).name
                if len(display_name) > 25:
                    display_name = display_name[:22] + "..."

                # 更新进度条的值
                progress_bar.setValue(progress_percent)

                # 更新进度条的文本格式（显示文件名 + 百分比 + 大小）
                # current 和 total 已经是 KB 单位
                current_mb = current / 1024
                total_mb = total / 1024
                if total_mb >= 1:
                    progress_bar.setFormat(f"{display_name} - {progress_percent}% ({current_mb:.1f}/{total_mb:.1f}M)")
                else:
                    progress_bar.setFormat(f"{display_name} - {progress_percent}% ({current}/{total}K)")
    
    def _finish_transfer_progress(self, filename: str, action: str = "接收", target_ip: str = ""):
        """完成传输进度（移除进度条，显示完成状态）

        Args:
            filename: 文件名（相对路径）
            action: 操作类型（"发送" / "接收"）
            target_ip: 目标IP（可选，用于转发时显示）
        """
        from pathlib import Path
        display_name = Path(filename).name
        if len(display_name) > 25:
            display_name = display_name[:22] + "..."

        # 构建复合键（如果有目标IP，使用复合键；否则使用文件名）
        transfer_key = f"{target_ip}:{filename}" if target_ip else filename

        # 清理取消标记（传输完成，不再需要抑制残留信号）
        self._cancelled_transfers.discard(transfer_key)

        if transfer_key in self._transfer_rows:
            # 有进度行：直接从钉住区移除该行（进度条随行销毁，安全不复用）
            row = self._transfer_rows[transfer_key]['row']
            del self._transfer_rows[transfer_key]
            self.records_table.removeRow(row)
            # 注意：不在此处 reindex。完成记录 insertRow 会再次移动进度行，
            # 须由末尾 _trim_history 里的 reindex 在 insert 完成后统一校正。此处过早校正会被 insert 破坏。
        # else: 无进度行（文件传输很快），直接新增完成记录，无需移除

        # 构建完成文本
        if target_ip:
            display_text = f"发送至 {target_ip} {display_name} - 完成"
            full_text = f"发送至 {target_ip} {filename} - 完成"
        else:
            display_text = f"{display_name} - 完成"
            full_text = f"{filename} - 完成"

        # 在钉住区之上插入完成记录，使其进入上方历史区流转
        pinned = self._pinned_count()
        insert_row = max(0, self.records_table.rowCount() - pinned)
        self.records_table.insertRow(insert_row)

        # 操作列
        action_item = QTableWidgetItem(action)
        action_item.setTextAlignment(Qt.AlignCenter)
        self.records_table.setItem(insert_row, 0, action_item)

        # 信息列（绿色完成状态）
        status_item = QTableWidgetItem(display_text)
        status_item.setToolTip(full_text)  # 完整路径存入 tooltip，供导出使用
        status_item.setForeground(QColor("#51cf66"))
        self.records_table.setItem(insert_row, 1, status_item)

        # 滚动到底部
        self.records_table.scrollToBottom()

        # 只裁剪顶部历史记录，钉住区永不裁剪
        self._trim_history()

    def _pinned_count(self):
        """返回当前钉在表格底部的活动进度行数量。

        所有 _transfer_rows / _sync_pull_rows / _clipboard_rows / _send_rows
        / _chat_recv_rows 中的条目都是活动进度行（完成/取消即 del），恒位于表格
        底部，故以其条目总数作为钉住区行数。
        """
        return (len(self._transfer_rows) + len(self._sync_pull_rows)
                + len(self._clipboard_rows) + len(self._send_rows)
                + len(self._chat_recv_rows))

    def _delivery_count(self):
        """投递进度行数（接收 + 发送 + 私信接收），恒位于同步进度行下方的最底部区。"""
        return (len(self._clipboard_rows) + len(self._send_rows)
                + len(self._chat_recv_rows))

    def _reindex_block(self):
        """将钉住区所有行号校正为与表格实际位置精确对齐。

        钉住区自底部向上为：投递进度行（最底部）、同步进度行（其上）。
        不移动任何控件，仅更新字典中的行号：按相对顺序映射，配合插入位置
        控制维持"活动进度行恒在底部、控件永不复用"的安全不变量。
        """
        rc = self.records_table.rowCount()
        n_del = (len(self._clipboard_rows) + len(self._send_rows)
                 + len(self._chat_recv_rows))
        base_del = rc - n_del
        base_sync = base_del - len(self._transfer_rows) - len(self._sync_pull_rows)
        # 投递区（最底部）：剪贴板接收行、发送行、私信接收行混合，按当前物理顺序统一映射
        ordered = sorted(
            [(info['row'], 'c', key) for key, info in self._clipboard_rows.items()]
            + [(info['row'], 's', key) for key, info in self._send_rows.items()]
            + [(info['row'], 'r', key) for key, info in self._chat_recv_rows.items()])
        for i, (_, kind, key) in enumerate(ordered):
            if kind == 'c':
                self._clipboard_rows[key]['row'] = base_del + i
            elif kind == 's':
                self._send_rows[key]['row'] = base_del + i
            else:
                self._chat_recv_rows[key]['row'] = base_del + i
        # 同步区：位于投递区之上（同步发送行与自同步接收行混合，按物理顺序统一映射）
        sync_ordered = sorted(
            [(info['row'], 't', key) for key, info in self._transfer_rows.items()]
            + [(info['row'], 'p', key) for key, info in self._sync_pull_rows.items()])
        for i, (_, kind, key) in enumerate(sync_ordered):
            if kind == 't':
                self._transfer_rows[key]['row'] = base_sync + i
            else:
                self._sync_pull_rows[key]['row'] = base_sync + i

    def _trim_history(self, cap: int = 100):
        """只裁剪顶部"历史记录"区，钉住区（同步 + 投递进度行）永不裁剪。

        removeRow(0) 会让整表行号下移，因此裁剪后统一 _reindex_block 校正
        全部钉住行号。
        """
        while self.records_table.rowCount() - self._pinned_count() > cap:
            # 活动进度行恒在底部，此处行号0必为历史记录，不会误删钉住行
            self.records_table.removeRow(0)
        self._reindex_block()

    @Slot(str, str)
    def add_log(self, log_type: str, message: str):
        """添加日志（兼容旧代码）"""
        # 广播文件日志不在表格中显示，但会保留在隐藏日志中供导出
        # 自同步拉取完成/开始与传输行内容重复，同样只进导出、不占日志列表
        if (message.startswith("广播文件:")
                or message.startswith("自同步拉取完成")
                or "开始拉取" in message):
            self._hidden_logs.append((log_type, message))
            return
        self._add_record(message, log_type, "")
    
    @Slot(str)
    def on_cancel_transfer(self, rel_path: str):
        """取消文件传输（删除/重命名前调用，避免 Windows 文件锁）"""
        self.transfer_queue.cancel_tasks_by_filename(rel_path)
        # 清理发送进度条占位，避免再次发送同名文件时复用旧的进度条
        self._cancel_transfer_progress(rel_path)

    def _cancel_transfer_progress(self, filename: str, target_ip: str = ""):
        """取消/失败传输进度条，使其进入上方历史区流转（不再钉在底部）

        Args:
            filename: 文件名（相对路径）
            target_ip: 目标IP（可选，用于转发时显示）
        """
        from pathlib import Path

        # 构建复合键（如果有目标IP，使用复合键；否则使用文件名）
        transfer_key = f"{target_ip}:{filename}" if target_ip else filename

        if transfer_key in self._transfer_rows:
            transfer_info = self._transfer_rows[transfer_key]
            row = transfer_info['row']
            action = transfer_info.get('action', '接收')

            display_name = Path(filename).name
            if len(display_name) > 25:
                display_name = display_name[:22] + "..."

            # 移除钉住行（进度条随行销毁，不复用），使其离开底部钉住区
            del self._transfer_rows[transfer_key]
            self.records_table.removeRow(row)
            # 不在此处 reindex：由末尾 _trim_history 在插入"已取消"记录后统一校正，
            # 避免过早校正被后续 insert 破坏。

            # 在钉住区之上插入"已取消"记录，使其进入上方历史区流转
            pinned = self._pinned_count()
            insert_row = max(0, self.records_table.rowCount() - pinned)
            self.records_table.insertRow(insert_row)

            action_item = QTableWidgetItem(action)
            action_item.setTextAlignment(Qt.AlignCenter)
            self.records_table.setItem(insert_row, 0, action_item)

            # 信息列为橙色取消状态
            status_item = QTableWidgetItem(f"{display_name} - 已取消")
            status_item.setToolTip(f"{filename} - 已取消")  # 完整路径存入 tooltip，供导出使用
            status_item.setForeground(QColor("#ff922b"))
            self.records_table.setItem(insert_row, 1, status_item)

            # 滚动到底部，并只裁剪顶部历史区（钉住区仍不受影响）
            self.records_table.scrollToBottom()
            self._trim_history()

        # 标记为已取消，过滤残留进度信号（同时登记 filename 与复合键，兼容历史遗留判断）
        self._cancelled_transfers.add(filename)
        self._cancelled_transfers.add(transfer_key)

    # ---- 去中心化分发链路（阶段 1）----

    # ---- 去中心化对端发现（主机仅"介绍一次"，之后各端自发现自扩散） ----

    def _mesh_of(self):
        """本端网状管理器（主机/连接端统一入口）。"""
        if self.is_host:
            return self.server.mesh if self.server else None
        return self.client.mesh if self.client else None

    def _local_endpoint(self) -> dict:
        """本端端点（含管理端口），供发现应答与对端清单携带。"""
        mesh = self._mesh_of()
        if mesh is None or not mesh.mesh_port:
            return {}
        ep = mesh.endpoint.to_dict()
        if self.is_host:
            ep['mgmt_port'] = self.server.port if self.server else 0
        else:
            ep['mgmt_port'] = self.client.mgmt_port() if self.client else 0
        return ep

    def _mesh_peer_list(self) -> list:
        """本端已知网状对端清单（发现应答附带下发，实现互介绍自扩散）。"""
        mesh = self._mesh_of()
        return mesh.peer_list() if mesh else []

    def _tcp_discovery_targets(self) -> list:
        """需 TCP 定向查询的 IP：主机地址 + 网状已知对端 IP（跨网段/UDP 不可达靠此换清单）。"""
        ips = []
        ha = getattr(self, 'host_address', '') or ''
        if ha:
            ips.append(ha)
        mesh = self._mesh_of()
        if mesh is not None:
            for ep in mesh.peer_list():
                if ep.get('ip'):
                    ips.append(ep['ip'])
        seen = set()
        return [x for x in ips if x and not (x in seen or seen.add(x))]

    def _start_peer_discovery(self):
        """房间就绪：启动运行期对端自发现（周期广播 + 定向 TCP 查询）。"""
        if self._peer_discovery is not None or self._mesh_of() is None:
            return
        self._peer_discovery = MeshPeerDiscovery(self)
        self._peer_discovery.peers_found.connect(self._on_peers_discovered)
        self._peer_discovery.start(self.room_code, self._tcp_discovery_targets)

    def _on_peers_discovered(self, peers: list):
        """自发现结果并入地址线索（带 is_host 者刷新主机置顶线索）。"""
        mesh = self._mesh_of()
        if mesh is not None and peers:
            mesh.merge_peers(peers)

    def _mesh_sync_active(self) -> bool:
        """网状分发链路是否可用：同步模式 + 网状/分发引擎就绪。

        收集模式信号只达主机（管理平面特性），不改走网状分发；
        只读端不发起任何修改信号（仅单向下拉）。
        """
        if self.is_host:
            return bool(self.server and self.server.mesh
                        and self.server.distributor and self.server.mode == "sync")
        return bool(self.client and self.client.mesh
                    and self.client.distributor and self.client.mode == "sync"
                    and self.client.perm != "ro")

    def _emit_mesh_signal(self, op: str, file: str, old: str = None):
        """经网状分发链路发出本地操作信号（同步模式 + 分发引擎就绪时调用）。"""
        if self.is_host and self.server and self.server.distributor:
            return self.server.emit_signal(op, file, old=old)
        if self.client and self.client.distributor:
            return self.client.emit_signal(op, file, old=old)
        return None

    def on_file_added(self, file_path: str):
        """文件添加事件（本地操作）"""
        from pathlib import Path

        file_name = Path(file_path).name
        self._add_record(file_name, "添加", "")

        # 取消该文件的所有传输任务（支持复合键 client_id:filename）
        rel_path = os.path.relpath(file_path, self.room_folder).replace('\\', '/')
        self.transfer_queue.cancel_tasks_by_filename(rel_path)
        # 清除取消标记，让新传输能添加新进度条
        self._cancelled_transfers.discard(rel_path)
        self._transfer_rows.pop(rel_path, None)

        # 定义同步函数
        def sync_file(stop_event: threading.Event):
            try:
                # 检查是否需要停止
                if stop_event.is_set():
                    return
                
                # 去中心化阶段 1：同步模式下先沿网状分发链路发 add 信号（各端记录状态）
                if self._mesh_sync_active():
                    self._emit_mesh_signal('add', rel_path)
                    # 阶段 4：字节改由接收端缺失拉取（向源端直连拉取），不再经
                    # 主机上传/广播——主机断线后其余端仍能互相同步。
                    return
                # 同步模式但网状链路未就绪（启动窗口/对端未连）：分发引擎若已
                # 存在则仍记录本端状态（无对端时零投递，靠建连补扫/周期对账
                # 补拉收敛）；绝不回退投递通道（FILE_NOTIFY 0x17 仅用于剪贴板
                # 复制场景，走投递链路会误触发接收端胶囊展示）。
                if self._mode == "sync":
                    # 只读端不发起任何修改信号（仅单向下拉）
                    if not (self.client and self.client.perm == "ro"):
                        self._emit_mesh_signal('add', rel_path)
                    return
                # 旧字节传输路径（收集模式兜底：主机端广播、连接端上传主机）
                if self.is_host and self.server:
                    self.server.broadcast_file(file_path, stop_event)
                elif self.client:
                    self.client.send_file(file_path, stop_event)
            except Exception as e:
                self.add_log("错误", f"同步文件失败: {e}")
        
        # 将任务加入传输队列；入队即刷新状态（收集模式据此立即显示同步中），
        # 任务全部结束后由队列空闲回调回到「已同步」
        self.transfer_queue.add_task('file', sync_file, rel_path)
        self._refresh_sync_state()
    
    def on_file_deleted(self, file_path: str):
        """文件删除事件（本地操作）"""
        from pathlib import Path
        
        file_name = Path(file_path).name
        self._add_record(file_name, "删除", "")
        
        # 取消该文件的所有传输任务（支持复合键 client_id:filename）
        rel_path = os.path.relpath(file_path, self.room_folder).replace('\\', '/')
        self.transfer_queue.cancel_tasks_by_filename(rel_path)

        # 定义同步函数
        def sync_delete(stop_event: threading.Event):
            try:
                # 检查是否需要停止
                if stop_event.is_set():
                    return
                
                # 去中心化阶段 1：同步模式下删除指令沿网状直连传播（不再经主机转发）
                if self._mesh_sync_active():
                    self._emit_mesh_signal('delete', rel_path)
                elif self._mode == "sync":
                    # 同步模式但网状链路未就绪：仍走分发器记账（无对端时零投递），
                    # 靠建连对账收敛；绝不回退无 ID 的旧通道——旧通道绕过状态表，
                    # 会让对端身份停留在旧路径。
                    if not (self.client and self.client.perm == "ro"):
                        self._emit_mesh_signal('delete', rel_path)
                elif self.is_host and self.server:
                    self.server.broadcast_delete(file_path)
                elif self.client:
                    self.client.send_delete(file_path)
            except Exception as e:
                self.add_log("错误", f"同步删除失败: {e}")
        
        # 将任务加入传输队列；入队即刷新状态，队列空闲回调负责收尾
        self.transfer_queue.add_task('delete', sync_delete, rel_path)
        self._refresh_sync_state()
    
    def on_file_renamed(self, old_path: str, new_path: str):
        """文件重命名事件（本地操作）"""
        from pathlib import Path
        
        old_name = Path(old_path).name
        new_name = Path(new_path).name
        self.add_log(I18n.tr("log_change"), f"{old_name} → {new_name}")
        
        # 取消旧文件的传输（如果正在传输）
        old_rel_path = os.path.relpath(old_path, self.room_folder).replace('\\', '/')
        self.transfer_queue.cancel_tasks_by_filename(old_rel_path)

        # 定义同步函数
        def sync_rename(stop_event: threading.Event):
            try:
                # 检查是否需要停止
                if stop_event.is_set():
                    return
                
                # 去中心化阶段 1：同步模式下变更指令沿网状直连传播（不再经主机转发）
                if self._mesh_sync_active():
                    self._emit_mesh_signal('rename', new_rel_path, old=old_rel_path)
                elif self._mode == "sync":
                    # 同步模式但网状链路未就绪：仍走分发器记账（含目录补建身份），
                    # 绝不回退无 ID 的旧通道，否则对端账本停在旧路径、身份被换掉。
                    if not (self.client and self.client.perm == "ro"):
                        self._emit_mesh_signal('rename', new_rel_path,
                                               old=old_rel_path)
                elif self.is_host and self.server:
                    self.server.broadcast_rename(old_path, new_path)
                elif self.client:
                    self.client.send_rename(old_path, new_path)
            except Exception as e:
                self.add_log("错误", f"同步变更失败: {e}")
        
        # 将任务加入传输队列；入队即刷新状态，队列空闲回调负责收尾
        new_rel_path = os.path.relpath(new_path, self.room_folder).replace('\\', '/')
        self.transfer_queue.add_task('rename', sync_rename, new_rel_path)
        self._refresh_sync_state()

    def on_dir_created(self, dir_path: str):
        """目录创建事件（本地操作）"""
        from pathlib import Path

        dir_name = Path(dir_path).name
        self._add_record(dir_name, "创建目录", "")

        # 定义同步函数
        def sync_dir_create(stop_event: threading.Event):
            try:
                if stop_event.is_set():
                    return

                # 去中心化阶段 1：同步模式下目录创建沿网状直连传播（不再经主机转发）
                if self._mesh_sync_active():
                    self._emit_mesh_signal('dir_create', rel_path)
                elif self._mode == "sync":
                    # 同步模式但网状链路未就绪：仍由分发器登记目录身份（无对端时
                    # 零投递）；旧通道只会 mkdir、不建身份，后续删除将无 ID 可用。
                    if not (self.client and self.client.perm == "ro"):
                        self._emit_mesh_signal('dir_create', rel_path)
                elif self.is_host and self.server:
                    self.server.broadcast_dir_create(dir_path)
                elif self.client:
                    self.client.send_dir_create(dir_path)
            except Exception as e:
                self.add_log("错误", f"同步创建目录失败: {e}")

        # 将任务加入传输队列；入队即刷新状态，队列空闲回调负责收尾
        rel_path = os.path.relpath(dir_path, self.room_folder).replace('\\', '/')
        self.transfer_queue.add_task('dir_create', sync_dir_create, rel_path)
        self._refresh_sync_state()

    def _confirm_leave(self) -> bool:
        """退出房间二次确认（勾选「退出且不再询问」后不再弹窗）

        Returns:
            True 表示确认离开；False 表示取消
        """
        if UserConfig.get_confirm_leave_no_ask():
            return True

        # 创建自定义消息框
        msg_box = QMessageBox(self)
        msg_box.setWindowTitle(I18n.tr('confirm_leave'))
        msg_box.setText(I18n.tr('confirm_leave_msg'))
        msg_box.setIcon(QMessageBox.Question)

        # 「退出且不再询问」勾选框（勾选确认后保存到 config.json，之后退出不再二次询问）
        cb = QCheckBox(I18n.tr('confirm_leave_no_ask'))
        msg_box.setCheckBox(cb)

        # 添加自定义按钮
        yes_btn = msg_box.addButton(I18n.tr('yes'), QMessageBox.YesRole)
        no_btn = msg_box.addButton(I18n.tr('no'), QMessageBox.NoRole)

        # 应用全局按钮样式
        yes_btn.setStyleSheet(BUTTON_STYLES['danger'])
        no_btn.setStyleSheet(BUTTON_STYLES['secondary'])
        # 统一按钮宽度，与文件替换的“确定/取消”按钮保持一致
        yes_btn.setFixedWidth(80)
        no_btn.setFixedWidth(80)

        msg_box.setDefaultButton(no_btn)
        msg_box.exec()

        if msg_box.clickedButton() == yes_btn:
            if cb.isChecked():
                UserConfig.set_confirm_leave_no_ask(True)
            return True
        return False

    def on_disconnect(self):
        """断开连接"""
        if self._confirm_leave():
            self._close_confirmed = True
            self.close()
    
    def _show_about(self):
        """显示关于对话框"""
        dialog = AboutDialog(self)
        dialog.exec()

    def _on_clean_cache_changed(self, checked: bool):
        """清理缓存开关状态改变"""
        # 保存状态到配置
        UserConfig.set_clean_cache_enabled(checked)
        self.clean_cache_toggled.emit(checked)

    def set_clean_cache_enabled(self, enabled: bool):
        """设置面板改动开关后同步到本窗口，避免两处状态不一致"""
        if self.clean_cache_switch.isChecked() == enabled:
            return
        self.clean_cache_switch.blockSignals(True)
        self.clean_cache_switch.setChecked(enabled, animate=False)
        self.clean_cache_switch.blockSignals(False)

    # ---------- 投递设置 ----------

    # ---------- 手机网页访问 ----------

    def _ensure_mobile_access(self, silent: bool = False) -> bool:
        """创建（或复用）主线程调用桥与手机访问浮层。

        首次调用时模块已在后台预热过，这里只做轻量实例化。
        """
        if self.web_bridge is None:
            try:
                from web.bridge import WebToolBridge
                self.web_bridge = WebToolBridge(self)
            except Exception as exc:
                if not silent:
                    QMessageBox.warning(self, I18n.tr('mobile_access'),
                                        f'网页服务依赖缺失：{exc}')
                return False
        if self._mobile_card is None:
            try:
                from ui.mobile_access_card import MobileAccessCard
                self._mobile_card = MobileAccessCard(self)
                # 服务开关状态驱动顶栏手机图标：开启时变蓝，关闭恢复
                self._mobile_card.running_changed.connect(
                    self.file_list.set_mobile_active)
            except Exception as exc:
                if not silent:
                    QMessageBox.warning(self, I18n.tr('mobile_access'),
                                        f'网页服务依赖缺失：{exc}')
                return False
        return True

    def _toggle_mobile_access(self):
        """点击顶栏手机图标：展开/收起手机访问浮层。"""
        card = self._mobile_card
        if card is not None and card.isVisible():
            card.close_animated()
            return
        if card is not None and card.just_hidden():
            return
        if not self._ensure_mobile_access():
            return
        self._mobile_card.open_at_widget(self.file_list.mobile_btn)

    def web_after_file_added(self, abs_path: str):
        """网页端上传/新建落盘后：走既有同步链路并刷新列表。"""
        self.on_file_added(abs_path)
        self.file_list.load_files()

    def web_after_file_deleted(self, abs_path: str):
        self.on_file_deleted(abs_path)
        self.file_list.load_files()

    def web_after_file_renamed(self, old_path: str, new_path: str):
        self.on_file_renamed(old_path, new_path)
        self.file_list.load_files()

    def web_after_dir_created(self, abs_path: str):
        self.on_dir_created(abs_path)
        self.file_list.load_files()

    def web_room_state(self) -> dict:
        """供网页端 /api/info 使用的房间状态。"""
        devices = 1
        try:
            mesh = self._mesh_of()
            if mesh is not None:
                ids = set(mesh.connected_end_ids())
                local = getattr(mesh, 'end_id', None)
                if local:
                    ids.discard(local)
                devices = len(ids) + 1
        except Exception:
            pass
        return {'devices': devices, 'readonly': self.is_web_readonly()}

    def is_web_readonly(self) -> bool:
        """同步模式下只读权限的成员不允许网页端写入。"""
        try:
            return (self._mode == "sync" and self.client is not None
                    and getattr(self.client, 'perm', 'rw') == 'ro')
        except Exception:
            return False

    def _toggle_delivery_popup(self):
        """点击底部「投递设置」胶囊：展开/收起浮层"""
        popup = self._delivery_popup
        if popup is not None and popup.isVisible():
            popup.close_animated()
            return
        if popup is not None and popup.just_hidden():
            return
        if popup is None:
            popup = DeliveryPopup(self)
            popup.panel.changed.connect(self._apply_delivery_settings)
            self._delivery_popup = popup
        # 每次打开重新读取配置并测量目标高度（与设置对话框共用同一份数据）
        full_h = popup.prepare()

        g = self._delivery_btn.mapToGlobal(QPoint(0, 0))
        x = g.x()
        y = g.y() - full_h - 6
        screen = QApplication.screenAt(g) or QApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            x = max(geo.left() + 8, min(x, geo.right() - popup._FULL_W - 8))
            y = max(geo.top() + 8, y)
        popup.open_animated(x, y + full_h)

    def _apply_delivery_settings(self):
        """按投递配置即时生效：发送监听、接收胶囊与全局 Ctrl+V 接管

        - 总开关为全部/仅发送时允许发送，为全部/仅接收时允许接收；
        - 内容开关控制文本剪切板与文件（含图片）；
        - 关闭接收时立即收起可用胶囊、清空待接收文件并释放全局劫持；
        - 子开关状态始终保留，关闭总开关仅停用行为。
        """
        send = UserConfig.is_delivery_send_enabled()
        recv = UserConfig.is_delivery_recv_enabled()
        text_on = UserConfig.get_delivery_text_enabled()
        file_on = UserConfig.get_delivery_file_enabled()

        self._monitor.set_content_enabled(text_on, file_on)
        # 房间就绪后才监听；发送关闭或两类内容都关闭时不监听
        self._monitor.set_enabled(self._room_ready and send and (text_on or file_on))

        if not (recv and file_on):
            self._remote_files = None
            self._pending_confirm = None
            if self._capsule is not None:
                self._capsule.dismiss()
        self._update_global_hotkey()

    def closeEvent(self, event):
        """窗口关闭事件"""
        # 未确认时弹出确认弹窗（点击叉号或外部触发关闭时）
        if not self._close_confirmed and not self._confirm_leave():
            event.ignore()
            return

        self._close_confirmed = True

        # 手机网页访问：停止内嵌 HTTP 服务并作废会话
        card = getattr(self, '_mobile_card', None)
        if card is not None:
            try:
                card.shutdown()
            except Exception:
                pass

        # 搜索任务收尾：取消并限时等待后台扫描，避免 QThread 运行中销毁
        try:
            self.file_list.shutdown_search()
        except Exception:
            pass

        # 清理传输队列
        self.transfer_queue.clear()
        # 清理局域网剪切板：远程文件拉取队列、目录服务、可用远程文件状态
        self.tcp_queue.clear()
        self._pull_remaining = 0
        self._remote_files = None
        self._pending_confirm = None   # 作废未决的冲突询问（避免窗口关闭后按钮回调触发下载）
        # 私信收尾：向对端发会话失效、清本端会话与内容（须在停 mesh 之前）
        panel = getattr(self, 'chat_panel', None)
        if panel is not None:
            try:
                panel.shutdown()
            except Exception:
                pass
        self._stop_provider()
        self._remove_temp_self_images()
        
        # 清空整个预览文件夹
        try:
            preview_folder = Config.get_preview_folder()
            if preview_folder.exists():
                # 使用 safe_rmtree 处理 Windows 只读文件导致的权限问题
                from sync.file_manager import safe_rmtree
                safe_rmtree(preview_folder)
        except Exception:
            pass  # 清理失败不影响关闭
        
        # 停止网络服务
        if self.server:
            self.server.stop()
        if self.client:
            self.client.disconnect()
        if self.responder:
            self.responder.stop()
        if self._peer_discovery is not None:
            self._peer_discovery.stop()
            self._peer_discovery = None

        # 关闭顶部快捷放置区，避免残留
        if self._drop_zone is not None:
            self._drop_zone.close()
            self._drop_zone = None
            self.file_list.set_drop_zone(None)

        # 关闭远程文件提示胶囊（独立顶层窗口，须显式关闭）
        if self._capsule is not None:
            self._capsule.close()

        # 释放系统级 Ctrl+V 劫持并移除原生事件过滤器
        if self._global_hotkey is not None:
            self._global_hotkey.unregister()
            QApplication.instance().removeNativeEventFilter(self._global_hotkey)
            self._global_hotkey = None

        # 清理缓存（如果开关开启）：先删房间目录文件，成功后才删房间 db
        if self.clean_cache_switch.isChecked():
            try:
                from sync import room_instance as room_inst
                db_path = room_inst.room_db_path(self.room_code)
                if not room_inst.clear_room_cache(self.room_folder, db_path):
                    QMessageBox.warning(
                        self, I18n.tr('room_cache_conflict_title'),
                        I18n.tr('room_cache_clean_failed'))
            except Exception as e:
                self._add_record(f"清理缓存失败: {e}", "错误", "")

        self.closed.emit()
        event.accept()
