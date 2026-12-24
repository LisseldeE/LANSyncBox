"""
文件列表组件
支持拖拽、右键菜单、文件操作
所有同步信号由 UI 操作触发，不使用文件监听
Copyright (c) 2026 Lisselde_E <Lisselde.E@outlook.com>.
Licensed under the GNU General Public License v3.0.
"""
import os
import threading
import shutil
import time
from pathlib import Path
from typing import List, Optional, Set
from datetime import datetime

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTableWidget, 
    QTableWidgetItem, QHeaderView, QMenu, QMessageBox, 
    QFileDialog, QAbstractItemView, QLabel, QPushButton,
    QRubberBand, QGraphicsOpacityEffect, QFrame,
    QStyledItemDelegate, QStyle, QStyleOptionViewItem
)
from PySide6.QtCore import (Qt, Signal, QMimeData, QUrl, QPoint, QPointF, QThread,
                            QMetaObject, Q_ARG, QRect, QRectF, QItemSelection,
                            QItemSelectionModel, QTimer, QPropertyAnimation,
                            QSequentialAnimationGroup, QEasingCurve, QSize,
                            QVariantAnimation, QAbstractAnimation, QEvent)
from PySide6.QtGui import (QAction, QIcon, QDrag, QDropEvent, QDragEnterEvent,
                           QDragMoveEvent, QCursor, QColor, QDesktopServices,
                           QPixmap, QPainter, QFontMetrics, QPalette, QBrush)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

from i18n import I18n
from config import Config
from ui.widgets import BUTTON_STYLES, UnderlineEdit
from ui.file_search import FileSearchWorker


# 关窗时仍未结束的扫描线程：从控件父级脱离后暂存于此，线程结束后自行释放。
# QThread 在运行中被销毁会让 Qt 直接 abort，故不能只靠 wait(超时) + 丢引用。
_DETACHED_SEARCH_WORKERS = []


def _reap_detached_search_worker(worker):
    """线程结束后移出暂存列表并延迟销毁。"""
    try:
        _DETACHED_SEARCH_WORKERS.remove(worker)
    except ValueError:
        pass
    worker.deleteLater()


# 快捷操作栏图标（轻量线条风格 SVG，%C% 占位符在渲染时替换为实际颜色）
_SVG_NEW_FOLDER = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="%C%" stroke-width="1.8" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'
    '<path d="M12 9.5v6M9 12.5h6"/></svg>'
)
_SVG_COPY = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="%C%" stroke-width="1.8" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<rect x="8" y="8" width="12" height="12" rx="2"/>'
    '<path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/></svg>'
)
_SVG_CUT = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="%C%" stroke-width="1.8" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/>'
    '<path d="M20 4 8.12 15.88"/><path d="M14.48 14.48 20 20"/>'
    '<path d="M8.12 8.12 12 12"/></svg>'
)
_SVG_PASTE = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="%C%" stroke-width="1.8" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/>'
    '<rect x="8" y="2" width="8" height="4" rx="1"/></svg>'
)
_SVG_RENAME = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="%C%" stroke-width="1.8" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M4 20h4L19 9l-4-4L4 16v4z"/><path d="M13.5 6.5l4 4"/></svg>'
)
_SVG_DELETE = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="%C%" stroke-width="1.8" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M3 6h18"/><path d="M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2"/>'
    '<path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/>'
    '<path d="M10 11v6M14 11v6"/></svg>'
)
_SVG_SEARCH = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="%C%" stroke-width="1.8" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.4 15.4L21 21"/></svg>'
)
# 搜索态退出图标：红色叉号（%C% 固定替换为警示红）
_SVG_SEARCH_CLOSE = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="%C%" stroke-width="2.2" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M6 6l12 12"/><path d="M18 6L6 18"/></svg>'
)
# 手机访问入口图标
_SVG_PHONE = (
    '<svg viewBox="0 0 24 24" fill="none" stroke="%C%" stroke-width="1.8" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<rect x="7" y="2.5" width="10" height="19" rx="2.2"/>'
    '<path d="M10.5 18.5h3"/></svg>'
)

# 总体同步状态图标（操作栏右侧状态胶囊；%C% 占位符替换为状态色）
# viewBox 紧贴图形外沿（含描边），使渲染后的可见高度与文字墨迹高度一致
_SVG_SYNC_ARROWS = (
    '<svg viewBox="2.6 1.6 18.8 20.8" fill="none" stroke="%C%" stroke-width="2" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M4.2 12a7.8 7.8 0 0 1 13.3-5.5"/>'
    '<path d="M17.5 2.9v3.7h-3.7"/>'
    '<path d="M19.8 12a7.8 7.8 0 0 1-13.3 5.5"/>'
    '<path d="M6.5 21.1v-3.7h3.7"/></svg>'
)
_SVG_SYNC_DONE = (
    '<svg viewBox="2 2 20 20">'
    '<circle cx="12" cy="12" r="10" fill="%C%" fill-opacity="0.18"/>'
    '<path d="M7.6 12.3l2.9 2.9 5.9-6" fill="none" stroke="%C%" '
    'stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>'
)
_SVG_SYNC_WAIT = (
    '<svg viewBox="2.5 2.5 19 19" fill="none" stroke="%C%" stroke-width="2" '
    'stroke-linecap="round" stroke-linejoin="round">'
    '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.4V12l3.1 1.9"/></svg>'
)


class SyncStatusChip(QWidget):
    """文件列表操作栏右侧的总体同步状态指示（三态）。

    - syncing：蓝色双箭头圆环，持续旋转
    - synced：淡绿软圆 + 绿色对钩（与胶囊完成态同款）
    - waiting：灰色时钟（仅本端在线、无对端可同步）
    状态切换用交叉淡入 + 图标轻微缩放过渡；宽度固定为三态文本最大宽度，
    切换时不会把「已选 N 项」挤动。
    """

    _STATES = ('syncing', 'synced', 'waiting')
    _GAP = 5
    _FADE_MS = 180
    _SPIN_MS = 1500
    _FONT_PX = 12

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedHeight(22)
        f = self.font()
        f.setPixelSize(self._FONT_PX)
        self.setFont(f)
        # 图标边长与字号一致：图标盒与文字行在同一视觉中线上，
        # 上下各比文字墨迹多出不到 1px，视觉上等高且不会「下方多出一块」
        self._icon_px = self._FONT_PX

        win = self.palette().color(self.palette().ColorRole.Window)
        dark = (0.299 * win.red() + 0.587 * win.green()
                + 0.114 * win.blue()) < 128
        self._text_color = QColor("#9a9ea6" if dark else "#6c757d")
        self._icon_color = {
            'syncing': '#4dabf7',
            'synced': '#51cf66' if dark else '#2f9e44',
            'waiting': '#8a919b' if dark else '#adb5bd',
        }
        self._labels = {
            'syncing': I18n.tr('sync_state_syncing'),
            'synced': I18n.tr('sync_state_synced'),
            'waiting': I18n.tr('sync_state_waiting'),
        }
        # 图标与文字都按控件高度居中：两者共用同一条水平中线
        self._icons = {st: self._render_icon(st) for st in self._STATES}

        self._state = 'waiting'
        self._prev = None
        self._progress = 1.0
        self._angle = 0.0
        self._fade = None

        # 旋转只作用于 syncing 状态；其余状态静止（等待中为灰色时钟）
        self._spin = QVariantAnimation(self)
        self._spin.setStartValue(0.0)
        self._spin.setEndValue(360.0)
        self._spin.setDuration(self._SPIN_MS)
        self._spin.setLoopCount(-1)
        self._spin.valueChanged.connect(self._on_spin)

        self._fit_width()

    # ---------- 外部接口 ----------

    def set_state(self, state: str):
        """切换状态（syncing / synced / waiting），带交叉淡入过渡。"""
        if state not in self._STATES:
            return
        if state == self._state and self._progress >= 1.0:
            return
        # 先停掉上一段过渡（DeleteWhenStopped 会随之销毁），再改写状态，
        # 避免上一段的 finished 回调覆盖新过渡的进度
        if self._fade is not None:
            self._fade.stop()
            self._fade = None
        self._prev = self._state
        self._state = state
        self._progress = 0.0
        fade = QVariantAnimation(self)
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)
        fade.setDuration(self._FADE_MS)
        fade.setEasingCurve(QEasingCurve.OutCubic)
        fade.valueChanged.connect(self._on_fade)
        fade.finished.connect(self._on_fade_done)
        self._fade = fade
        fade.start(QVariantAnimation.DeleteWhenStopped)
        self._apply_spin()

    # ---------- 尺寸与图标 ----------

    def _fit_width(self):
        """宽度取三态文本最大宽度：切换时不改变宽度，右侧「已选 N 项」不抖动。"""
        fm = self.fontMetrics()
        text_w = max(fm.horizontalAdvance(t) for t in self._labels.values())
        self._text_x = self._icon_px + self._GAP
        self.setFixedWidth(self._text_x + text_w + 2)

    def _render_icon(self, state: str) -> QPixmap:
        svg = {'syncing': _SVG_SYNC_ARROWS,
               'synced': _SVG_SYNC_DONE,
               'waiting': _SVG_SYNC_WAIT}[state]
        dpr = self.devicePixelRatioF()
        size = self._icon_px
        pix = QPixmap(max(1, int(round(size * dpr))),
                      max(1, int(round(size * dpr))))
        pix.setDevicePixelRatio(dpr)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        renderer = QSvgRenderer(bytearray(
            svg.replace('%C%', self._icon_color[state]).encode('utf-8')))
        renderer.render(p, QRectF(0, 0, size, size))
        p.end()
        return pix

    # ---------- 动画 ----------

    def _on_fade(self, value):
        self._progress = float(value)
        self.update()

    def _on_fade_done(self):
        self._progress = 1.0
        self._prev = None
        self._fade = None
        self.update()

    def _on_spin(self, value):
        self._angle = float(value)
        self.update()

    def _apply_spin(self):
        if self._state == 'syncing':
            if self._spin.state() != QAbstractAnimation.Running:
                self._spin.start()
        else:
            self._spin.stop()
            self._angle = 0.0
        self.update()

    def showEvent(self, event):
        super().showEvent(event)
        self._apply_spin()

    def hideEvent(self, event):
        self._spin.stop()
        super().hideEvent(event)

    # ---------- 绘制 ----------

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        if self._prev is not None and self._progress < 1.0:
            # 旧状态淡出、轻微缩小；新状态淡入、从 0.92 放大到 1
            self._paint_layer(p, self._prev, 1.0 - self._progress,
                              1.0 - 0.08 * self._progress)
            self._paint_layer(p, self._state, self._progress,
                              0.92 + 0.08 * self._progress)
        else:
            self._paint_layer(p, self._state, 1.0, 1.0)
        p.end()

    def _paint_layer(self, painter, state, alpha, scale):
        if alpha <= 0.01:
            return
        painter.save()
        painter.setOpacity(alpha)
        half = self._icon_px / 2.0
        painter.save()
        painter.translate(half, self.height() / 2.0)
        if state == 'syncing':
            painter.rotate(self._angle)
        painter.scale(scale, scale)
        painter.drawPixmap(QPointF(-half, -half), self._icons[state])
        painter.restore()
        painter.setPen(self._text_color)
        painter.drawText(
            QRect(self._text_x, 0, self.width() - self._text_x, self.height()),
            Qt.AlignLeft | Qt.AlignVCenter, self._labels[state])
        painter.restore()


class DragableTableWidget(QTableWidget):
    """支持拖拽和框选的表格控件"""

    files_dragged = Signal(list, str, bool)  # 文件拖拽信号（文件列表，目标路径，是否内部拖拽）
    empty_area_double_clicked = Signal()  # 空白区域双击信号（用于触发添加文件）
    chat_drop = Signal(list)  # 私信投递：拖至列表右侧 1/3 区域松手时发出（文件列表）
    chat_zone_hover = Signal(bool)  # 拖拽是否悬停在私信分区（右 1/3）：联动私信手柄预展开

    def __init__(self, parent=None):
        super().__init__(parent)
        # 不启用默认的拖拽功能，我们手动控制
        self.setDragEnabled(False)
        self.setAcceptDrops(True)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        
        # 记录拖拽的文件，用于判断是否是拖拽到外部
        self._drag_files = []
        
        # 记录鼠标按下时的状态，用于区分框选和拖拽
        self._mouse_press_pos = None
        self._mouse_press_item = None
        self._is_dragging = False
        self._is_rubber_band_selecting = False  # 是否正在框选
        
        # 框选橡皮筋（设置在 viewport 上）
        self._rubber_band = QRubberBand(QRubberBand.Rectangle, self.viewport())
        self._rubber_band_origin = None  # 框选起点（viewport 坐标）
        
        # 框选时的初始选中状态（用于 Ctrl+框选）
        self._initial_selected_rows = set()
        
        # 记录按下时项目是否已被选中（用于 mouseMoveEvent 的正确判断）
        self._was_press_on_selected = False

        # 拖拽目标指示（区别于点击选中的淡灰整行焦点，用半透明蓝高亮 + "放入 XX" 提示）
        # 高亮块盖在目标文件夹行上，提示标签跟随在其上方，两者都用 viewport 坐标系
        self._drop_highlight = QLabel(self.viewport())
        self._drop_highlight.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._drop_highlight.hide()
        self._drop_hint = QLabel(self.viewport())
        self._drop_hint.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._drop_hint.hide()

        # 主题适配：点击选中是淡灰整行，拖拽高亮用更柔和的浅灰以作区分但不刺眼；
        # "放入 XX"提示用低饱和蓝色系（蓝色文字、淡底），避免亮蓝高亮
        win = self.palette().color(self.palette().ColorRole.Window)
        luminance = 0.299 * win.red() + 0.587 * win.green() + 0.114 * win.blue()
        if luminance > 128:
            hl_color = "rgba(148, 151, 158, 0.30)"     # 浅色主题拖拽高亮（浅灰）
            hint_bg, hint_fg = "#e3edfb", "#1a56a0"    # 淡蓝底 + 蓝色文字
        else:
            hl_color = "rgba(120, 124, 134, 0.38)"     # 深色主题拖拽高亮（稍亮的灰）
            hint_bg, hint_fg = "#1f3a5f", "#a8c7ee"    # 深蓝底 + 浅蓝文字
        self._drop_highlight.setStyleSheet(f"background-color: {hl_color};")
        self._drop_hint.setStyleSheet(
            f"background-color: {hint_bg}; color: {hint_fg}; "
            "border-radius: 6px; padding: 3px 8px; font-size: 11px;"
        )

        # 当前拖拽悬停的目标行（-1 表示不落在文件夹行上）
        self._drop_target_row = -1

        # 私信投递分区：拖拽落到列表右侧 1/3 区域时，视为"私信至目标"
        # （左侧 2/3 仍为正常加入同步列表），按 viewport 宽度比例判定
        self._chat_zone = False
        self._chat_zone_ratio = 2.0 / 3.0

        # 搜索态禁止拖入（结果列表是筛选视图，不允许写入）
        self.drop_blocked = False

    def _set_chat_zone(self, val: bool):
        """置位私信分区态；变化时发信号（联动私信手柄预展开/收起）。"""
        if self._chat_zone != val:
            self._chat_zone = val
            self.chat_zone_hover.emit(val)
    
    def mousePressEvent(self, event):
        """鼠标按下事件"""
        if event.button() == Qt.LeftButton:
            self._mouse_press_pos = event.pos()
            self._mouse_press_item = self.itemAt(event.pos())
            self._is_dragging = False
            self._is_rubber_band_selecting = False

            # 记录当前选中状态（用于 Ctrl+框选时保留原有选择）
            self._initial_selected_rows = set()
            for row in range(self.rowCount()):
                if self.selectionModel().isRowSelected(row, self.rootIndex()):
                    self._initial_selected_rows.add(row)

            # 记录按下时项目是否已被选中（在 super().mousePressEvent 改变选中状态之前）
            # 后续 mouseMoveEvent 中使用此记录而非实时查询，避免 super 调用改变选中后的误判
            self._was_press_on_selected = self._mouse_press_item is not None and self._mouse_press_item.isSelected()

            # 如果按下在空白区域，开始框选
            if self._mouse_press_item is None:
                # 清除原有选择（除非按住 Ctrl）
                if not (event.modifiers() & Qt.ControlModifier):
                    self.clearSelection()
                self._start_rubber_band(event.pos())
                return

            # 如果按下在已选中的项目上，不调用父类的 mousePressEvent
            # 这样可以保持多选状态，避免变成单选
            if self._mouse_press_item.isSelected():
                return

        super().mousePressEvent(event)
    
    def mouseMoveEvent(self, event):
        """鼠标移动事件"""
        if event.buttons() & Qt.LeftButton and self._mouse_press_pos:
            # 计算移动距离
            distance = (event.pos() - self._mouse_press_pos).manhattanLength()
            
            # 如果移动距离超过阈值
            if distance > 10 and not self._is_dragging and not self._is_rubber_band_selecting:
                # 使用按下时记录的选中状态，而非实时查询
                # 避免 super().mousePressEvent 改变选中状态后导致误判（点击未选中项后拖拽应框选而非拖拽）
                if self._mouse_press_item and self._was_press_on_selected:
                    # 开始拖拽
                    self._is_dragging = True
                    self._start_drag()
                    return
                else:
                    # 开始框选（按下在未选中项目上或空白区域）
                    self._start_rubber_band(self._mouse_press_pos)
            
            # 如果正在框选，更新选择框
            if self._is_rubber_band_selecting:
                self._update_rubber_band(event.pos())
                return
            
            # 左键按下且有 press_pos 记录时，不调用父类 mouseMoveEvent
            # 避免 Qt 默认的 ExtendedSelection 拖拽选择行为（从当前项到鼠标位置选范围）
            # 提前污染选中状态，导致后续自定义拖拽/框选拿到错误的选中数据
            return
        
        # 否则调用父类的鼠标移动事件（非左键或未有 press 记录的情况）
        super().mouseMoveEvent(event)
    
    def mouseReleaseEvent(self, event):
        """鼠标释放事件"""
        # 如果正在框选，完成框选
        if self._is_rubber_band_selecting:
            self._finish_rubber_band()
        
        self._mouse_press_pos = None
        self._mouse_press_item = None
        self._is_dragging = False
        self._is_rubber_band_selecting = False
        self._initial_selected_rows = set()
        self._was_press_on_selected = False
        
        super().mouseReleaseEvent(event)
    
    def _start_rubber_band(self, pos):
        """开始框选

        Args:
            pos: viewport 坐标系的鼠标位置（event.pos() 在 QTableWidget 中已经是 viewport 坐标）
        """
        self._is_rubber_band_selecting = True
        self._rubber_band_origin = pos
        self._rubber_band.setGeometry(QRect(pos, pos))
        self._rubber_band.show()
    
    def _update_rubber_band(self, pos):
        """更新框选区域

        Args:
            pos: viewport 坐标系的鼠标位置
        """
        if self._rubber_band_origin:
            rect = QRect(self._rubber_band_origin, pos).normalized()
            self._rubber_band.setGeometry(rect)
            self._select_rows_in_rubber_band(rect)
    
    def _finish_rubber_band(self):
        """完成框选"""
        self._rubber_band.hide()
        self._rubber_band_origin = None
    
    def _select_rows_in_rubber_band(self, rect):
        """选择框选区域内的行

        Args:
            rect: viewport 坐标系的框选区域
        """
        selected_rows = set()
        
        for row in range(self.rowCount()):
            # rowViewportPosition 返回 viewport 坐标系的 y 坐标
            row_y = self.rowViewportPosition(row)
            row_height = self.rowHeight(row)
            
            # 构建行的 rect（viewport 坐标系）
            row_rect = QRect(0, row_y, self.viewport().width(), row_height)
            
            # 如果框选区域与该行有交集，则选中该行
            if rect.intersects(row_rect):
                selected_rows.add(row)
        
        # 应用选择（考虑 Ctrl 键）
        modifiers = QApplication.keyboardModifiers()
        
        # 使用 QItemSelection 一次性选择多行
        selection = QItemSelection()
        
        # 如果按住 Ctrl，先添加原有选择的行
        if modifiers & Qt.ControlModifier:
            for row in self._initial_selected_rows:
                if row not in selected_rows:  # 避免重复
                    index = self.model().index(row, 0)
                    selection.select(index, index)
        
        # 添加框选的行
        for row in selected_rows:
            top_left = self.model().index(row, 0)
            bottom_right = self.model().index(row, self.columnCount() - 1)
            selection.select(top_left, bottom_right)
        
        # 清除所有选择，然后应用新的选择
        self.selectionModel().clearSelection()
        self.selectionModel().select(selection, QItemSelectionModel.Select | QItemSelectionModel.Rows)

    def mouseDoubleClickEvent(self, event):
        """鼠标双击事件

        双击空白区域（无单元格）时发射 empty_area_double_clicked 信号，
        用于触发"添加文件"操作；双击单元格时交给父类处理（触发 cellDoubleClicked）。
        """
        if event.button() == Qt.LeftButton:
            # itemAt 返回 None 表示双击在空白区域
            if self.itemAt(event.pos()) is None:
                self.empty_area_double_clicked.emit()
                return
        super().mouseDoubleClickEvent(event)

    def _start_drag(self):
        """开始拖拽"""
        # 获取选中的文件
        files = []
        for item in self.selectedItems():
            if item.column() == 0:  # 只处理文件名列
                path = item.data(Qt.UserRole)
                if path:
                    files.append(path)
        
        if not files:
            return
        
        # 记录拖拽的文件
        self._drag_files = files
        
        # 创建拖拽对象
        drag = QDrag(self)
        mime_data = QMimeData()
        
        # 设置文件URL
        urls = [QUrl.fromLocalFile(str(f)) for f in files]
        mime_data.setUrls(urls)
        drag.setMimeData(mime_data)
        
        # 执行拖拽（只支持复制操作）
        drag.exec(Qt.CopyAction)
        
        # 清空记录
        self._drag_files = []
    
    def dragEnterEvent(self, event):
        """拖拽进入事件"""
        if self.drop_blocked:
            event.ignore()
            return
        if event.mimeData().hasUrls():
            self._update_drop_indicator(event.pos())
            event.acceptProposedAction()
        else:
            event.ignore()
    
    def dragMoveEvent(self, event):
        """拖拽移动事件"""
        if self.drop_blocked:
            event.ignore()
            return
        if event.mimeData().hasUrls():
            # 实时更新目标行高亮与提示
            self._update_drop_indicator(event.pos())
            event.acceptProposedAction()
        else:
            event.ignore()
    
    def dragLeaveEvent(self, event):
        """拖拽离开事件"""
        self._clear_drop_indicator()
        event.accept()
    
    def dropEvent(self, event):
        """拖拽放下事件"""
        if self.drop_blocked:
            event.ignore()
            return
        if event.mimeData().hasUrls():
            # 私信分区：右侧 1/3 松手 → 交私信面板处理（不加入同步列表）
            in_chat = self._chat_zone
            # 先清理指示，再执行放下逻辑
            self._clear_drop_indicator()
            # 获取拖拽的文件
            urls = event.mimeData().urls()
            files = [url.toLocalFile() for url in urls]

            if in_chat:
                self.chat_drop.emit(files)
                event.acceptProposedAction()
                return

            # 获取目标位置
            target_path = self._get_drop_target(event.pos())
            
            # 检查是否是内部拖拽
            is_internal = event.source() == self
            
            # 发送信号，让父控件处理
            self.files_dragged.emit(files, target_path, is_internal)
            event.acceptProposedAction()
        else:
            event.ignore()
    
    def _update_drop_indicator(self, pos):
        """根据鼠标位置更新拖拽目标指示（蓝高亮 + "放入 XX" 提示）

        悬停文件夹行 -> 高亮该行并提示放入该文件夹；否则提示放入当前目录（不高亮行，
        因为内部拖拽是"移动进文件夹"，而非重排顺序，插入线会误导）。
        """
        # 私信分区：右侧 1/3 → 提示"松手以私信至目标"，不高亮任何行
        if pos.x() >= self.viewport().width() * self._chat_zone_ratio:
            self._set_chat_zone(True)
            self._drop_highlight.hide()
            self._drop_target_row = -1
            self._drop_hint.setText(I18n.tr('chat_drop_hint'))
            self._drop_hint.adjustSize()
            self._drop_hint.move(12, 0)
            self._drop_hint.show()
            self._drop_hint.raise_()
            return

        self._set_chat_zone(False)

        item = self.itemAt(pos)
        target_row = -1
        hint_text = ""

        if item:
            path_item = self.item(item.row(), 0)
            path = path_item.data(Qt.UserRole) if path_item else None
            try:
                is_dir = bool(path) and Path(path).is_dir()
            except Exception:
                is_dir = False
            if is_dir:
                target_row = item.row()
                hint_text = f"放入 {Path(path).name}"
            else:
                # 悬停在文件行上：目标仍是当前目录
                hint_text = "放入当前目录"
        else:
            # 空白区域：目标为当前目录
            hint_text = "放入当前目录"

        if target_row >= 0:
            # 更新高亮块，使其覆盖目标文件夹整行
            row_y = self.rowViewportPosition(target_row)
            row_h = self.rowHeight(target_row)
            self._drop_highlight.setGeometry(QRect(0, row_y, self.viewport().width(), row_h))
            self._drop_highlight.show()
            self._drop_highlight.raise_()
            self._drop_target_row = target_row
        else:
            # 非文件夹目标，隐藏行高亮
            self._drop_highlight.hide()
            self._drop_target_row = -1

        # 更新提示标签（悬停文件夹时显示在其上方，否则固定在列表顶部）
        self._drop_hint.setText(hint_text)
        self._drop_hint.adjustSize()
        if target_row >= 0:
            hint_y = max(0, row_y - self._drop_hint.height() - 4)
        else:
            hint_y = 0
        self._drop_hint.move(12, hint_y)
        self._drop_hint.show()
        self._drop_hint.raise_()
    
    def _clear_drop_indicator(self):
        """清除拖拽目标指示"""
        self._drop_highlight.hide()
        self._drop_hint.hide()
        self._drop_target_row = -1
        self._set_chat_zone(False)
    
    def _get_drop_target(self, pos):
        """获取拖拽目标路径"""
        # 获取鼠标位置对应的单元格
        item = self.itemAt(pos)
        if item:
            # 获取该行的文件路径
            row = item.row()
            name_item = self.item(row, 0)
            if name_item:
                path = name_item.data(Qt.UserRole)
                if path:
                    from pathlib import Path
                    path = Path(path)
                    # 如果是文件夹，返回该文件夹路径
                    if path.is_dir():
                        return str(path)
        
        # 如果没有目标或目标不是文件夹，返回空字符串（表示当前目录）
        return ""


def _replace_with_retry(src, dst, attempts: int = 5):
    """原子改名：目标被本机 FileProvider 共享读占用时 Windows 会拒绝改名
    （WinError 5/32），短退避重试等发送线程释放句柄（与 pull_file 同一策略）。"""
    last_err = None
    for i in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError as e:
            last_err = e
            time.sleep(0.05 * (i + 1))
    raise last_err


class FileCopyWorker(QThread):
    """文件复制工作线程"""

    # 信号
    progress_updated = Signal(int, int, int)  # 当前文件索引, 当前进度, 总进度
    file_started = Signal(str)  # 开始复制文件
    file_finished = Signal(str)  # 文件复制完成
    all_finished = Signal()  # 所有文件复制完成
    error_occurred = Signal(str)  # 发生错误
    cancelled = Signal()  # 复制被取消

    def __init__(self, file_paths: List[str], dest_path: Path):
        super().__init__()
        self.file_paths = file_paths
        self.dest_path = dest_path
        self._is_cancelled = False
        self._partial_files: List[Path] = []  # 记录部分复制的文件

    def run(self):
        """执行文件复制"""
        try:
            for idx, src_path in enumerate(self.file_paths):
                if self._is_cancelled:
                    break

                src = Path(src_path)
                if not src.exists():
                    continue

                dst = self.dest_path / src.name
                # 发送开始信号
                self.file_started.emit(src.name)

                # 兜底：目标为源自身或其子目录（自嵌套）会触发 copytree 自递归/自我覆盖，
                # 对目录与文件统一跳过该条目，避免崩溃与数据损坏。
                try:
                    if dst.resolve() == src.resolve() or dst.resolve().is_relative_to(src.resolve()):
                        continue
                except Exception:
                    pass

                tmp = None
                try:
                    if src.is_dir():
                        # 复制文件夹：先落 .part 临时目录，完成后再改名；.tcp_ 前缀
                        # 会被补扫的目录剪枝，对端/补扫都看不到半成品
                        if dst.exists():
                            from sync.file_manager import safe_rmtree
                            safe_rmtree(dst)
                        tmp = dst.with_name('.tcp_' + dst.name + '.part')
                        shutil.rmtree(tmp, ignore_errors=True)
                        shutil.copytree(src, tmp)
                        _replace_with_retry(tmp, dst)
                        tmp = None
                    else:
                        # 复制文件（分块复制以显示进度）
                        success = self._copy_file_with_progress(src, dst, idx)
                        if not success:
                            # 取消了复制（临时文件已由复制函数清理）
                            self.cancelled.emit()
                            return

                    # 发送完成信号（仅在未取消时）
                    self.file_finished.emit(str(dst))

                except Exception as e:
                    # 失败清理临时产物；文件复制失败时既有正式文件保持原样
                    if tmp is not None:
                        shutil.rmtree(tmp, ignore_errors=True)
                    self.error_occurred.emit(f"复制 {src.name} 失败: {str(e)}")

            # 发送完成信号（仅在未取消时）
            if not self._is_cancelled:
                self.all_finished.emit()

        except Exception as e:
            self.error_occurred.emit(f"复制过程出错: {str(e)}")

    def _copy_file_with_progress(self, src: Path, dst: Path, file_idx: int) -> bool:
        """分块复制文件并更新进度，返回是否成功完成（先写 .part 临时文件，完成再改名）"""
        file_size = src.stat().st_size
        chunk_size = 1024 * 1024  # 1MB
        copied = 0
        last_progress = -1
        tmp = dst.with_name('.tcp_' + dst.name + '.part')

        try:
            with open(src, 'rb') as f_src, open(tmp, 'wb') as f_dst:
                while copied < file_size and not self._is_cancelled:
                    chunk = f_src.read(chunk_size)
                    if not chunk:
                        break

                    f_dst.write(chunk)
                    copied += len(chunk)

                    # 计算进度百分比
                    progress = int(copied / file_size * 100)

                    # 只在进度变化超过1%时更新
                    if progress != last_progress:
                        self.progress_updated.emit(file_idx, progress, 0)
                        last_progress = progress

            if self._is_cancelled:
                tmp.unlink(missing_ok=True)
                return False

            # 复制元数据（仅在成功完成时），再原子改名成正式文件名；
            # 目标可能正被本机 FileProvider 共享读，改名需重试等待句柄释放
            shutil.copystat(src, tmp)
            _replace_with_retry(tmp, dst)
            return True

        except Exception as e:
            try:
                if tmp.exists():
                    tmp.unlink()
            except Exception:
                pass
            return False

    def cancel(self):
        """取消复制"""
        self._is_cancelled = True


# 搜索结果名称列的自定义数据角色（与 Qt.UserRole 的绝对路径并存）
SEARCH_NAME_ROLE = Qt.UserRole + 1


class _SearchNameDelegate(QStyledItemDelegate):
    """搜索结果名称列：命中关键词高亮；非搜索态完全沿用默认绘制。

    FileListWidget 的列 0 始终安装本委托：只有携带 SEARCH_NAME_ROLE 且
    keyword 非空时才接管绘制，保证普通文件列表外观零变化。
    """

    def __init__(self, parent=None, dark: bool = False):
        super().__init__(parent)
        self.keyword = ""
        # 表格自身带透明背景样式，其 QPalette.Window 会被算成黑色，
        # 因此主题明暗由 FileListWidget 创建时传入，而不是从 option.palette 推断
        self.dark = dark

    def paint(self, painter, option, index):
        name = index.data(SEARCH_NAME_ROLE)
        keyword = self.keyword
        if not keyword or not name:
            super().paint(painter, option, index)
            return

        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""
        style = opt.widget.style() if opt.widget else QApplication.style()
        style.drawControl(QStyle.CE_ItemViewItem, opt, painter, opt.widget)

        text_rect = style.subElementRect(
            QStyle.SE_ItemViewItemText, opt, opt.widget)
        if text_rect.width() <= 0:
            return

        fm = QFontMetrics(opt.font)
        text = str(name)
        idx = text.lower().find(keyword.lower())
        selected = bool(opt.state & QStyle.State_Selected)
        if selected:
            base_color = opt.palette.color(QPalette.HighlightedText)
            hit_color = base_color
        else:
            base_color = opt.palette.color(QPalette.Text)
            # 与全局交互主色（#339af0）保持一致；深色背景用更亮的同色阶
            hit_color = (QColor("#4dabf7") if self.dark
                         else QColor("#339af0"))

        painter.save()
        painter.setClipRect(text_rect)
        painter.setFont(opt.font)

        if fm.horizontalAdvance(text) <= text_rect.width():
            segments = []
            if idx < 0:
                segments.append((text, base_color))
            else:
                if idx > 0:
                    segments.append((text[:idx], base_color))
                segments.append((text[idx:idx + len(keyword)], hit_color))
                if idx + len(keyword) < len(text):
                    segments.append((text[idx + len(keyword):], base_color))

            x = text_rect.left()
            y = (text_rect.top()
                 + (text_rect.height() + fm.ascent() - fm.descent()) // 2)
            for segment, color in segments:
                painter.setPen(color)
                painter.drawText(x, y, segment)
                x += fm.horizontalAdvance(segment)
        else:
            painter.setPen(base_color)
            painter.drawText(
                text_rect, Qt.AlignVCenter | Qt.AlignLeft,
                fm.elidedText(text, Qt.ElideMiddle, text_rect.width()))

        painter.restore()


class FileListWidget(QWidget):
    """文件列表组件"""

    # 信号 - 所有同步信号由 UI 操作触发
    file_added = Signal(str)  # 文件添加信号（本地操作触发）
    file_deleted = Signal(str)  # 文件删除信号（本地操作触发）
    file_renamed = Signal(str, str)  # 文件重命名信号（旧名，新名）
    dir_created = Signal(str)  # 目录创建信号（本地操作触发）
    chat_files_dropped = Signal(list)  # 私信投递：拖至列表右侧 1/3 松手（文件列表）
    chat_zone_hover = Signal(bool)  # 拖拽是否悬停私信分区（转发自表格，联动私信手柄）
    mobile_access_requested = Signal()  # 点击顶栏手机图标：展开手机访问浮层

    def __init__(self, folder_path: Path, parent=None):
        super().__init__(parent)
        self.folder_path = folder_path
        self.current_path = folder_path

        # 上次文件对话框使用的目录（实例变量，重启程序后自动重置）
        self._last_dialog_dir: Optional[str] = None

        # 剪贴板
        self.clipboard_files: List[Path] = []
        self.clipboard_is_cut = False
        
        # 同步文件集合（正在同步的文件，用于避免循环同步）
        self._syncing_files: Set[str] = set()
        self._syncing_lock = threading.Lock()
        
        # 标记是否正在接收远程文件（刷新文件列表时不触发同步）
        self._receiving_remote = False

        # ========== 搜索模式状态 ==========
        self._search_mode = False
        self._search_generation = 0        # 代际号：只接受最新一次搜索的结果
        self._search_keyword = ""
        self._search_results = []
        self._search_summary = ""
        self._search_worker = None
        self._search_workers = []          # 在途 worker，关闭时逐个取消
        self._search_debounce = QTimer(self)
        self._search_debounce.setSingleShot(True)
        self._search_debounce.setInterval(250)
        self._search_debounce.timeout.connect(self._run_search)

        # 顶部悬浮提示的停留时长（毫秒），演示/测试时可调慢
        self._toast_hold_ms = 1500
        
        # 取消传输回调（由 SyncWindow 设置，直接调用避免 Qt 信号异步性问题）
        self._cancel_transfer_callback = None

        # 只读权限（连接端由主机端权限帧驱动）：禁止添加/修改同步列表，拖拽保存不受限
        self._readonly = False

        # 屏顶放置条（DropZone）。同步窗口最小化时，替换确认/复制进度/完成动画
        # 由放置胶囊承接，替代本窗口内的确认弹窗与进度对话框。
        self._drop_zone = None
        self._capsule_pending = None       # 待确认的 (file_paths, target_dir)
        self._capsule_current_name = ""    # 胶囊进度状态下的当前文件名
        self._capsule_copying = False      # 胶囊复制进行中（防重复启动）
        # 在途复制线程的强引用：连续添加文件会有多个 FileCopyWorker 并存，
        # 只保存"最新一个"会让旧线程失去引用、在 run() 结束时被回收即闪退
        self._copy_workers = set()

        self.init_ui()
        self.load_files()

    def set_drop_zone(self, dz):
        """绑定屏顶放置条。同步窗口最小化时把替换确认/复制进度路由到放置胶囊。"""
        if self._drop_zone is not None:
            try:
                self._drop_zone.confirm_clicked.disconnect(self._on_capsule_confirm)
            except Exception:
                pass
        self._drop_zone = dz
        if dz is not None:
            dz.confirm_clicked.connect(self._on_capsule_confirm)
    
    def set_cancel_transfer_callback(self, callback):
        """设置取消传输回调函数
        
        Args:
            callback: 回调函数，签名为 callback(rel_path: str)
        """
        self._cancel_transfer_callback = callback
    
    # ========== 同步标记方法 ==========
    
    def mark_syncing(self, path: str):
        """
        标记文件正在同步（发送或接收）
        用于区分本地操作和远程写入
        
        Args:
            path: 文件路径（相对路径或绝对路径）
        """
        normalized = str(path).replace('\\', '/')
        with self._syncing_lock:
            self._syncing_files.add(normalized)
    
    def unmark_syncing(self, path: str):
        """
        取消标记文件正在同步
        
        Args:
            path: 文件路径
        """
        normalized = str(path).replace('\\', '/')
        with self._syncing_lock:
            self._syncing_files.discard(normalized)
    
    def is_syncing(self, path: str) -> bool:
        """
        检查文件是否正在同步
        
        Args:
            path: 文件路径
        Returns:
            True: 正在同步，不应触发同步信号
            False: 本地操作，应触发同步信号
        """
        normalized = str(path).replace('\\', '/')
        with self._syncing_lock:
            return normalized in self._syncing_files
    
    def set_receiving_remote(self, receiving: bool):
        """
        设置是否正在接收远程文件
        接收远程文件时刷新列表不会触发同步信号
        
        Args:
            receiving: 是否正在接收
        """
        self._receiving_remote = receiving
    
    def init_ui(self):
        """初始化界面"""
        # 主题适配图标颜色（与表格选中色同一套亮度判定）
        # 提前计算：工具栏搜索按钮与下方快捷操作栏共用同一套图标色
        _win = self.palette().color(self.palette().ColorRole.Window)
        _lum = 0.299 * _win.red() + 0.587 * _win.green() + 0.114 * _win.blue()
        self._act_icon = "#212529" if _lum > 128 else "#e9ecef"
        self._act_icon_disabled = "#b9bec6" if _lum > 128 else "#4f545b"
        self._act_hover = "rgba(0, 0, 0, 0.06)" if _lum > 128 else "rgba(255, 255, 255, 0.09)"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        
        # 工具栏
        toolbar = QWidget()
        toolbar_layout = QHBoxLayout(toolbar)
        # 顶部边距为 0：使"返回上级"和"路径框"的上边缘与左侧"房间信息卡片"顶部对齐
        toolbar_layout.setContentsMargins(5, 0, 5, 5)
        
        # 返回上级按钮
        self.back_btn = QPushButton(I18n.tr('go_up'))
        self.back_btn.setFixedWidth(80)
        self.back_btn.clicked.connect(self.go_back)
        toolbar_layout.addWidget(self.back_btn)
        
        # 当前路径
        self.path_edit = UnderlineEdit()
        self.path_edit.setReadOnly(True)
        toolbar_layout.addWidget(self.path_edit)

        # 统一"返回上级"按钮与路径框的垂直高度，保证两者一致。
        # 不使用 QSS 指定 margin（会启用基础样式、压低原生控件外观），以路径框高度为基准对齐
        _bar_h = self.path_edit.sizeHint().height()
        self.back_btn.setFixedHeight(_bar_h)
        self.path_edit.setFixedHeight(_bar_h)

        # 搜索按钮（路径框右侧）：点击进入/退出搜索模式
        self.search_btn = QPushButton(self)
        self.search_btn.setToolTip(I18n.tr('search'))
        self.search_btn.setFixedSize(30, _bar_h)
        self.search_btn.setCursor(Qt.PointingHandCursor)
        self.search_btn.setIcon(self._render_svg_icon(_SVG_SEARCH))
        self.search_btn.setIconSize(QSize(16, 16))
        self.search_btn.setStyleSheet(f"""
            QPushButton {{ background: transparent; border: none; border-radius: 6px; }}
            QPushButton:hover {{ background: {self._act_hover}; }}
        """)
        self.search_btn.clicked.connect(self.toggle_search_mode)
        toolbar_layout.addWidget(self.search_btn)

        # 手机访问按钮（路径框右侧）：点击展开手机访问浮层（开关 / 二维码）
        self.mobile_btn = QPushButton(self)
        self.mobile_btn.setToolTip(I18n.tr('mobile_access'))
        self.mobile_btn.setFixedSize(30, _bar_h)
        self.mobile_btn.setCursor(Qt.PointingHandCursor)
        self.mobile_btn.setIcon(self._render_svg_icon(_SVG_PHONE))
        self.mobile_btn.setIconSize(QSize(16, 16))
        self.mobile_btn.setStyleSheet(f"""
            QPushButton {{ background: transparent; border: none; border-radius: 6px; }}
            QPushButton:hover {{ background: {self._act_hover}; }}
        """)
        self.mobile_btn.clicked.connect(lambda: self.mobile_access_requested.emit())
        toolbar_layout.addWidget(self.mobile_btn)
        self._mobile_active = False

        # 搜索输入：路径框在搜索态切换为可编辑；回车立即搜索、Esc 退出
        self.path_edit.installEventFilter(self)
        self.path_edit.textChanged.connect(self._on_search_text_changed)
        
        # 刷新按钮（已注释：远程/本地变化均有自动刷新，此手动按钮冗余，暂不删除、保留逻辑）
        # refresh_btn = QPushButton(I18n.tr('refresh'))
        # refresh_btn.setFixedWidth(60)
        # refresh_btn.clicked.connect(self.load_files)
        # toolbar_layout.addWidget(refresh_btn)
        
        layout.addWidget(toolbar)
        
        # 快捷操作栏（Win11 命令栏样式：仅图标按钮，启用状态随选中/投递状态联动）
        action_bar = QWidget()
        action_bar_layout = QHBoxLayout(action_bar)
        action_bar_layout.setContentsMargins(6, 2, 6, 2)
        action_bar_layout.setSpacing(2)

        self._new_folder_btn = self._make_action_btn(
            _SVG_NEW_FOLDER, I18n.tr('new_folder'), self.on_new_folder)
        action_bar_layout.addWidget(self._new_folder_btn)

        self._copy_btn = self._make_action_btn(
            _SVG_COPY, I18n.tr('copy'), self.copy_files)
        action_bar_layout.addWidget(self._copy_btn)

        self._cut_btn = self._make_action_btn(
            _SVG_CUT, I18n.tr('cut'), self.cut_files)
        action_bar_layout.addWidget(self._cut_btn)

        self._paste_btn = self._make_action_btn(
            _SVG_PASTE, I18n.tr('paste'), self.paste_files)
        action_bar_layout.addWidget(self._paste_btn)

        # 分组分隔线（复制/剪切/粘贴 与 重命名/删除 之间）
        act_vline = QFrame()
        act_vline.setFrameShape(QFrame.VLine)
        act_vline.setFrameShadow(QFrame.Plain)
        act_vline.setFixedHeight(16)
        action_bar_layout.addSpacing(4)
        action_bar_layout.addWidget(act_vline)
        action_bar_layout.addSpacing(4)

        self._rename_btn = self._make_action_btn(
            _SVG_RENAME, I18n.tr('rename'), self.rename_file)
        action_bar_layout.addWidget(self._rename_btn)

        self._delete_btn = self._make_action_btn(
            _SVG_DELETE, I18n.tr('delete'), self.delete_files)
        action_bar_layout.addWidget(self._delete_btn)

        action_bar_layout.addStretch()

        # 右侧：总体同步状态（同步中 / 已同步 / 等待中），由 SyncWindow 驱动
        self._sync_chip = SyncStatusChip()
        action_bar_layout.addWidget(self._sync_chip, 0, Qt.AlignVCenter)
        action_bar_layout.addSpacing(10)

        # 右侧状态指示：已选数量（随选中状态实时更新）
        self._sel_status_label = QLabel()
        self._sel_status_label.setStyleSheet(
            f"color: {'#6c757d' if _lum > 128 else '#9a9ea6'}; font-size: 12px;")
        action_bar_layout.addWidget(self._sel_status_label, 0, Qt.AlignVCenter)

        layout.addWidget(action_bar)
        
        # 文件列表表格
        self.table = DragableTableWidget()
        # 整行统一高亮（类似系统文件管理器）：关闭网格线切口，并消掉每格焦点框
        self.table.setShowGrid(False)
        win = self.palette().color(self.palette().ColorRole.Window)
        luminance = 0.299 * win.red() + 0.587 * win.green() + 0.114 * win.blue()
        if luminance > 128:  # 浅色主题
            divider, sel_bg, sel_fg = "#ececf0", "#dee2e6", "#212529"
        else:  # 深色主题
            divider, sel_bg, sel_fg = "#2b2b2f", "#3a3a3e", "#e9ecef"
        self.table.setStyleSheet(f"""
            QTableWidget {{ background: transparent; border: none; }}
            QTableWidget::item {{ border: none; border-bottom: 1px solid {divider}; padding: 6px; }}
            QTableWidget::item:focus, QTableWidget:focus {{ outline: none; }}
            QTableWidget::item:selected {{ background: {sel_bg}; color: {sel_fg}; }}
        """)
        self.table.setColumnCount(3)
        self.table.setHorizontalHeaderLabels([
            I18n.tr('file_name'),
            I18n.tr('file_size'),
            I18n.tr('file_modified')
        ])

        # 禁用编辑（避免双击时进入编辑模式）
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)

        # 设置表头
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        
        # 连接拖拽信号
        self.table.files_dragged.connect(self._handle_files_dragged)
        # 私信分区拖放：右侧 1/3 松手 → 转发给同步窗口转交私信面板
        self.table.chat_drop.connect(self._on_chat_drop)
        # 拖拽悬停私信分区 → 转发给同步窗口联动私信手柄预展开
        self.table.chat_zone_hover.connect(self.chat_zone_hover.emit)

        # 双击事件
        self.table.cellDoubleClicked.connect(self.on_double_click)
        # 双击空白区域 → 在鼠标位置弹出添加文件/文件夹菜单
        self.table.empty_area_double_clicked.connect(self.on_add_via_double_click)
        
        # 右键菜单
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self.show_context_menu)

        # 快捷操作栏按钮启用状态随选中变化实时刷新
        self.table.itemSelectionChanged.connect(self._update_action_states)

        layout.addWidget(self.table)

        # 拖拽提示悬浮层（透明，不影响表格操作）
        self.drag_hint_label = QLabel(I18n.tr('drag_files_hint'))
        self.drag_hint_label.setAlignment(Qt.AlignCenter)
        self.drag_hint_label.setStyleSheet("color: #868e96; font-size: 14px; background: transparent;")
        self.drag_hint_label.setAttribute(Qt.WA_TransparentForMouseEvents)  # 不接收鼠标事件
        self.drag_hint_label.setParent(self.table)  # 设置父控件为表格
        self.drag_hint_label.hide()  # 默认隐藏

        # 搜索空态覆盖层（父控件为表格，透明鼠标，不拦截选择/拖拽）
        self._search_overlay = QWidget(self.table)
        self._search_overlay.setAttribute(Qt.WA_TransparentForMouseEvents)
        overlay_layout = QVBoxLayout(self._search_overlay)
        overlay_layout.setContentsMargins(20, 20, 20, 20)
        overlay_layout.setSpacing(6)
        self._search_title = QLabel()
        self._search_title.setAlignment(Qt.AlignCenter)
        self._search_subtitle = QLabel()
        self._search_subtitle.setAlignment(Qt.AlignCenter)
        title_color = self.palette().color(QPalette.Text).name()
        subtitle_color = self.palette().color(QPalette.PlaceholderText).name()
        self._search_title.setStyleSheet(
            f"color: {title_color}; font-size: 16px; font-weight: 600;")
        self._search_subtitle.setStyleSheet(
            f"color: {subtitle_color}; font-size: 12px;")
        overlay_layout.addWidget(self._search_title)
        overlay_layout.addWidget(self._search_subtitle)
        self._search_overlay.hide()

        # 名称列委托：搜索态高亮命中片段，普通列表走默认绘制
        self._name_delegate = _SearchNameDelegate(
            self.table, dark=_lum <= 128)
        self.table.setItemDelegateForColumn(0, self._name_delegate)

        # 更新路径显示
        self.update_path_display()

        # 初始状态（无选中、无投递内容：仅"新建文件夹"可用）
        self._update_action_states()
    
    def _make_action_btn(self, svg: str, tooltip: str, slot) -> QPushButton:
        """创建快捷操作栏图标按钮：统一尺寸、线条图标、悬浮浅灰底，禁用态灰色。

        QIcon 同时注册 Normal / Disabled 两种模式的位图（渲染为 2 倍尺寸保证高分屏清晰），
        禁用时按钮自动使用灰色版本，与右键菜单的启用语义保持一致。
        """
        btn = QPushButton(self)
        btn.setToolTip(tooltip)
        btn.setFixedSize(30, 30)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setIcon(self._render_svg_icon(svg))
        btn.setIconSize(QSize(18, 18))
        btn.setStyleSheet(f"""
            QPushButton {{ background: transparent; border: none; border-radius: 6px; }}
            QPushButton:hover {{ background: {self._act_hover}; }}
        """)
        btn.clicked.connect(slot)
        return btn

    def _render_svg_icon(self, svg: str, normal: str = None,
                         disabled: str = None) -> QIcon:
        """将线条 SVG 渲染为带 Normal/Disabled 双模式的 QIcon（2 倍尺寸，高分屏清晰）。

        normal / disabled 省略时沿用操作栏的主题图标色；搜索按钮的红色叉号单独指定。
        """
        icon = QIcon()
        for mode, color in (
            (QIcon.Normal, normal or self._act_icon),
            (QIcon.Disabled, disabled or self._act_icon_disabled),
        ):
            renderer = QSvgRenderer(bytearray(svg.replace('%C%', color).encode('utf-8')))
            pix = QPixmap(36, 36)
            pix.fill(Qt.transparent)
            painter = QPainter(pix)
            renderer.render(painter)
            painter.end()
            icon.addPixmap(pix, mode)
        return icon

    def set_sync_state(self, state: str):
        """设置操作栏总体同步状态：syncing / synced / waiting（由 SyncWindow 驱动）。"""
        self._sync_chip.set_state(state)

    def set_mobile_active(self, active: bool):
        """手机网页访问服务是否开启：开启时顶栏手机图标显示强调色。"""
        self._mobile_active = bool(active)
        normal = '#339af0' if self._mobile_active else None
        self.mobile_btn.setIcon(self._render_svg_icon(_SVG_PHONE, normal=normal))

    def _update_action_states(self):
        """刷新快捷操作栏按钮启用状态与右侧状态指示（与右键菜单同一套判定逻辑）。"""
        has_selection = len(self.get_selected_files()) > 0
        selected_rows = self.table.selectionModel().selectedRows()
        if self._readonly:
            # 只读：禁用全部修改类操作（添加/新建/复制/剪切/粘贴/重命名/删除）
            self._new_folder_btn.setEnabled(False)
            self._copy_btn.setEnabled(False)
            self._cut_btn.setEnabled(False)
            self._paste_btn.setEnabled(False)
            self._rename_btn.setEnabled(False)
            self._delete_btn.setEnabled(False)
        else:
            # 搜索态没有“当前目录”语义，新建与粘贴一律禁用
            self._new_folder_btn.setEnabled(
                not has_selection and not self._search_mode)
            self._copy_btn.setEnabled(has_selection)
            self._cut_btn.setEnabled(has_selection)
            self._paste_btn.setEnabled(
                not self._search_mode and len(self.clipboard_files) > 0)
            self._rename_btn.setEnabled(len(selected_rows) == 1)
            self._delete_btn.setEnabled(has_selection)

        # 右侧状态指示：有选中项时显示已选数量；搜索态未选中时回落到扫描结果
        if self._search_mode and not selected_rows:
            self._sel_status_label.setText(self._search_summary)
        else:
            self._sel_status_label.setText(
                I18n.tr('selected_count', count=len(selected_rows)))

    # ========== 搜索模式 ==========

    def toggle_search_mode(self):
        """搜索按钮：进入或退出搜索模式。"""
        if self._search_mode:
            self.exit_search_mode()
        else:
            self.enter_search_mode()

    def enter_search_mode(self):
        """进入搜索：路径框变为输入框，列表清空并显示「搜索模式」空态。"""
        if self._search_mode:
            return

        self._search_mode = True
        self._search_generation += 1
        self._search_keyword = ""
        self._search_results = []
        self._search_summary = ""

        self.table.setRowCount(0)
        self.table.clearSelection()
        self.table.drop_blocked = True
        self.drag_hint_label.hide()
        self.back_btn.setEnabled(False)
        self.search_btn.setToolTip(I18n.tr('exit_search'))
        self.search_btn.setIcon(
            self._render_svg_icon(_SVG_SEARCH_CLOSE, "#e03131", "#e03131"))

        self.path_edit.setReadOnly(False)
        self.path_edit.setPlaceholderText(I18n.tr('search_placeholder'))
        self.path_edit.clear()

        self._update_action_states()
        self._show_search_overlay(I18n.tr('search_mode'),
                                  I18n.tr('search_hint'))
        self._update_search_summary("")
        self.path_edit.setFocus()

    def exit_search_mode(self):
        """退出搜索：恢复路径、列头、目录列表与按钮状态。"""
        if not self._search_mode:
            return

        self._search_debounce.stop()
        self._search_generation += 1
        self._cancel_search_worker()

        self._search_mode = False
        self._search_keyword = ""
        self._search_results = []
        self._search_summary = ""
        self._hide_search_overlay()

        self.search_btn.setToolTip(I18n.tr('search'))
        self.search_btn.setIcon(self._render_svg_icon(_SVG_SEARCH))
        self.table.drop_blocked = False
        self.path_edit.setReadOnly(True)
        self.path_edit.setPlaceholderText("")
        self.path_edit.blockSignals(True)
        self.path_edit.clear()
        self.path_edit.blockSignals(False)
        self.update_path_display()

        self.table.setHorizontalHeaderLabels([
            I18n.tr('file_name'),
            I18n.tr('file_size'),
            I18n.tr('file_modified'),
        ])
        self._name_delegate.keyword = ""

        self._refresh_after_mutation()
        self._update_action_states()
        self.table.setFocus()

    def eventFilter(self, obj, event):
        """搜索输入框的 Esc / Enter 处理。"""
        if obj is self.path_edit and self._search_mode:
            if event.type() == QEvent.KeyPress:
                key = event.key()
                if key == Qt.Key_Escape:
                    self.exit_search_mode()
                    return True
                if key in (Qt.Key_Return, Qt.Key_Enter):
                    self._search_debounce.stop()
                    self._run_search()
                    return True
        return super().eventFilter(obj, event)

    def _on_search_text_changed(self, text):
        """关键词变化：空则回到搜索空态，非空则去抖后启动扫描。"""
        if not self._search_mode:
            return

        # 每次输入变化立即作废旧任务与旧结果代际，避免迟到结果覆盖
        self._search_generation += 1
        self._search_debounce.stop()
        self._cancel_search_worker()

        keyword = (text or "").strip()
        self._search_keyword = keyword

        if not keyword:
            self._search_results = []
            self.table.setRowCount(0)
            self._update_search_summary("")
            self._show_search_overlay(I18n.tr('search_mode'),
                                      I18n.tr('search_hint'))
            self._update_action_states()
            return

        self._update_search_summary(I18n.tr('searching'))
        if not self._search_results:
            self._show_search_overlay(I18n.tr('searching'),
                                      I18n.tr('searching_hint'))
        self._search_debounce.start()

    def _run_search(self):
        """启动一次后台扫描（代际号保证只接受本次结果）。"""
        if not self._search_mode or not self._search_keyword:
            return

        self._search_debounce.stop()
        self._search_generation += 1
        self._cancel_search_worker()

        generation = self._search_generation
        worker = FileSearchWorker(
            self.current_path, self._search_keyword, generation, self)
        self._search_worker = worker
        self._search_workers.append(worker)
        worker.results_ready.connect(self._on_search_results)
        worker.finished.connect(
            lambda w=worker: self._on_search_worker_finished(w))

        self._search_started_at = time.monotonic()
        self._update_search_summary(I18n.tr('searching'))
        worker.start()

    def _on_search_results(self, generation, results, scanned, truncated):
        """接收后台扫描结果：代际不匹配直接丢弃。"""
        if not self._search_mode or generation != self._search_generation:
            return

        self._search_results = results or []
        started = getattr(self, '_search_started_at', time.monotonic())
        elapsed = max(0.0, time.monotonic() - started)
        self._populate_search_results(self._search_results, truncated, elapsed)

    def _populate_search_results(self, results, truncated, elapsed):
        """渲染版本 C 结果：目录分组 + 命中高亮 + 所在位置列。"""
        self.table.setHorizontalHeaderLabels([
            I18n.tr('file_name'),
            I18n.tr('file_size'),
            I18n.tr('search_location'),
        ])
        self._name_delegate.keyword = self._search_keyword

        self.table.setUpdatesEnabled(False)
        try:
            self.table.clearContents()
            self.table.setRowCount(0)

            if not results:
                self._show_search_overlay(
                    I18n.tr('search_no_results'),
                    I18n.tr('search_no_results_hint'))
                self._update_search_summary(
                    I18n.tr('search_count', count=0))
                return

            groups = []
            for item_data in results:
                parent = item_data.get('parent') or '.'
                if not groups or groups[-1][0] != parent:
                    groups.append((parent, []))
                groups[-1][1].append(item_data)

            header_color = self.palette().color(QPalette.PlaceholderText)
            row = 0
            for parent, group_items in groups:
                display_parent = self._display_search_parent(parent)

                header_item = QTableWidgetItem(
                    f"{display_parent} · {len(group_items)} "
                    f"{I18n.tr('search_items')}")
                header_item.setFlags(Qt.NoItemFlags)
                header_item.setForeground(QBrush(header_color))
                header_font = header_item.font()
                header_font.setBold(True)
                header_item.setFont(header_font)
                self.table.insertRow(row)
                self.table.setItem(row, 0, header_item)
                # 其余列也放入不可选中的空 item：否则框选会高亮组头行的
                # 「大小」「所在位置」单元格（空单元格默认可选）
                for col in (1, 2):
                    filler = QTableWidgetItem("")
                    filler.setFlags(Qt.NoItemFlags)
                    self.table.setItem(row, col, filler)
                row += 1

                for item_data in group_items:
                    is_dir = bool(item_data.get('is_dir'))
                    abs_path = str(item_data.get('path') or '')
                    name = str(item_data.get('name') or '')

                    self.table.insertRow(row)
                    name_item = QTableWidgetItem("")
                    name_item.setIcon(QIcon.fromTheme(
                        "folder" if is_dir else "text-x-generic"))
                    name_item.setData(Qt.UserRole, abs_path)
                    name_item.setData(SEARCH_NAME_ROLE, name)
                    name_item.setToolTip(abs_path)
                    self.table.setItem(row, 0, name_item)

                    if is_dir:
                        size_text = "—"
                    else:
                        size_text = self.format_size(
                            int(item_data.get('size') or 0))
                    size_item = QTableWidgetItem(size_text)
                    size_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    self.table.setItem(row, 1, size_item)

                    location_item = QTableWidgetItem(display_parent)
                    self.table.setItem(row, 2, location_item)
                    row += 1

            self.table.clearSelection()
            self._hide_search_overlay()

            summary = I18n.tr('search_summary', count=len(results),
                              seconds=f"{elapsed:.2f}")
            if truncated:
                summary = f"{summary} · {I18n.tr('search_truncated')}"
            self._update_search_summary(summary)
        finally:
            self.table.setUpdatesEnabled(True)

    @staticmethod
    def _display_search_parent(parent: str) -> str:
        """相对目录显示：根目录用 /。"""
        return "/" if parent in ("", ".") else parent

    def _show_search_overlay(self, title: str, subtitle: str):
        """显示表格中央的搜索空态。"""
        self._search_title.setText(title)
        self._search_subtitle.setText(subtitle)
        self._search_subtitle.setVisible(bool(subtitle))
        self._search_overlay.show()
        self._center_search_overlay()
        self._search_overlay.raise_()

    def _hide_search_overlay(self):
        self._search_overlay.hide()

    def _center_search_overlay(self):
        """把搜索空态覆盖层居中于表格可视区域。"""
        if self._search_overlay.isHidden():
            return
        hint = self._search_overlay.sizeHint()
        width = min(max(hint.width(), 200), max(self.table.width() - 40, 200))
        height = hint.height()
        self._search_overlay.resize(width, height)
        x = max(0, (self.table.width() - width) // 2)
        y = max(0, (self.table.height() - height) // 2)
        self._search_overlay.move(x, y)

    def _update_search_summary(self, text: str):
        self._search_summary = text or ""
        # 有选中项时右上角显示已选数量，摘要只作后备，等取消选中后再呈现
        if self._search_mode and not self.table.selectionModel().selectedRows():
            self._sel_status_label.setText(self._search_summary)

    def _wait_keep_painting(self, seconds: float):
        """等待文件句柄释放：只处理绘制事件，窗口不假死且不会重入用户操作。"""
        import time
        from PySide6.QtCore import QEventLoop
        from PySide6.QtWidgets import QApplication
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            QApplication.processEvents(QEventLoop.ExcludeUserInputEvents)
            time.sleep(0.01)

    @staticmethod
    def _rename_force(src, dst):
        """移动/改名；Windows 下只读对象拒绝 rename，先清只读位再重试。"""
        try:
            return src.rename(dst)
        except OSError:
            from sync.file_manager import clear_readonly
            clear_readonly(str(src))
            return src.rename(dst)

    @staticmethod
    def _unlink_force(path):
        """删除文件；Windows 下只读文件拒绝删除，先清只读位再重试。"""
        try:
            path.unlink()
        except OSError:
            from sync.file_manager import clear_readonly
            clear_readonly(str(path))
            path.unlink()

    def _refresh_after_mutation(self):
        """本地增删改完成后刷新视图：搜索态重新扫描，普通态刷新当前目录。"""
        if not self._search_mode:
            self.load_files()
            return
        # 结果已失效：按当前关键词重新扫描（操作后的文件可能不再匹配而消失）
        self._search_results = []
        if self._search_keyword:
            # 立即清掉旧行并显示"搜索中"，不让重扫完成前的残留行仍可被双击/删除
            self.table.clearContents()
            self.table.setRowCount(0)
            self._show_search_overlay(I18n.tr('searching'),
                                      I18n.tr('searching_hint'))
            self._run_search()
        else:
            self.table.setRowCount(0)
            self._show_search_overlay(I18n.tr('search_mode'),
                                      I18n.tr('search_hint'))
            self._update_search_summary("")
        self._update_action_states()

    def _cancel_search_worker(self):
        """取消当前搜索任务（不阻塞等待）。"""
        worker = self._search_worker
        self._search_worker = None
        if worker is not None:
            try:
                worker.cancel()
            except Exception:
                pass

    def _on_search_worker_finished(self, worker):
        """worker 结束后解除引用，避免 QThread 对象泄漏。"""
        try:
            if worker in self._search_workers:
                self._search_workers.remove(worker)
        except ValueError:
            pass
        if self._search_worker is worker:
            self._search_worker = None
        worker.deleteLater()

    def shutdown_search(self):
        """窗口关闭时取消所有在途扫描。

        已结束的线程直接释放；仍在运行线程先断开信号、脱离控件父级并暂存到
        模块级列表，由其 finished 信号自行回收——避免 QThread 运行中被销毁导致
        进程 abort，也不再让关窗阻塞等待慢盘扫描。
        """
        self._search_debounce.stop()
        workers = list(self._search_workers)
        for worker in workers:
            try:
                worker.cancel()
            except Exception:
                pass
        for worker in workers:
            try:
                if not worker.isRunning():
                    worker.deleteLater()
                    continue
                # 断开 results_ready / finished 上原有的槽，防止控件销毁后仍有回调
                for sig in (worker.results_ready, worker.finished):
                    try:
                        sig.disconnect()
                    except Exception:
                        pass
                worker.setParent(None)
                _DETACHED_SEARCH_WORKERS.append(worker)
                worker.finished.connect(
                    lambda w=worker: _reap_detached_search_worker(w))
                # 竞态：刚连上信号线程已结束，finished 不会再发，立即回收
                if not worker.isRunning():
                    _reap_detached_search_worker(worker)
            except Exception:
                pass
        for worker in workers:
            try:
                if worker.isRunning():
                    worker.wait(200)
            except Exception:
                pass
        self._search_workers = []
        self._search_worker = None

    def load_files(self):
        """加载文件列表"""
        # 搜索态下远程刷新/本地刷新不打断搜索结果
        if self._search_mode:
            return
        self.table.setRowCount(0)

        # 当前目录可能已被远程删除/改名：自动回退到最近的仍存在的祖先目录
        # 以根目录 folder_path 为上限，不越界；根目录自身失效时仅清空显示
        original = self.current_path
        target = self.current_path
        while (not target.exists() or not target.is_dir()) \
                and target != self.folder_path \
                and target.parent != target:
            target = target.parent
        if target != original and target.exists() and target.is_dir():
            self.current_path = target
            self.update_path_display()
            # 给出顶部悬浮提示
            self._show_toast(I18n.tr('toast_dir_changed'))

        if not self.current_path.exists() or not self.current_path.is_dir():
            self.drag_hint_label.hide()
            return

        # 获取文件列表（跳过传输临时文件 .tcp_*.part：它们仅在传输期间存在，
        # 与 FileManager.get_file_list_for_sync / 补扫的过滤规则一致，不应出现在列表）
        items = [it for it in self.current_path.iterdir()
                 if not (it.name.startswith('.tcp_') and it.name.endswith('.part'))]

        # 排序：文件夹在前，然后按名称排序
        items.sort(key=lambda x: (not x.is_dir(), x.name.lower()))

        # 根据文件列表显示/隐藏拖拽提示
        if not items:
            # 延迟显示悬浮提示（确保表格已渲染）
            from PySide6.QtCore import QTimer
            QTimer.singleShot(100, self._show_drag_hint)
        else:
            # 隐藏悬浮提示
            self.drag_hint_label.hide()

        # 添加文件到表格
        for item in items:
            # 条目可能在列出后/读取前被并发删除（远程重命名/删除期间的刷新），
            # 异常时直接跳过该条目，避免整次刷新崩溃。
            try:
                # 文件名
                is_dir = item.is_dir()
                name_item = QTableWidgetItem(item.name)
                if is_dir:
                    name_item.setIcon(QIcon.fromTheme("folder"))
                else:
                    name_item.setIcon(QIcon.fromTheme("text-x-generic"))

                # 文件大小/项目数量
                if is_dir:
                    try:
                        size_text = f"{len(list(item.iterdir()))} {I18n.tr('items')}"
                    except OSError:
                        size_text = "-"
                else:
                    size_text = self.format_size(item.stat().st_size)

                # 修改时间
                mtime_text = datetime.fromtimestamp(item.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")

                # 保存路径信息
                name_item.setData(Qt.UserRole, str(item))

                row = self.table.rowCount()
                self.table.insertRow(row)
                self.table.setItem(row, 0, name_item)

                size_item = QTableWidgetItem(size_text)
                size_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.table.setItem(row, 1, size_item)

                mtime_item = QTableWidgetItem(mtime_text)
                self.table.setItem(row, 2, mtime_item)
            except FileNotFoundError:
                # 该项已被并发删除（远程重命名/删除时刷新），跳过
                continue

    def _toast_card_style(self) -> str:
        """根据界面明暗主题自动生成卡片样式：自适应背景 + 1px 深灰描边"""
        win = self.palette().color(self.palette().ColorRole.Window)
        luminance = 0.299 * win.red() + 0.587 * win.green() + 0.114 * win.blue()
        if luminance > 128:  # 浅色主题
            bg, fg, border = (
                QColor(255, 255, 255), QColor(34, 38, 42), QColor(140, 140, 146)
            )
        else:  # 深色主题
            bg, fg, border = (
                QColor(58, 60, 64), QColor(244, 244, 244), QColor(108, 108, 114)
            )
        return (
            f"QLabel {{"
            f"  background-color: {bg.name()};"
            f"  color: {fg.name()};"
            f"  border: 1px solid {border.name()};"
            f"  border-radius: 8px;"
            f"  padding: 8px 18px;"
            f"  font-size: 13px;"
            f"}}"
        )

    def show_global_notification(self, message: str):
        """显示顶部全局通知（复用现有玻璃态 toast 卡片样式）"""
        self._show_toast(message)

    def set_readonly(self, ro: bool):
        """设置只读权限：禁用添加/修改同步列表的全部入口，并刷新操作栏状态。

        只读端仍可接收文件、拖拽保存到电脑任意位置、右键保存至电脑位置；
        无法添加（右键/顶部快捷/拖入窗口）、无法修改列表（重命名/删除/剪切粘贴/新建文件夹）。
        """
        self._readonly = ro
        self._update_action_states()

    def is_readonly(self) -> bool:
        return self._readonly

    def _reject_readonly(self) -> bool:
        """只读时拦截修改操作：提示后返回 True，由调用方中止执行。"""
        if self._readonly:
            self._show_toast(I18n.tr('toast_readonly'))
            return True
        return False

    def _show_toast(self, message: str):
        """顶部悬浮提示：淡入→停留→淡出"""
        if getattr(self, '_toast', None) is None:
            self._toast = QLabel(self)
            self._toast.setAlignment(Qt.AlignCenter)
            self._toast.setWordWrap(False)  # 单行显示
            self._toast.setAttribute(Qt.WA_TransparentForMouseEvents)
            self._toast_effect = QGraphicsOpacityEffect(self._toast)
            self._toast.setGraphicsEffect(self._toast_effect)
            # 首次触发时套用自适应明暗主题的卡片样式
            self._toast.setStyleSheet(self._toast_card_style())

        self._toast.setText(message)
        self._toast.adjustSize()
        self._center_toast()
        self._toast.raise_()
        self._toast.show()

        # 终止上一次动画，避免叠加
        if getattr(self, '_toast_anim', None) is not None:
            try:
                self._toast_anim.stop()
            except Exception:
                pass

        self._toast_effect.setOpacity(0.0)
        fade_in = QPropertyAnimation(self._toast_effect, b'opacity', self._toast)
        fade_in.setDuration(250)
        fade_in.setStartValue(0.0)
        fade_in.setEndValue(1.0)
        fade_in.setEasingCurve(QEasingCurve.InOutQuad)

        fade_out = QPropertyAnimation(self._toast_effect, b'opacity', self._toast)
        fade_out.setDuration(250)
        fade_out.setStartValue(1.0)
        fade_out.setEndValue(0.0)
        fade_out.setEasingCurve(QEasingCurve.InOutQuad)
        fade_out.finished.connect(self._toast.hide)

        self._toast_anim = QSequentialAnimationGroup(self._toast)
        self._toast_anim.addAnimation(fade_in)
        self._toast_anim.addPause(self._toast_hold_ms)
        self._toast_anim.addAnimation(fade_out)
        self._toast_anim.start()

    def _center_toast(self):
        """将悬浮提示水平居中于顶部（单行按内容自适应宽度）"""
        self._toast.adjustSize()
        w = min(self._toast.width(), self.width() - 24)
        x = (self.width() - w) // 2
        self._toast.resize(w, self._toast.height())
        self._toast.move(x, 10)

    def _show_drag_hint(self):
        """显示拖拽提示悬浮层"""
        if not self.table.isVisible():
            self.drag_hint_label.hide()
            return

        # 如果表格已有内容（文件可能在定时器触发前到达），不显示提示
        if self.table.rowCount() > 0:
            self.drag_hint_label.hide()
            return

        # 居中显示在表格中央
        table_rect = self.table.rect()
        if table_rect.width() == 0 or table_rect.height() == 0:
            # 表格大小为0，稍后再试
            from PySide6.QtCore import QTimer
            QTimer.singleShot(100, self._show_drag_hint)
            return

        hint_size = self.drag_hint_label.sizeHint()

        # 计算居中位置
        x = (table_rect.width() - hint_size.width()) // 2
        y = (table_rect.height() - hint_size.height()) // 2

        # 确保标签有合适的大小
        self.drag_hint_label.setGeometry(x, y, hint_size.width(), hint_size.height())
        self.drag_hint_label.show()
        self.drag_hint_label.raise_()  # 确保在最上层

    def resizeEvent(self, event):
        """窗口大小改变时重新定位悬浮提示"""
        super().resizeEvent(event)
        if getattr(self, '_toast', None) is not None and self._toast.isVisible():
            self._center_toast()
        if self.drag_hint_label.isVisible():
            self._show_drag_hint()
        if (getattr(self, '_search_overlay', None) is not None
                and self._search_overlay.isVisible()):
            self._center_search_overlay()

    def format_size(self, size: int) -> str:
        """格式化文件大小"""
        for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
            if size < 1024.0:
                return f"{size:.1f} {unit}"
            size /= 1024.0
        return f"{size:.1f} PB"
    
    def update_path_display(self):
        """更新路径显示"""
        if self._search_mode:
            return
        try:
            relative_path = self.current_path.relative_to(self.folder_path)
            self.path_edit.setText(str(relative_path) if str(relative_path) != "." else "/")
        except ValueError:
            self.path_edit.setText(str(self.current_path))
        
        # 更新返回按钮状态
        self.back_btn.setEnabled(self.current_path != self.folder_path)
    
    def go_back(self):
        """返回上级目录"""
        if self._search_mode:
            return
        if self.current_path != self.folder_path:
            self.current_path = self.current_path.parent
            self.load_files()
            self.update_path_display()
    
    def on_double_click(self, row: int, column: int):
        """双击事件"""
        item = self.table.item(row, 0)
        if not item:
            return

        raw_path = item.data(Qt.UserRole)
        if not raw_path:
            # 搜索结果的目录组头行，不参与打开/导航
            return

        path = Path(raw_path)

        if path.is_dir():
            # 进入文件夹：搜索态先退出，再导航到目标目录
            if self._search_mode:
                self.current_path = path
                self.exit_search_mode()
            else:
                self.current_path = path
                self.load_files()
                self.update_path_display()
        else:
            # 双击文件：复制到预览目录后打开（只读预览模式）
            try:
                # 获取预览目录（不按房间号分隔）
                preview_folder = Config.get_preview_folder()
                
                # 复制文件到预览目录（保持相对路径结构）
                relative_path = path.relative_to(self.folder_path)
                preview_path = preview_folder / relative_path
                
                # 确保目标目录存在
                preview_path.parent.mkdir(parents=True, exist_ok=True)

                # Windows：预览文件已存在时，先移除只读属性以便 shutil.copy2 覆盖
                if Config.IS_WINDOWS and preview_path.exists():
                    try:
                        import ctypes
                        # 移除只读属性（FILE_ATTRIBUTE_NORMAL = 0x80）
                        ctypes.windll.kernel32.SetFileAttributesW(str(preview_path), 0x80)
                    except Exception:
                        # 移除属性失败（如权限问题），让 shutil.copy2 在覆盖时自然抛出错误
                        pass

                # 复制文件（覆盖旧的预览文件）
                # shutil.copy2会直接打开文件写入（不先删除）：
                # - 普通文件：成功覆盖（Windows允许写入已占用文件）
                # - 只读文件：抛出PermissionError（外层捕获）
                shutil.copy2(path, preview_path)
                
                # Windows：设置只读属性，防止预览文件被误修改
                if Config.IS_WINDOWS:
                    try:
                        import ctypes
                        # FILE_ATTRIBUTE_READONLY = 0x1
                        ctypes.windll.kernel32.SetFileAttributesW(str(preview_path), 0x1)
                    except Exception:
                        pass
                
                # 用系统默认应用打开预览副本（跨平台，Qt 内部按桌面环境转调 xdg-open 等）
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(preview_path)))
                
            except Exception as e:
                QMessageBox.warning(
                    self,
                    I18n.tr('file'),
                    f"{I18n.tr('tip_open_file')}\n\n错误: {e}"
                )
    
    def show_context_menu(self, pos: QPoint):
        """显示右键菜单"""
        self._select_row_at(pos)
        menu = self._build_context_menu(pos)
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def _select_row_at(self, pos: QPoint):
        """右键落在条目行上时先选中该行（与资源管理器一致）；组头/空白不改变选中。"""
        index = self.table.indexAt(pos)
        if not index.isValid():
            return
        row_item = self.table.item(index.row(), 0)
        if row_item is None or not row_item.data(Qt.UserRole):
            return
        if not self.table.selectionModel().isRowSelected(
                index.row(), self.table.rootIndex()):
            self.table.selectRow(index.row())
            self._update_action_states()

    def _build_context_menu(self, pos: QPoint) -> QMenu:
        """构建右键菜单（不弹出）。"""
        menu = QMenu(self)

        # 右键是否落在条目行上（结果组头行与空白区域均为 False）
        index = self.table.indexAt(pos)
        on_item = False
        if index.isValid():
            row_item = self.table.item(index.row(), 0)
            on_item = row_item is not None and bool(row_item.data(Qt.UserRole))

        # 是否有选中的文件（用于控制菜单项的启用状态）
        has_selection = len(self.get_selected_files()) > 0
        selected_rows = self.table.selectionModel().selectedRows()
        ro = self._readonly
        # 搜索态禁止外部添加与粘贴：结果列表是筛选视图，写入会让结果与实际目录错位
        search = self._search_mode

        # 搜索态：条目行首项为「定位至此项」，空白区域首项为「退出搜索」
        if search:
            if on_item:
                locate_action = QAction(I18n.tr('locate_item'), self)
                locate_action.triggered.connect(self._locate_selected_item)
                locate_action.setEnabled(len(selected_rows) == 1)
                menu.addAction(locate_action)
            else:
                exit_action = QAction(I18n.tr('exit_search'), self)
                exit_action.triggered.connect(self.exit_search_mode)
                menu.addAction(exit_action)
            menu.addSeparator()

        # 添加文件（选中文件时禁用；只读或搜索态禁用）
        add_file_action = QAction(I18n.tr('drag_add'), self)
        add_file_action.triggered.connect(self.on_add_files)
        add_file_action.setEnabled(not has_selection and not ro and not search)
        menu.addAction(add_file_action)

        # 添加文件夹（选中文件时禁用；只读或搜索态禁用）
        add_folder_action = QAction(I18n.tr('add_folder'), self)
        add_folder_action.triggered.connect(self.on_add_folder)
        add_folder_action.setEnabled(not has_selection and not ro and not search)
        menu.addAction(add_folder_action)

        menu.addSeparator()

        # 新建文件夹（选中文件时禁用；只读或搜索态禁用）
        new_folder_action = QAction(I18n.tr('new_folder'), self)
        new_folder_action.triggered.connect(self.on_new_folder)
        new_folder_action.setEnabled(not has_selection and not ro and not search)
        menu.addAction(new_folder_action)

        menu.addSeparator()

        # 复制（只读时禁用）
        copy_action = QAction(I18n.tr('copy'), self)
        copy_action.triggered.connect(self.copy_files)
        copy_action.setEnabled(has_selection and not ro)
        menu.addAction(copy_action)

        # 剪切（只读时禁用）
        cut_action = QAction(I18n.tr('cut'), self)
        cut_action.triggered.connect(self.cut_files)
        cut_action.setEnabled(has_selection and not ro)
        menu.addAction(cut_action)

        # 粘贴（只读或搜索态禁用）
        paste_action = QAction(I18n.tr('paste'), self)
        paste_action.triggered.connect(self.paste_files)
        paste_action.setEnabled(len(self.clipboard_files) > 0 and not ro
                                and not search)
        menu.addAction(paste_action)

        menu.addSeparator()

        # 保存至（只读可用：拖拽保存/右键保存至电脑不受权限限制）
        save_to_action = QAction(I18n.tr('save_to'), self)
        save_to_action.triggered.connect(self.save_to)
        save_to_action.setEnabled(has_selection)
        menu.addAction(save_to_action)

        menu.addSeparator()

        # 删除（只读时禁用）
        delete_action = QAction(I18n.tr('delete'), self)
        delete_action.triggered.connect(self.delete_files)
        delete_action.setEnabled(has_selection and not ro)
        menu.addAction(delete_action)

        # 重命名（只读时禁用） - 检查选中的行数
        rename_action = QAction(I18n.tr('rename'), self)
        rename_action.triggered.connect(self.rename_file)
        rename_action.setEnabled(len(selected_rows) == 1 and not ro)
        menu.addAction(rename_action)

        return menu

    def _locate_selected_item(self):
        """搜索态：退出搜索并跳转到选中项所在目录，选中该项。

        与结果中的「所在位置」列一致，定位目标是该项的父目录（文件夹亦然），
        因此文件与文件夹都按“在列表中选中”处理，而不是进入文件夹。
        """
        if not self._search_mode:
            return
        files = self.get_selected_files()
        if len(files) != 1:
            return

        target = files[0]
        self.current_path = target.parent
        # exit_search_mode 内部会 load_files() 重建父目录列表
        self.exit_search_mode()

        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item is not None and item.data(Qt.UserRole) == str(target):
                self.table.selectRow(row)
                self.table.scrollToItem(item,
                                        QAbstractItemView.PositionAtCenter)
                self.table.setFocus()
                break
        self._update_action_states()

    def get_selected_files(self) -> List[Path]:
        """获取选中的文件列表"""
        files = []
        for item in self.table.selectedItems():
            if item.column() == 0:  # 只处理文件名列
                path = Path(item.data(Qt.UserRole))
                files.append(path)
        return files
    
    def copy_files(self):
        """复制文件"""
        self.clipboard_files = self.get_selected_files()
        self.clipboard_is_cut = False
        self._update_action_states()
    
    def cut_files(self):
        """剪切文件"""
        self.clipboard_files = self.get_selected_files()
        self.clipboard_is_cut = True
        self._update_action_states()
    
    def paste_files(self):
        """粘贴文件（使用进度对话框避免界面卡死）"""
        if not self.clipboard_files:
            return
        # 搜索态是筛选视图，没有明确的“当前目录”，禁止粘贴
        if self._search_mode:
            return
        if self._reject_readonly():
            return

        target_dir = self.current_path

        # 同目录粘贴或复制进源自身子树（自嵌套）无实际意义，且 copytree 自递归会崩溃：
        # 直接提示“无效操作”并返回，不弹替换确认、不复制。
        all_self = True
        any_src = False
        for src_file in self.clipboard_files:
            if not src_file.exists():
                continue
            any_src = True
            try:
                s = src_file.resolve()
                d = (target_dir / src_file.name).resolve()
            except Exception:
                all_self = False
                break
            # 目标等于源，或目标位于源自身子树内，均视为“自身复制”
            if not (d == s or d.is_relative_to(s)):
                all_self = False
                break
        if any_src and all_self:
            self._show_toast(I18n.tr('toast_invalid_drop'))
            return

        # 收集需要粘贴的文件
        files_to_paste = []
        existing_files = []

        for src_file in self.clipboard_files:
            if not src_file.exists():
                continue

            dst_file = target_dir / src_file.name

            # 检查目标文件是否存在
            if dst_file.exists():
                existing_files.append(src_file.name)
            else:
                files_to_paste.append(src_file)

        # 如果有已存在的文件，一次性询问是否替换
        if existing_files:
            file_list = "\n".join(existing_files[:5])
            if len(existing_files) > 5:
                file_list += f"\n... 还有 {len(existing_files) - 5} 个文件"

            # 创建自定义消息框
            msg_box = QMessageBox(self)
            msg_box.setWindowTitle(I18n.tr('confirm_replace'))
            msg_box.setText(f"以下文件已存在，是否全部替换？\n\n{file_list}")
            msg_box.setIcon(QMessageBox.Question)

            # 添加自定义按钮
            ok_btn = msg_box.addButton(I18n.tr('ok'), QMessageBox.YesRole)
            cancel_btn = msg_box.addButton(I18n.tr('cancel'), QMessageBox.RejectRole)

            # 应用全局按钮样式：确定蓝色，取消红色
            ok_btn.setStyleSheet(BUTTON_STYLES['primary'])
            cancel_btn.setStyleSheet(BUTTON_STYLES['danger'])
            # 统一按钮宽度，与“是否退出房间”等确认弹窗保持一致
            ok_btn.setFixedWidth(80)
            cancel_btn.setFixedWidth(80)

            msg_box.setDefaultButton(cancel_btn)
            msg_box.exec()

            if msg_box.clickedButton() == ok_btn:
                # 用户同意替换，添加所有已存在的文件
                for src_file in self.clipboard_files:
                    if src_file.exists() and src_file.name in existing_files:
                        files_to_paste.append(src_file)
            else:
                # 取消：终止整个粘贴操作
                return

        if not files_to_paste:
            return

        # 剪切操作：检查是否可以在同分区内快速移动
        if self.clipboard_is_cut:
            # 检查所有文件是否都在同一分区
            same_drive = True
            for src_file in files_to_paste:
                src_drive = os.path.splitdrive(str(src_file))[0]
                dst_drive = os.path.splitdrive(str(target_dir))[0]
                if src_drive != dst_drive:
                    same_drive = False
                    break

            # 如果都在同一分区，使用快速移动（类似拖拽移动）
            if same_drive:
                self._fast_move_files(files_to_paste, target_dir)
                return

        # 创建进度对话框
        from ui.progress_dialog import CopyProgressDialog
        progress_dialog = CopyProgressDialog(self)
        progress_dialog.setWindowTitle(I18n.tr('paste') if not self.clipboard_is_cut else I18n.tr('cut'))
        progress_dialog.show()

        # 创建工作线程
        worker = FileCopyWorker([str(f) for f in files_to_paste], target_dir)

        # 连接信号
        worker.file_started.connect(
            lambda name: progress_dialog.set_filename(name)
        )
        worker.progress_updated.connect(
            lambda idx, progress, total: progress_dialog.set_progress(progress)
        )
        worker.file_finished.connect(
            lambda path: self._on_paste_file_finished(path)
        )
        worker.all_finished.connect(
            lambda: self._on_paste_finished(progress_dialog)
        )
        worker.error_occurred.connect(
            lambda msg: self._show_error(msg)
        )
        worker.cancelled.connect(
            lambda: self._on_paste_cancelled(progress_dialog)
        )
        progress_dialog.cancelled.connect(worker.cancel)

        self._track_copy_worker(worker)
        # 启动工作线程
        worker.start()

    def _on_paste_file_finished(self, file_path: str):
        """粘贴文件完成回调"""
        if self.clipboard_is_cut:
            # 剪切操作：发射重命名信号（本质是移动）
            # 找到对应的源文件
            for src_file in self.clipboard_files:
                if src_file.name == Path(file_path).name:
                    # 只有本地操作才触发同步信号
                    if not self.is_syncing(file_path):
                        self.file_renamed.emit(str(src_file), file_path)
                    
                    # 删除源文件
                    try:
                        if src_file.exists():
                            if src_file.is_dir():
                                from sync.file_manager import safe_rmtree
                                safe_rmtree(src_file)
                            else:
                                self._unlink_force(src_file)
                    except Exception as e:
                        print(f"删除源文件失败: {e}")
                    break
        else:
            # 复制操作：发射添加信号
            # 只有本地操作才触发同步信号
            if not self.is_syncing(file_path):
                path = Path(file_path)
                if path.is_dir():
                    self.file_added.emit(file_path)
                    self._emit_folder_files(path)
                else:
                    self.file_added.emit(file_path)

    def _on_paste_cancelled(self, dialog):
        """粘贴被取消回调"""
        dialog.allow_close()
        dialog.close()
        # 清空剪贴板（如果是剪切）
        if self.clipboard_is_cut:
            self.clipboard_files = []
            self.clipboard_is_cut = False
        self._refresh_after_mutation()
        self._update_action_states()

    def _on_paste_finished(self, dialog):
        """所有文件粘贴完成回调"""
        dialog.allow_close()
        dialog.close()
        # 清空剪贴板（如果是剪切）
        if self.clipboard_is_cut:
            self.clipboard_files = []
            self.clipboard_is_cut = False
        self._refresh_after_mutation()
        self._update_action_states()

    def _fast_move_files(self, files: List[Path], target_dir: Path):
        """快速移动文件（同分区内使用 rename）"""
        success_count = 0

        for src_file in files:
            if not src_file.exists():
                continue

            dst_file = target_dir / src_file.name

            # 检查是否在同一目录
            if src_file.parent == target_dir:
                continue

            # 检查是否移动到自己的子文件夹
            if src_file.is_dir() and target_dir.is_relative_to(src_file):
                self._show_error("不能将文件夹移动到自己的子文件夹中")
                continue

            try:
                # 如果目标文件已存在，先删除
                if dst_file.exists():
                    if dst_file.is_dir():
                        from sync.file_manager import safe_rmtree
                        safe_rmtree(dst_file)
                    else:
                        self._unlink_force(dst_file)

                # 使用 rename 快速移动
                self._rename_force(src_file, dst_file)

                # 发射重命名信号（本质是移动）
                if not self.is_syncing(str(dst_file)):
                    self.file_renamed.emit(str(src_file), str(dst_file))

                success_count += 1

            except Exception as e:
                self._show_error(f"移动 {src_file.name} 失败: {str(e)}")

        # 清空剪贴板
        self.clipboard_files = []
        self.clipboard_is_cut = False

        # 刷新文件列表
        self._refresh_after_mutation()
        self._update_action_states()
    
    def delete_files(self):
        """删除文件"""
        if self._reject_readonly():
            return
        files = self.get_selected_files()
        if not files:
            return
        
        # 创建自定义消息框
        msg_box = QMessageBox(self)
        msg_box.setWindowTitle(I18n.tr('confirm_delete'))
        msg_box.setText(I18n.tr('confirm_delete_msg'))
        msg_box.setIcon(QMessageBox.Question)
        
        # 添加自定义按钮
        yes_btn = msg_box.addButton(I18n.tr('yes'), QMessageBox.YesRole)
        no_btn = msg_box.addButton(I18n.tr('no'), QMessageBox.NoRole)
        
        # 应用全局按钮样式
        yes_btn.setStyleSheet(BUTTON_STYLES['danger'])
        no_btn.setStyleSheet(BUTTON_STYLES['secondary'])
        
        msg_box.setDefaultButton(no_btn)
        msg_box.exec()
        
        if msg_box.clickedButton() == yes_btn:
            import shutil
            import time
            for file in files:
                try:
                    # 删除前先取消该文件的传输任务，避免 Windows 文件锁导致删除失败
                    try:
                        rel_path = str(file.relative_to(self.folder_path)).replace('\\', '/')
                        # 直接调用回调（同步执行），避免 Qt 信号异步性导致主线程阻塞时信号无法处理
                        if self._cancel_transfer_callback:
                            self._cancel_transfer_callback(rel_path)
                    except Exception:
                        pass
                    
                    # 循环尝试删除，覆盖发送任务退出期间的最坏情况：
                    # sendall(chunk) 超时 1 秒 + sendall(FILE_CANCEL) 超时 1 秒 = 2 秒
                    # 固定 sleep 无法保证覆盖，改用循环重试，最多 3 秒
                    from sync.file_manager import safe_rmtree
                    deleted = False
                    last_error = None
                    for attempt in range(30):
                        try:
                            if file.is_dir():
                                safe_rmtree(file)
                            else:
                                self._unlink_force(file)
                            deleted = True
                            break
                        except PermissionError as pe:
                            last_error = pe
                            self._wait_keep_painting(0.1)
                        except OSError as oe:
                            last_error = oe
                            self._wait_keep_painting(0.1)

                    if not deleted:
                        raise last_error if last_error else Exception("删除失败")
                    
                    # 只有本地操作才触发同步信号
                    if not self.is_syncing(str(file)):
                        self.file_deleted.emit(str(file))
                except Exception as e:
                    # 创建自定义错误框
                    msg_box = QMessageBox(self)
                    msg_box.setWindowTitle("错误")
                    msg_box.setText(f"删除失败: {str(e)}")
                    msg_box.setIcon(QMessageBox.Critical)
                    
                    # 添加自定义按钮
                    ok_btn = msg_box.addButton(I18n.tr('ok'), QMessageBox.AcceptRole)
                    ok_btn.setStyleSheet(BUTTON_STYLES['primary'])

                    msg_box.exec()

            self._refresh_after_mutation()

    def on_add_via_double_click(self):
        """双击空白区域：在鼠标位置弹出"添加文件/文件夹"选择菜单"""
        if self._search_mode:
            return
        menu = QMenu(self)
        file_action = menu.addAction(I18n.tr('drag_add'))
        folder_action = menu.addAction(I18n.tr('add_folder'))

        # 在鼠标光标位置显示菜单
        chosen = menu.exec(QCursor.pos())

        if chosen == file_action:
            self.on_add_files()
        elif chosen == folder_action:
            self.on_add_folder()

    def _get_dialog_start_dir(self) -> str:
        """获取文件对话框的起始目录：优先使用上次记忆的目录，否则用当前路径"""
        return self._last_dialog_dir or str(self.current_path)

    def on_add_files(self):
        """添加文件：打开系统文件选择对话框（支持多选），调用 add_files 同步"""
        if self._search_mode:
            return
        files, _ = QFileDialog.getOpenFileNames(
            self,
            I18n.tr('drag_add'),
            self._get_dialog_start_dir()
        )
        if files:
            # 记忆本次选择的目录，下次打开时定位到此
            self._last_dialog_dir = str(Path(files[0]).parent)
            self.add_files(files)

    def on_add_folder(self):
        """添加文件夹：打开系统文件夹选择对话框，调用 add_files 同步"""
        if self._search_mode:
            return
        folder = QFileDialog.getExistingDirectory(
            self,
            I18n.tr('add_folder'),
            self._get_dialog_start_dir()
        )
        if folder:
            # 记忆本次选择的目录，下次打开时定位到此
            self._last_dialog_dir = folder
            self.add_files([folder])

    def on_new_folder(self):
        """新建文件夹

        流程：弹出重命名对话框（预填默认名）→ 确认名称后正式创建并触发同步；
        对话框阶段按 ESC 或取消则不创建任何文件夹。
        """
        # 搜索态是筛选视图，没有明确的“当前目录”，禁止新建
        if self._search_mode:
            return
        if self._reject_readonly():
            return
        from PySide6.QtWidgets import QDialog, QVBoxLayout, QLabel, QDialogButtonBox

        dialog = QDialog(self)
        dialog.setWindowTitle(I18n.tr('new_folder'))
        dialog.setMinimumWidth(400)

        layout = QVBoxLayout(dialog)

        label = QLabel(f"{I18n.tr('new_name')}:")
        layout.addWidget(label)

        # 预填默认名"新建文件夹"，全选便于直接输入替换
        default_name = I18n.tr('new_folder')
        name_edit = UnderlineEdit(default_name)
        layout.addWidget(name_edit)

        button_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        button_box.accepted.connect(dialog.accept)
        button_box.rejected.connect(dialog.reject)

        ok_btn = button_box.button(QDialogButtonBox.Ok)
        if ok_btn:
            ok_btn.setStyleSheet(BUTTON_STYLES['primary'])
            ok_btn.setText(I18n.tr('ok'))
        cancel_btn = button_box.button(QDialogButtonBox.Cancel)
        if cancel_btn:
            cancel_btn.setStyleSheet(BUTTON_STYLES['secondary'])
            cancel_btn.setText(I18n.tr('cancel'))

        layout.addWidget(button_box)

        name_edit.selectAll()
        name_edit.setFocus()

        # ESC / 取消 → dialog.exec() 返回 Rejected，直接返回不创建
        if dialog.exec() != QDialog.Accepted:
            return

        new_name = name_edit.text().strip()
        if not new_name:
            return

        # 校验文件名合法性
        if not self.is_valid_filename(new_name):
            msg_box = QMessageBox(self)
            msg_box.setWindowTitle("错误")
            msg_box.setText(I18n.tr('error_invalid_name'))
            msg_box.setIcon(QMessageBox.Warning)
            ok_btn = msg_box.addButton(I18n.tr('ok'), QMessageBox.AcceptRole)
            ok_btn.setStyleSheet(BUTTON_STYLES['primary'])
            msg_box.exec()
            return

        new_path = self.current_path / new_name

        # 检查是否已存在
        if new_path.exists():
            msg_box = QMessageBox(self)
            msg_box.setWindowTitle("错误")
            msg_box.setText(I18n.tr('error_file_exists'))
            msg_box.setIcon(QMessageBox.Warning)
            ok_btn = msg_box.addButton(I18n.tr('ok'), QMessageBox.AcceptRole)
            ok_btn.setStyleSheet(BUTTON_STYLES['primary'])
            msg_box.exec()
            return

        try:
            # 正式创建文件夹
            new_path.mkdir(parents=True, exist_ok=False)

            # 触发同步信号（本地操作）
            self.dir_created.emit(str(new_path))

            # 刷新文件列表
            self._refresh_after_mutation()
        except Exception as e:
            msg_box = QMessageBox(self)
            msg_box.setWindowTitle("错误")
            msg_box.setText(f"创建文件夹失败: {str(e)}")
            msg_box.setIcon(QMessageBox.Critical)
            ok_btn = msg_box.addButton(I18n.tr('ok'), QMessageBox.AcceptRole)
            ok_btn.setStyleSheet(BUTTON_STYLES['primary'])
            msg_box.exec()

    def rename_file(self):
        """重命名文件"""
        if self._reject_readonly():
            return
        files = self.get_selected_files()
        if len(files) != 1:
            return
        
        old_path = files[0]
        old_name = old_path.name
        
        # 创建自定义对话框
        from PySide6.QtWidgets import QDialog, QVBoxLayout, QLabel, QDialogButtonBox
        dialog = QDialog(self)
        dialog.setWindowTitle(I18n.tr('rename'))
        dialog.setMinimumWidth(400)
        
        layout = QVBoxLayout(dialog)
        
        # 标签
        label = QLabel(f"{I18n.tr('new_name')}:")
        layout.addWidget(label)

        # 文件名输入框
        name_edit = UnderlineEdit(old_name)
        layout.addWidget(name_edit)

        # 按钮
        button_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        button_box.accepted.connect(dialog.accept)
        button_box.rejected.connect(dialog.reject)

        # 应用全局按钮样式
        ok_btn = button_box.button(QDialogButtonBox.Ok)
        if ok_btn:
            ok_btn.setStyleSheet(BUTTON_STYLES['primary'])
            ok_btn.setText(I18n.tr('ok'))
        cancel_btn = button_box.button(QDialogButtonBox.Cancel)
        if cancel_btn:
            cancel_btn.setStyleSheet(BUTTON_STYLES['secondary'])
            cancel_btn.setText(I18n.tr('cancel'))
        
        layout.addWidget(button_box)
        
        # 选择文件名部分（不包括扩展名）
        if '.' in old_name and not old_name.startswith('.'):
            # 找到最后一个点的位置
            dot_pos = old_name.rfind('.')
            name_edit.setSelection(0, dot_pos)
        else:
            # 没有扩展名，选择全部
            name_edit.selectAll()
        
        # 显示对话框
        if dialog.exec() == QDialog.Accepted:
            new_name = name_edit.text().strip()
            
            if new_name and new_name != old_name:
                new_path = old_path.parent / new_name
                
                # 检查文件名是否合法
                if not self.is_valid_filename(new_name):
                    # 创建自定义警告框
                    msg_box = QMessageBox(self)
                    msg_box.setWindowTitle("错误")
                    msg_box.setText(I18n.tr('error_invalid_name'))
                    msg_box.setIcon(QMessageBox.Warning)
                    
                    # 添加自定义按钮
                    ok_btn = msg_box.addButton(I18n.tr('ok'), QMessageBox.AcceptRole)
                    ok_btn.setStyleSheet(BUTTON_STYLES['primary'])
                    
                    msg_box.exec()
                    return
                
                # 检查文件是否已存在
                if new_path.exists():
                    # 创建自定义警告框
                    msg_box = QMessageBox(self)
                    msg_box.setWindowTitle("错误")
                    msg_box.setText(I18n.tr('error_file_exists'))
                    msg_box.setIcon(QMessageBox.Warning)
                    
                    # 添加自定义按钮
                    ok_btn = msg_box.addButton(I18n.tr('ok'), QMessageBox.AcceptRole)
                    ok_btn.setStyleSheet(BUTTON_STYLES['primary'])
                    
                    msg_box.exec()
                    return
                
                try:
                    # 重命名前先取消该文件的传输任务，避免 Windows 文件锁导致重命名失败
                    import time
                    try:
                        old_rel_path = str(old_path.relative_to(self.folder_path)).replace('\\', '/')
                        if self._cancel_transfer_callback:
                            self._cancel_transfer_callback(old_rel_path)
                    except Exception:
                        pass
                    
                    # 循环尝试重命名，覆盖发送任务退出期间的最坏情况（最多 2 秒阻塞）
                    renamed = False
                    last_error = None
                    for attempt in range(30):
                        try:
                            self._rename_force(old_path, new_path)
                            renamed = True
                            break
                        except PermissionError as pe:
                            last_error = pe
                            self._wait_keep_painting(0.1)
                        except OSError as oe:
                            last_error = oe
                            self._wait_keep_painting(0.1)
                    
                    if not renamed:
                        raise last_error if last_error else Exception("重命名失败")
                    
                    # 只有本地操作才触发同步信号
                    if not self.is_syncing(str(old_path)):
                        self.file_renamed.emit(str(old_path), str(new_path))
                    self._refresh_after_mutation()
                except Exception as e:
                    # 创建自定义错误框
                    msg_box = QMessageBox(self)
                    msg_box.setWindowTitle("错误")
                    msg_box.setText(f"重命名失败: {str(e)}")
                    msg_box.setIcon(QMessageBox.Critical)
                    
                    # 添加自定义按钮
                    ok_btn = msg_box.addButton(I18n.tr('ok'), QMessageBox.AcceptRole)
                    ok_btn.setStyleSheet(BUTTON_STYLES['primary'])
                    
                    msg_box.exec()
    
    def is_valid_filename(self, name: str) -> bool:
        """检查文件名是否合法"""
        if not name or len(name) > Config.MAX_FILE_NAME_LENGTH:
            return False
        
        for char in Config.FORBIDDEN_CHARS:
            if char in name:
                return False
        
        return True
    
    def save_to(self):
        """保存文件到指定位置（将选中的文件复制到外部目录）"""
        files = self.get_selected_files()
        if not files:
            return
        
        # 弹出文件夹选择对话框
        dest_folder = QFileDialog.getExistingDirectory(
            self,
            I18n.tr('save_to'),
            self._get_dialog_start_dir()
        )
        
        if not dest_folder:
            return
        
        # 记忆本次选择的目录
        self._last_dialog_dir = dest_folder
        
        dest_path = Path(dest_folder)
        
        # 检查是否有文件已存在
        existing_files = []
        for src_file in files:
            dst = dest_path / src_file.name
            if dst.exists():
                existing_files.append(src_file.name)
        
        # 如果有文件已存在，显示确认对话框
        if existing_files:
            file_list = "\n".join(existing_files[:5])
            if len(existing_files) > 5:
                file_list += f"\n... 还有 {len(existing_files) - 5} 个文件"
            
            msg_box = QMessageBox(self)
            msg_box.setWindowTitle(I18n.tr('confirm_replace'))
            msg_box.setText(f"以下文件已存在，是否替换？\n\n{file_list}")
            msg_box.setIcon(QMessageBox.Question)
            
            ok_btn = msg_box.addButton(I18n.tr('ok'), QMessageBox.YesRole)
            cancel_btn = msg_box.addButton(I18n.tr('cancel'), QMessageBox.RejectRole)
            
            ok_btn.setStyleSheet(BUTTON_STYLES['primary'])
            cancel_btn.setStyleSheet(BUTTON_STYLES['danger'])
            # 统一按钮宽度
            ok_btn.setFixedWidth(80)
            cancel_btn.setFixedWidth(80)
            
            msg_box.setDefaultButton(cancel_btn)
            msg_box.exec()
            
            if msg_box.clickedButton() != ok_btn:
                return
        
        # 使用进度对话框复制文件
        from ui.progress_dialog import CopyProgressDialog
        
        progress_dialog = CopyProgressDialog(self)
        progress_dialog.setWindowTitle(I18n.tr('save_to'))
        progress_dialog.show()
        
        # 创建工作线程
        worker = FileCopyWorker([str(f) for f in files], dest_path)

        # 连接信号
        worker.file_started.connect(
            lambda name: progress_dialog.set_filename(name)
        )
        worker.progress_updated.connect(
            lambda idx, progress, total: progress_dialog.set_progress(progress)
        )
        worker.file_finished.connect(
            lambda path: None  # 保存至外部不需要触发同步信号
        )
        worker.all_finished.connect(
            lambda: self._on_save_to_finished(progress_dialog)
        )
        worker.error_occurred.connect(
            lambda msg: self._show_error(msg)
        )
        progress_dialog.cancelled.connect(worker.cancel)

        self._track_copy_worker(worker)
        worker.start()
    
    def _on_save_to_finished(self, dialog):
        """保存至完成回调"""
        dialog.allow_close()
        dialog.close()
    
    # ========== 拖拽功能 ==========

    def _on_chat_drop(self, files: list):
        """私信分区（右侧 1/3）松手：纯文件夹就地提示、不展开私信面板；
        混合放入只保留文件，交给私信面板进入投递态。"""
        paths = [f for f in files if f]
        if any(os.path.isfile(p) for p in paths):
            self.chat_files_dropped.emit(paths)
        elif any(os.path.isdir(p) for p in paths):
            self.show_global_notification(I18n.tr('chat_folder_unsupported'))

    def _handle_files_dragged(self, files: List[str], target_path: str, is_internal: bool):
        """处理拖拽的文件"""
        # 搜索态禁止拖入（表格层已拦截，这里兜底）
        if self._search_mode:
            return
        if is_internal:
            # 内部拖拽：移动或复制文件
            # 检查是否按住Ctrl键
            modifiers = QApplication.keyboardModifiers()
            if modifiers & Qt.ControlModifier:
                action = Qt.CopyAction
            else:
                action = Qt.MoveAction
            
            self._handle_internal_drop(files, action, target_path)
        else:
            # 外部拖拽：添加文件
            # 如果有目标文件夹，添加到目标文件夹
            if target_path:
                self.add_files(files, Path(target_path))
            else:
                self.add_files(files)
    
    def _handle_internal_drop(self, files: List[str], action, target_path: str = ""):
        """处理内部拖拽"""
        # 检查是否按住Ctrl键（复制）
        is_copy = (action == Qt.CopyAction)

        # 确定目标目录
        if target_path:
            target_dir = Path(target_path)
        else:
            target_dir = self.current_path

        # 用于同目录比较的规范化目标（统一大小写/“..”/分隔符，避免比较失效导致多余交互）
        try:
            target_resolved = Path(target_dir).resolve()
        except Exception:
            target_resolved = Path(target_dir)

        # 收集有效文件和已存在文件
        valid_files = []
        existing_files = []

        for src_path in files:
            src = Path(src_path)
            if not src.exists():
                continue

            # 规范化源路径（用于目录场景比较）
            try:
                src_resolved = Path(src).resolve()
            except Exception:
                src_resolved = Path(src)

            # 拖到文件自身所在目录：静默跳过，不做任何移动，避免多余交互
            # 包括两类：目标为源所在父目录（同目录），以及目录被拖到其自身（目标==源本身）
            if src_resolved.parent == target_resolved or (src.is_dir() and src_resolved == target_resolved):
                continue

            # 拖拽到自己的子文件夹（严格真子目录）才提示，避免把"拖到自身"误判成子目录而误弹
            try:
                is_descendant = target_resolved != src_resolved and target_resolved.is_relative_to(src_resolved)
            except Exception:
                is_descendant = Path(target_dir) != src and Path(target_dir).is_relative_to(src)
            if src.is_dir() and is_descendant:
                # 创建自定义警告框
                msg_box = QMessageBox(self)
                msg_box.setWindowTitle("错误")
                msg_box.setText("不能将文件夹移动到自己的子文件夹中")
                msg_box.setIcon(QMessageBox.Warning)

                # 添加自定义按钮
                ok_btn = msg_box.addButton(I18n.tr('ok'), QMessageBox.AcceptRole)
                ok_btn.setStyleSheet(BUTTON_STYLES['primary'])

                msg_box.exec()
                continue

            dst = target_dir / src.name

            # 检查目标文件是否存在
            if dst.exists():
                existing_files.append(src.name)
            else:
                valid_files.append(src)

        # 如果有已存在的文件，一次性询问是否替换
        if existing_files:
            file_list = "\n".join(existing_files[:5])
            if len(existing_files) > 5:
                file_list += f"\n... 还有 {len(existing_files) - 5} 个文件"

            # 创建自定义消息框
            msg_box = QMessageBox(self)
            msg_box.setWindowTitle(I18n.tr('confirm_replace'))
            msg_box.setText(f"以下文件已存在，是否全部替换？\n\n{file_list}")
            msg_box.setIcon(QMessageBox.Question)

            # 添加自定义按钮
            ok_btn = msg_box.addButton(I18n.tr('ok'), QMessageBox.YesRole)
            cancel_btn = msg_box.addButton(I18n.tr('cancel'), QMessageBox.RejectRole)

            # 应用全局按钮样式：确定蓝色，取消红色
            ok_btn.setStyleSheet(BUTTON_STYLES['primary'])
            cancel_btn.setStyleSheet(BUTTON_STYLES['danger'])
            # 统一按钮宽度，与“是否退出房间”等确认弹窗保持一致
            ok_btn.setFixedWidth(80)
            cancel_btn.setFixedWidth(80)

            msg_box.setDefaultButton(cancel_btn)
            msg_box.exec()

            if msg_box.clickedButton() == ok_btn:
                # 用户同意替换，添加所有已存在的文件
                for src_path in files:
                    src = Path(src_path)
                    if src.exists() and src.name in existing_files:
                        valid_files.append(src)
            else:
                # 取消：终止整个移动/复制操作
                return

        # 若既无需要移动/复制的文件，也无已存在的冲突，说明整体为无效/自身移动
        # 显示"无效操作"悬浮提示，然后返回（不刷新列表，避免多余的交互）
        if not valid_files and not existing_files:
            self._show_toast(I18n.tr('toast_invalid_drop'))
            return

        # 执行文件操作
        for src in valid_files:
            dst = target_dir / src.name
            # 兜底：复制时目标位于源自身子树内（自嵌套）会触发 copytree 自递归崩溃，跳过该条目
            try:
                if is_copy and src.is_dir() and (dst.resolve() == src.resolve() or dst.resolve().is_relative_to(src.resolve())):
                    continue
            except Exception:
                pass

            tmp = None
            try:
                if is_copy:
                    # 复制一律先落 .part 临时名、完成后再改名：补扫/对端永远看不到半成品
                    tmp = dst.with_name('.tcp_' + dst.name + '.part')
                    if src.is_dir():
                        # 如果目标文件夹已存在，先删除
                        if dst.exists():
                            from sync.file_manager import safe_rmtree
                            safe_rmtree(dst)
                        shutil.rmtree(tmp, ignore_errors=True)
                        shutil.copytree(src, tmp)
                        _replace_with_retry(tmp, dst)
                        is_dir_copy = True
                    else:
                        shutil.copy2(src, tmp)
                        _replace_with_retry(tmp, dst)
                        is_dir_copy = False

                    # 触发同步信号
                    if not self.is_syncing(str(dst)):
                        self.file_added.emit(str(dst))
                        # 目录复制需递归发射空子目录，避免复制后空目录被忽略
                        if is_dir_copy:
                            self._emit_folder_files(dst)
                else:
                    # 移动文件
                    # 如果目标文件已存在，先删除
                    if dst.exists():
                        if dst.is_dir():
                            from sync.file_manager import safe_rmtree
                            safe_rmtree(dst)
                        else:
                            self._unlink_force(dst)
                    self._rename_force(src, dst)

                    # 触发同步信号
                    if not self.is_syncing(str(src)):
                        self.file_renamed.emit(str(src), str(dst))

            except Exception as e:
                # 失败清理临时产物，不残留半成品
                if tmp is not None:
                    if tmp.is_dir():
                        shutil.rmtree(tmp, ignore_errors=True)
                    else:
                        try:
                            tmp.unlink(missing_ok=True)
                        except Exception:
                            pass
                self._show_error(f"操作失败: {str(e)}")
        
        # 刷新文件列表
        self._refresh_after_mutation()
    
    def add_files(self, file_paths: List[str], target_dir: Path = None) -> bool:
        """添加文件到指定目录。

        返回值供屏顶放置条使用：返回 True 表示当前流程接管在放置胶囊中进行
        （替换确认/复制进度/完成动画持续展开），放置条不随即收起；
        否则（对话框流程或未启用胶囊）返回 False，放置条正常收起。
        """
        # 搜索态：结果为筛选视图，禁止从外部添加文件
        if self._search_mode:
            return False
        # 只读：禁止添加（右键/顶部快捷/拖入窗口均汇聚到此）
        if self._reject_readonly():
            return False
        # 如果没有指定目标目录，使用当前目录
        if target_dir is None:
            target_dir = self.current_path
        
        # 检查是否有文件已存在
        existing_files = []
        for src_path in file_paths:
            src = Path(src_path)
            if not src.exists():
                continue
            
            dst = target_dir / src.name
            if dst.exists():
                existing_files.append(src.name)
        
        # 同步窗口最小化时，由放置胶囊承接替换确认与复制进度
        if self.window().isMinimized() and self._drop_zone is not None:
            return self._add_files_capsule(file_paths, target_dir, existing_files)

        return self._add_files_with_dialog(file_paths, target_dir, existing_files)

    def _track_copy_worker(self, worker):
        """保留在途复制线程的强引用，线程结束后释放。

        运行中的 QThread 被 Python 回收会让 Qt 直接 abort（表现为传完文件时
        闪退）：连续添加文件时旧 worker 不能只靠单个实例变量持有。
        """
        self._copy_workers.add(worker)

        def _release():
            self._copy_workers.discard(worker)
            worker.deleteLater()

        worker.finished.connect(_release)

    def _add_files_with_dialog(self, file_paths: List[str], target_dir: Path,
                               existing_files: List[str]) -> bool:
        """窗口可见时的添加流程：确认弹窗 + 进度对话框。"""
        from ui.progress_dialog import CopyProgressDialog
        
        # 如果有文件已存在，显示确认对话框
        if existing_files:
            file_list = "\n".join(existing_files[:5])  # 最多显示5个文件
            if len(existing_files) > 5:
                file_list += f"\n... 还有 {len(existing_files) - 5} 个文件"
            
            # 创建自定义消息框
            msg_box = QMessageBox(self)
            msg_box.setWindowTitle(I18n.tr('confirm_replace'))
            msg_box.setText(f"以下文件已存在，是否替换？\n\n{file_list}")
            msg_box.setIcon(QMessageBox.Question)
            
            # 添加自定义按钮
            ok_btn = msg_box.addButton(I18n.tr('ok'), QMessageBox.YesRole)
            cancel_btn = msg_box.addButton(I18n.tr('cancel'), QMessageBox.RejectRole)
            
            # 应用全局按钮样式：确定蓝色，取消红色
            ok_btn.setStyleSheet(BUTTON_STYLES['primary'])
            cancel_btn.setStyleSheet(BUTTON_STYLES['danger'])
            # 统一按钮宽度，与“是否退出房间”等确认弹窗保持一致
            ok_btn.setFixedWidth(80)
            cancel_btn.setFixedWidth(80)
            
            msg_box.setDefaultButton(cancel_btn)
            msg_box.exec()
            
            if msg_box.clickedButton() != ok_btn:
                return False
        
        # 创建进度对话框
        progress_dialog = CopyProgressDialog(self)
        progress_dialog.setWindowTitle("复制文件")
        progress_dialog.show()
        
        # 创建工作线程
        worker = FileCopyWorker(file_paths, target_dir)
        
        # 连接信号
        worker.file_started.connect(
            lambda name: progress_dialog.set_filename(name)
        )
        worker.progress_updated.connect(
            lambda idx, progress, total: progress_dialog.set_progress(progress)
        )
        worker.file_finished.connect(
            lambda path: self._on_file_copied(path)
        )
        worker.all_finished.connect(
            lambda: self._on_copy_finished(progress_dialog)
        )
        worker.error_occurred.connect(
            lambda msg: self._show_error(msg)
        )
        worker.cancelled.connect(
            lambda: self._on_copy_cancelled(progress_dialog)
        )
        progress_dialog.cancelled.connect(worker.cancel)

        self._track_copy_worker(worker)
        # 启动工作线程
        worker.start()
        return False

    # ============================ 胶囊添加流程（窗口最小化时） ============================
    def _add_files_capsule(self, file_paths: List[str], target_dir: Path,
                           existing_files: List[str]) -> bool:
        """同步窗口最小化时用放置胶囊承接添加文件：替换确认 → 复制进度 → 完成收起。"""
        dz = self._drop_zone
        # 有同名文件：先在胶囊弹出替换确认，等待确定/取消
        if existing_files:
            self._capsule_pending = (list(file_paths), target_dir)
            dz.begin_confirm_replace(existing_files)
            return True  # 保持胶囊展开，等待用户抉择
        # 无冲突：直接进入胶囊复制
        self._start_capsule_copy(list(file_paths), target_dir)
        return True

    def _on_capsule_confirm(self, accepted: bool):
        """放置胶囊「确定/取消」回调。确定→开始复制；取消→收起胶囊不执行。"""
        pending = self._capsule_pending
        self._capsule_pending = None
        dz = self._drop_zone
        if dz is None:
            return
        if not accepted:
            dz.dismiss()  # 取消替换：收起，不执行复制
            return
        if pending:
            paths, target = pending
            self._start_capsule_copy(paths, target)

    def _start_capsule_copy(self, file_paths: List[str], target_dir: Path):
        """在放置胶囊中运行 FileCopyWorker：文件开始→进度→全部完成→对勾动画→收起。"""
        dz = self._drop_zone
        # 条件不再是胶囊（如窗口已恢复/放置条被关闭）：回退到对话框流程
        if dz is None or not self.window().isMinimized() or self._capsule_copying:
            # 窗口已恢复：接管权交回主界面，先把胶囊的确认残留收起，避免确认 UI 悬空
            if dz is not None and not self.window().isMinimized():
                dz.dismiss()
            if dz is None or not self.window().isMinimized():
                return self._add_files_with_dialog(file_paths, target_dir, [])
            return
        self._capsule_copying = True
        self._capsule_current_name = ""

        worker = FileCopyWorker(file_paths, target_dir)
        worker.file_started.connect(self._on_capsule_file_started)
        worker.progress_updated.connect(self._on_capsule_progress)
        worker.file_finished.connect(lambda path: self._on_file_copied(path))
        worker.all_finished.connect(self._on_capsule_copy_finished)
        worker.error_occurred.connect(self._on_capsule_copy_error)
        worker.cancelled.connect(self._on_capsule_copy_cancelled)
        self._track_copy_worker(worker)
        worker.start()

    def _on_capsule_file_started(self, name: str):
        self._capsule_current_name = name
        if self._drop_zone is not None:
            self._drop_zone.begin_progress(name, 0)

    def _on_capsule_progress(self, idx: int, progress: int, total: int):
        if self._drop_zone is not None:
            self._drop_zone.update_progress(self._capsule_current_name, progress)

    def _on_capsule_copy_finished(self):
        self._capsule_copying = False
        self._refresh_after_mutation()
        if self._drop_zone is not None:
            # 完成对勾动画，结束后放置条自动收起（done_finished→_collapse）
            self._drop_zone.finish_done()

    def _on_capsule_copy_cancelled(self):
        self._capsule_copying = False
        self._refresh_after_mutation()
        if self._drop_zone is not None:
            self._drop_zone.dismiss()

    def _on_capsule_copy_error(self, message: str):
        self._capsule_copying = False
        self._refresh_after_mutation()
        if self._drop_zone is not None:
            self._drop_zone.dismiss()
        self._show_error(message)

    def _on_file_copied(self, file_path: str):
        """文件复制完成回调"""
        # 立即发射信号，不等待对话框关闭
        # 只有本地操作才触发同步信号
        if not self.is_syncing(file_path):
            # 检查是否是文件夹
            path = Path(file_path)
            if path.is_dir():
                # 如果是文件夹，先发射文件夹创建信号
                self.file_added.emit(file_path)
                # 然后递归发射所有文件的信号
                self._emit_folder_files(path)
            else:
                # 如果是文件，直接发射信号
                self.file_added.emit(file_path)

    def _emit_folder_files(self, folder_path: Path):
        """递归发射文件夹内所有文件的信号

        对 `is_dir()` 的子目录也发射 dir_created 信号，
        否则不含文件的空子目录（不会被文件传输隐式创建）会被忽略，
        导致复制/粘贴/拖拽导入的文件夹树丢失空目录结构。
        """
        try:
            for item in folder_path.rglob('*'):
                if item.is_dir():
                    # 发射目录创建信号，保证空子目录及整棵目录结构都能同步
                    # 根目录由调用处的 file_added(文件夹) 处理，此处 rglob('*') 不含根目录，不会重复
                    self.dir_created.emit(str(item))
                elif item.is_file():
                    # 发射文件添加信号
                    self.file_added.emit(str(item))
        except Exception as e:
            print(f"发射文件夹文件信号失败: {e}")

    def _on_copy_cancelled(self, dialog):
        """复制被取消回调"""
        # 关闭对话框
        dialog.allow_close()
        dialog.close()
        # 刷新文件列表（取消时部分文件已被清理）
        self._refresh_after_mutation()

    def _on_copy_finished(self, dialog):
        """所有文件复制完成回调"""
        # 立即关闭对话框，网络同步会在后台进行
        dialog.allow_close()
        dialog.close()
        # 刷新文件列表
        self._refresh_after_mutation()
    
    def _show_error(self, message: str):
        """显示错误消息（在主线程中调用）"""
        # 创建自定义错误框
        msg_box = QMessageBox(self)
        msg_box.setWindowTitle("错误")
        msg_box.setText(message)
        msg_box.setIcon(QMessageBox.Critical)
        
        # 添加自定义按钮
        ok_btn = msg_box.addButton(I18n.tr('ok'), QMessageBox.AcceptRole)
        ok_btn.setStyleSheet(BUTTON_STYLES['primary'])
        
        msg_box.exec()
    
    def refresh(self):
        """
        刷新文件列表（用于接收远程文件后）
        不会触发同步信号
        """
        self.load_files()