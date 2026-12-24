"""
胶囊通知栏 - 局域网剪切板文件投递的三段式状态展示
Copyright (c) 2026 Lisselde_E <Lisselde.E@outlook.com>.
Licensed under the GNU General Public License v3.0.
"""
from PySide6.QtCore import (Qt, QRect, QRectF, QPoint, QPointF, QSize,
                            QAbstractAnimation, QParallelAnimationGroup,
                            QPropertyAnimation, Property, QEasingCurve, Signal,
                            QEvent, QByteArray, QObject, QTimer)
from PySide6.QtGui import (QPainter, QColor, QPen, QPainterPath,
                           QPalette, QFont, QFontMetrics)
from PySide6.QtWidgets import (
    QApplication, QWidget, QFrame, QVBoxLayout, QHBoxLayout, QLabel,
    QProgressBar, QPushButton, QSizePolicy, QGraphicsOpacityEffect,
)
from PySide6.QtSvg import QSvgRenderer
from config import Config
from i18n import I18n
from utils.sound_effects import play_announcement_sound, play_delivery_sound


def format_bytes(num: int) -> str:
    """把字节数格式化为人类可读的尺寸字符串。"""
    size = float(num)
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if size < 1024 or unit == 'TB':
            return f"{size:.0f} {unit}" if unit == 'B' else f"{size:.1f} {unit}"
        size /= 1024


class _RoundedProgressBar(QProgressBar):
    """胶囊进度条：paintEvent 自绘圆角轨道 + 圆角淡蓝块 + 居中文本。

    QSS 的 border-radius 对 QProgressBar 轨道在部分平台/Qt 版本下不可靠
    （轨道四角仍被填成直角矩形，空条时观感即"长方形"），改为自绘保证
    圆角从第一帧起一致。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._text_color = QColor("#475569")
        # PySide6 未把 QProgressBar::textVisible 属性暴露给 Python 覆写，自维护标志
        self._text_visible = True
        self._text_align = Qt.AlignCenter   # 胶囊居中；表格行可改左对齐
        self._capsule = False               # 胶囊内使用「上方数值 + 下方细条」排版
        self._meta_color = QColor("#475569")
        self._track_color = QColor(120, 120, 120, 56)
        self._fill_color = QColor("#74c0fc")
        f = self.font()
        f.setPixelSize(11)
        f.setWeight(QFont.DemiBold)
        self.setFont(f)

    def set_capsule_style(self, enabled: bool):
        """切换胶囊专用排版（百分比/容量在上，细进度条在下）。"""
        self._capsule = bool(enabled)
        self.update()

    def set_capsule_colors(self, pct_color: str, meta_color: str,
                           track_color: str, fill_color: str):
        """按深浅主题设置胶囊进度条配色。"""
        self._text_color = QColor(pct_color)
        self._meta_color = QColor(meta_color)
        self._track_color = QColor(track_color)
        self._fill_color = QColor(fill_color)
        self.update()

    def setTextVisible(self, visible: bool):
        """覆写：同步自维护标志（paintEvent 不依赖 Qt 未暴露的属性）。"""
        self._text_visible = bool(visible)
        super().setTextVisible(visible)
        self.update()

    def set_text_color(self, color: str):
        """按深浅主题刷新文本颜色（深色下数值用白、标签用灰）。"""
        self._text_color = QColor(color)
        self.update()

    def set_text_alignment(self, align):
        """设置文本对齐（默认居中；表格行进度条用左对齐保持原观感）。"""
        self._text_align = align
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        if w <= 0 or h <= 0:
            return
        if self._capsule:
            self._paint_capsule(p, w, h)
            p.end()
            return
        rect = QRectF(0, 0, w, h)
        radius = min(h / 2.0, w / 2.0)
        # 固定圆角底板（轨道）：始终完整圆角、与进度无关 —— 空条/初始即是圆角。
        # 填充不再自绘圆角块（窄块时圆角被钳制成"左侧方形"，15% 后拉长才显圆角），
        # 改为把填充裁剪限制在底板圆角内：任何进度下整体保持圆润，稳定可靠。
        base = QPainterPath()
        base.addRoundedRect(rect, radius, radius)
        p.fillPath(base, QColor(120, 120, 120, 56))
        ratio = ((self.value() - self.minimum()) / (self.maximum() - self.minimum())
                 if self.maximum() > self.minimum() else 0.0)
        chunk_w = rect.width() * max(0.0, min(1.0, ratio))
        if chunk_w > 1.0:
            p.save()
            p.setClipPath(base)
            p.fillRect(QRectF(0, 0, chunk_w, rect.height()), QColor("#74c0fc"))
            p.restore()
        # 文本：居中，超宽省略（保持 25% · 1.0 GB / 4.0 GB 的进度文字）
        text = self.format()
        if self._text_visible and text:
            fm = QFontMetrics(self.font())
            elided = fm.elidedText(text, Qt.ElideMiddle, max(10, w - 12))
            p.setPen(self._text_color)
            p.drawText(rect, self._text_align, elided)
        p.end()

    def _paint_capsule(self, p: QPainter, w: int, h: int):
        """胶囊内进度条：上方显示「百分比 / 容量」，下方为 5px 圆角细条。"""
        track_h = 5.0
        track_y = h - track_h
        track = QPainterPath()
        track.addRoundedRect(QRectF(0, track_y, w, track_h),
                             track_h / 2.0, track_h / 2.0)
        p.fillPath(track, self._track_color)
        ratio = ((self.value() - self.minimum()) / (self.maximum() - self.minimum())
                 if self.maximum() > self.minimum() else 0.0)
        chunk_w = w * max(0.0, min(1.0, ratio))
        if chunk_w > 0.5:
            p.save()
            p.setClipPath(track)
            p.fillRect(QRectF(0, track_y, chunk_w, track_h), self._fill_color)
            p.restore()
        text = self.format()
        if self._text_visible and text:
            f = QFont(self.font())
            f.setPixelSize(10)
            p.setFont(f)
            fm = QFontMetrics(f)
            meta_rect = QRectF(0, 0, w, max(1.0, track_y - 3.0))
            pct, sep, rest = text.partition("·")
            if sep:
                pct, rest = pct.strip(), rest.strip()
                p.setPen(self._text_color)
                p.drawText(meta_rect, int(Qt.AlignLeft | Qt.AlignVCenter),
                           fm.elidedText(pct, Qt.ElideRight, max(10, w // 2 - 4)))
                p.setPen(self._meta_color)
                p.drawText(meta_rect, int(Qt.AlignRight | Qt.AlignVCenter),
                           fm.elidedText(rest, Qt.ElideMiddle,
                                         max(10, w - fm.horizontalAdvance(pct) - 8)))
            else:
                p.setPen(self._meta_color)
                p.drawText(meta_rect, int(Qt.AlignLeft | Qt.AlignVCenter),
                           fm.elidedText(text.strip(), Qt.ElideMiddle, max(10, w)))


class _ElideLabel(QLabel):
    """自绘省略文本标签：PySide6 未暴露 QLabel.setElideMode，改用 QFontMetrics
    在绘制时对超宽文本做省略（标题中段省略保留扩展名、提示中段省略保留两端），
    并允许布局把宽度压到很小——超长文件名不再把胶囊撑到屏幕外。

    sizeHint 仍返回完整文本宽度（受 max_width 上限钳制），真正显示宽度由布局
    按胶囊可用空间分配；minimumSizeHint 返回 (0, 行高)，布局可随意压缩。
    """

    def __init__(self, elide: Qt.TextElideMode = Qt.ElideMiddle,
                 max_w: int = 100000, parent=None):
        super().__init__(parent)
        self._elide = elide
        self._max_w = max(40, int(max_w))

    def set_max_width(self, w: int):
        w = max(40, int(w))
        if w != self._max_w:
            self._max_w = w
            self.updateGeometry()

    def sizeHint(self):
        sh = super().sizeHint()
        return QSize(min(sh.width(), self._max_w), sh.height())

    def minimumSizeHint(self):
        return QSize(0, super().minimumSizeHint().height())

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        p.setPen(self.palette().color(QPalette.Text))
        fm = QFontMetrics(self.font())
        elided = fm.elidedText(self.text(), self._elide, max(1, self.width()))
        p.drawText(self.rect(), int(self.alignment()), elided)
        p.end()


class _CheckMark(QWidget):
    """状态图标：淡底软圆 + 细描边对钩（完成=绿，取消=红，描边随进度生长）。"""

    def __init__(self, size=28, color="#51cf66", parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._progress = 0.0
        self._color = QColor(color)

    def set_color(self, color: str):
        """设置对钩主色（完成=绿，取消=红）。"""
        self._color = QColor(color)
        self.update()

    def get_progress(self) -> float:
        return self._progress

    def set_progress(self, value: float):
        self._progress = max(0.0, min(1.0, value))
        self.update()

    progress = Property(float, get_progress, set_progress)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        dark = QApplication.palette().color(QPalette.Window).lightness() < 128
        s = w / 24.0   # 以 24px 设计稿等比映射到实际尺寸
        # 浅色压深一档保证白底可读，深色沿用原色；完成绿与其余状态图标统一为 #2f9e44
        if dark:
            stroke = QColor(self._color)
        elif self._color.name() == "#51cf66":
            stroke = QColor("#2f9e44")
        else:
            stroke = QColor(self._color).darker(130)

        # 淡底软圆：托住对钩形成轻徽章感（深浅主题分别 46/36 透明度）
        fill = QColor(stroke)
        fill.setAlpha(46 if dark else 36)
        p.setPen(Qt.NoPen)
        p.setBrush(fill)
        p.drawEllipse(QPointF(w / 2.0, h / 2.0), 11.0 * s, 11.0 * s)

        # 对钩细描边折线
        path = QPainterPath()
        path.moveTo(7.6 * s, 12.4 * s)
        path.lineTo(10.5 * s, 15.3 * s)
        path.lineTo(16.4 * s, 8.9 * s)

        pen = QPen(stroke, 2.2 * s)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        # 用裁剪来限制已绘制部分：仅绘制矩形 (0,0)->(宽, 高*进度) 内的对钩
        p.save()
        clip = QRectF(0, 0, w, h * self._progress)
        p.setClipRect(clip)
        p.drawPath(path)
        p.restore()
        p.end()


_TAG_ICON_PATHS = {
    # 公告：手持喇叭（方案 A1）
    "announcement": (
        '<path d="m3 11 18-5v12L3 14z"/>'
        '<path d="M11.6 16.8a3 3 0 1 1-5.8-1.6"/>'
    ),
    # 投递：链环（方案 N2），双向语义、无方向感
    "delivery": (
        '<path d="M9 17H7A5 5 0 0 1 7 7h2"/>'
        '<path d="M15 7h2a5 5 0 1 1 0 10h-2"/>'
        '<path d="M8 12h8"/>'
    ),
}


class _TagIcon(QWidget):
    """胶囊标签前置线条图标：公告=手持喇叭 A1，投递=链环 N2，矢量绘制随主题换色。"""

    def __init__(self, size=12, color="#1f6fc5", kind="delivery", parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self._color = QColor(color)
        self._kind = kind
        self._renderer = None
        self._build()

    def _build(self):
        paths = _TAG_ICON_PATHS.get(self._kind, _TAG_ICON_PATHS["delivery"])
        # 链环线段较细密，描边略加粗以保证 12px 下的清晰度
        stroke_w = 2.5 if self._kind == "announcement" else 2.8
        svg = ('<svg viewBox="0 0 24 24" fill="none" stroke="%s" stroke-width="%.1f" '
               'stroke-linecap="round" stroke-linejoin="round">%s</svg>') % (
            self._color.name(), stroke_w, paths)
        self._renderer = QSvgRenderer(bytearray(svg.encode('utf-8')))

    def set_kind(self, kind: str):
        if kind == self._kind:
            return
        self._kind = kind
        self._build()
        self.update()

    def set_color(self, color: str):
        c = QColor(color)
        if c == self._color:
            return
        self._color = c
        self._build()
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        if self._renderer is not None:
            self._renderer.render(p, QRectF(self.rect()))
        p.end()


class _TagPlate(QWidget):
    """胶囊标签容器：公告与投递共用同款淡蓝软底胶囊底板（方案 B）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._plate_on = False
        self._plate_color = QColor(0, 0, 0, 0)

    def set_plate(self, on: bool, color: QColor = None):
        self._plate_on = bool(on)
        if color is not None:
            self._plate_color = QColor(color)
        self.update()

    def paintEvent(self, event):
        if not self._plate_on:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(Qt.NoPen)
        p.setBrush(self._plate_color)
        r = self.height() / 2.0
        p.drawRoundedRect(QRectF(self.rect()), r, r)
        p.end()


class _CapsuleItem(QFrame):
    """单条胶囊：屏幕顶部居中的独立顶层胶囊（由协调者按槽位驱动水平位置）。

    自身不计算屏幕居中——水平位置跟随协调者下发的 _slot_x；每次几何变化
    （展开/收起帧、宽度伸缩、隐藏落点）都会发出 layout_dirty，由协调者
    对整组胶囊做实时居中重排。
    """

    # 点击胶囊请求粘贴远程文件（收到通知状态下点击触发热点）
    paste_requested = Signal()
    # Linux（IS_LINUX）：可用态胶囊上的"接收"按钮被点击 → 请求选择保存位置后接收。
    # 仅 IS_LINUX 创建该按钮，Windows 无此按钮也不会发射该信号。
    receive_requested = Signal()
    # 传输态：胶囊右侧红色"取消"按钮被点击 → 请求取消当前投递（接收）任务。
    # 仅在传输态展示（begin_transfer 显示，其余状态隐藏），无论平台。
    cancel_requested = Signal()
    # 冲突询问（目标已有同名文件）用户决策：True=替换(覆盖)，False=取消(跳过)
    confirm_chosen = Signal(bool)
    # 几何变化（展开帧/宽度动画/隐藏）→ 协调者重排整组
    layout_dirty = Signal()

    _TOP_GAP = 40         # 距屏幕可用区顶部的静止间距（同 CapRise 倒计时结束通知）
    _ANIM_MS = 300        # 展开/收起滑动时长
    _TRANSITION_MS = 260  # 内容长度伸缩过渡时长
    _EASE = QEasingCurve.OutCubic

    def __init__(self, parent=None):
        super().__init__(parent)
        # 独立系统级通知：无边框 + 置顶 + Tool 顶层窗口，透明背景，不抢焦点。
        # 脱离任何主窗口/同步界面，位置由协调者（管理器）按整组居中下发。
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)

        # 状态
        self._expand = 0.0   # 0 收起（小药丸，沉到屏幕上方之外） -> 1 完全展开
        self._full_w = 0     # 当前内容完整宽度（测量后使用）
        self._min_w = 44     # 收起态最小胶囊宽度（中心锚定药丸）
        self._slot_x = 0     # 协调者下发的水平槽位（整组居中后的左边缘）
        # 淡出动画：仅收起时临时挂载透明度效果，隐藏落点立即移除，
        # 避免效果缓存源图导致重新展开时文字重叠的老问题。
        self._fade_effect = None
        self._fade_anim = None

        self._init_ui()

        # 展开/收起动画：展开驱动位移、宽度揭示（mask）与透明度
        self._anim = QPropertyAnimation(self, QByteArray(b"expand"), self)
        self._anim.setDuration(self._ANIM_MS)
        self._anim.setEasingCurve(self._EASE)

        # 对钩绘制动画（作用于布局内的状态图标）
        self._check_anim = QPropertyAnimation(self._icon, QByteArray(b"progress"), self)
        self._check_anim.setDuration(260)
        self._check_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._check_anim.finished.connect(self._on_check_done)

        # 内容长度（宽/高）动态伸缩动画：随内容变化平滑适配
        self._resize_group = QParallelAnimationGroup(self)
        self._w_anim = QPropertyAnimation(self, QByteArray(b"contentWidth"), self)
        self._w_anim.setDuration(self._TRANSITION_MS)
        self._w_anim.setEasingCurve(self._EASE)
        self._h_anim = QPropertyAnimation(self, QByteArray(b"contentHeight"), self)
        self._h_anim.setDuration(self._TRANSITION_MS)
        self._h_anim.setEasingCurve(self._EASE)
        self._resize_group.addAnimation(self._w_anim)
        self._resize_group.addAnimation(self._h_anim)

        self._wait_timer = None      # 完成态停留计时
        self._queue_waiting = 0      # 传输态排队等待数（提示“等待”）
        self._transfer_hint = ""     # 传输态基础提示（不含排队后缀）
        self._total_bytes = 0        # 进度分母锁定：begin_transfer 时定为通知元数据大小
        self._hint_mode = False      # 提示态（纯文本，如“无效的粘贴位置”）：不可点击
        self._error_color = "#c9470f"  # 错误标题警示色（_refresh_theme 按主题刷新）
        self._transferring = False   # 传输态状态位（进度条可能因胶囊过窄暂隐，状态判断以此为准）
        self._bar_fit_w = 0          # 进度条完整显示所需的最小胶囊宽度（内容测量后使用）
        self._initially_hidden = True
        self.setVisible(False)
        self.raise_()

        # 收起动画到底后真正隐藏（只认动画目标方向）
        self._anim_target = 1.0
        self._anim.finished.connect(self._on_anim_finished)

    # ------------------------------------------------------------------ UI

    def _init_ui(self):
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # 内容容器：把图标/文本/进度条包在一起（不套透明度效果，避免嵌套冲突）
        self._content = QWidget(self)
        inner = QHBoxLayout(self._content)
        inner.setContentsMargins(11, 11, 11, 11)
        inner.setSpacing(9)
        self._inner_layout = inner

        # 系列标签：左侧“链环/喇叭图标 + 投递/公告”标识（所有胶囊共有，常驻显示）
        self._tag_icon = _TagIcon(12, kind="delivery")
        self._tag_plate_color = QColor("#e8f2fd")
        self._tag = QLabel(I18n.tr('capsule_tag_delivery'))
        self._tag.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        self._tag.setFixedHeight(22)
        # Fixed：横向永不拉伸——接管短名文件后胶囊内出现多余空间时，
        # 不得把"投递"标识拉长来填充右侧空缺
        self._tag.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self._tag_box = _TagPlate(self._content)
        self._tag_box.set_plate(True, self._tag_plate_color)
        tag_lay = QHBoxLayout(self._tag_box)
        tag_lay.setContentsMargins(8, 0, 8, 0)
        tag_lay.setSpacing(4)
        self._tag_layout = tag_lay
        tag_lay.addWidget(self._tag_icon, 0, Qt.AlignVCenter)
        tag_lay.addWidget(self._tag, 0, Qt.AlignVCenter)
        self._tag_box.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        inner.addWidget(self._tag_box, 0, Qt.AlignVCenter)

        # 状态图标（对钩仅在完成态显示）：创建于此处，加入布局放在文本区之后、
        # 与进度条同槽位——完成转换时文字不因对钩插入而移动
        self._icon = _CheckMark(28)
        self._icon.setVisible(False)

        # 文本内容区：整体作为一个可垂直居中的子控件
        self._text_box = QWidget()
        text_col = QVBoxLayout(self._text_box)
        text_col.setSpacing(3)
        text_col.setContentsMargins(0, 0, 0, 0)

        # 标题：中段省略，且 sizeHint 上限 320px——长文件名不再把胶囊撑到接近
        # 屏幕宽（此前宽屏下会完整显示整个长名），一律压缩显示、保留首尾
        self._title = _ElideLabel(Qt.ElideMiddle, max_w=320)
        self._title.setTextInteractionFlags(Qt.NoTextInteraction)
        text_col.addWidget(self._title)

        # 提示：中段省略（保留"正在投递 X"与"N 等待"两端），"N 等待"不被压掉
        self._hint = _ElideLabel(Qt.ElideMiddle)
        self._hint.setVisible(False)
        text_col.addWidget(self._hint)

        inner.addWidget(self._text_box, 0, Qt.AlignVCenter)

        # Linux / macOS 专用"接收"按钮：仅 IS_LINUX / IS_MACOS 创建（Windows 无此按钮，布局零改动）。
        # 全局 Ctrl+V 热键为 Windows 专用，Linux/macOS 无可靠全局热键，投递改由可用态
        # 胶囊上的"接收"按钮 + 保存位置选择完成。与询问按钮同款布局（同槽位），
        # 默认隐藏，仅可用态展示，点击发射 receive_requested。
        self._receive_btn = None
        if Config.IS_LINUX or Config.IS_MACOS:
            self._receive_btn = QPushButton(I18n.tr('capsule_receive_btn'), self._content)
            self._receive_btn.setFixedHeight(22)
            self._receive_btn.setCursor(Qt.PointingHandCursor)
            self._receive_btn.setFocusPolicy(Qt.NoFocus)
            self._receive_btn.clicked.connect(self.receive_requested.emit)
            self._receive_btn.setVisible(False)
            inner.addWidget(self._receive_btn, 0, Qt.AlignVCenter)

        # 完成态对钩：与进度条同一槽位（进度条隐藏后原地淡入，文字位置不变）
        inner.addWidget(self._icon, 0, Qt.AlignVCenter)

        # 传输进度条：上方「百分比 + 已接收/总量」+ 下方细条（传输态出现）
        self._bar = _RoundedProgressBar()
        self._bar.set_capsule_style(True)
        self._bar.setRange(0, 1000)
        self._bar.setValue(0)
        self._bar.setTextVisible(True)
        self._bar.setFixedWidth(178)
        self._bar.setFixedHeight(30)
        self._bar.setVisible(False)
        inner.addWidget(self._bar, 0, Qt.AlignVCenter)

        # 冲突询问按钮（"替换"/"取消"）：仅询问态显示，与进度条同槽位
        self._confirm_btn = QPushButton(I18n.tr('capsule_replace_btn'), self._content)
        self._confirm_btn.setFixedHeight(22)
        self._confirm_btn.setCursor(Qt.PointingHandCursor)
        self._confirm_btn.setFocusPolicy(Qt.NoFocus)
        self._confirm_btn.clicked.connect(lambda: self.confirm_chosen.emit(True))
        self._confirm_btn.setVisible(False)
        inner.addWidget(self._confirm_btn, 0, Qt.AlignVCenter)

        self._cancel_btn = QPushButton(I18n.tr('cancel'), self._content)
        self._cancel_btn.setFixedHeight(22)
        self._cancel_btn.setCursor(Qt.PointingHandCursor)
        self._cancel_btn.setFocusPolicy(Qt.NoFocus)
        self._cancel_btn.clicked.connect(lambda: self.confirm_chosen.emit(False))
        self._cancel_btn.setVisible(False)
        inner.addWidget(self._cancel_btn, 0, Qt.AlignVCenter)

        # 传输"取消"按钮（接收进度条旁的最右侧，红色白字）：仅传输态展示，
        # 点击请求取消当前投递（接收）任务。独立于上面的询问"取消"按钮（询问态）。
        self._fetch_cancel_btn = QPushButton(I18n.tr('cancel'), self._content)
        self._fetch_cancel_btn.setFixedHeight(22)
        self._fetch_cancel_btn.setCursor(Qt.PointingHandCursor)
        self._fetch_cancel_btn.setFocusPolicy(Qt.NoFocus)
        self._fetch_cancel_btn.clicked.connect(self.cancel_requested.emit)
        self._fetch_cancel_btn.setVisible(False)
        inner.addWidget(self._fetch_cancel_btn, 0, Qt.AlignVCenter)

        # 尾部弹性伸缩项：进度条隐藏（可用态 / 展开动画早期）时吸收 inner 布局的
        # 多余空间，文本区不被拉宽——标题省略长度不随进度条显隐跳动
        inner.addStretch(1)

        # 内容容器钉在左缘：宽度伸缩动画期间（如完成收缩）内容不随布局剩余空间
        # 居中——内部元素位置恒定，胶囊宽度变化只引起整体平滑移动
        outer.addWidget(self._content, 0, Qt.AlignLeft)

    def show_available(self, file_name: str, total_bytes: int):
        """状态1 —— 收到通知：提示“有可用的远程文件 {名称} {大小}”。"""
        self._stop_all()
        self._refresh_theme()
        self._hint_mode = False
        self._title.setText(I18n.tr('capsule_available_title',
                                    name=file_name, size=format_bytes(total_bytes)))
        # Windows：提示按 Ctrl+V 粘贴；Linux/macOS：无可靠全局热键，
        # 展示"接收"按钮引导选择保存位置，胶囊外观其余部分保持不变。
        if (Config.IS_LINUX or Config.IS_MACOS) and self._receive_btn is not None:
            self._receive_btn.setText(I18n.tr('capsule_receive_btn'))
            self._hint.setText(I18n.tr('capsule_receive_hint'))
            self._receive_btn.setVisible(True)
        else:
            self._hint.setText(I18n.tr('capsule_paste_hint'))
            if self._receive_btn is not None:
                self._receive_btn.setVisible(False)
        self._hint.setVisible(True)
        self._bar.setVisible(False)
        self._bar.setValue(0)
        self._icon.setVisible(False)
        self._queue_waiting = 0
        self._transferring = False
        self._present()

    def show_hint(self, text: str):
        """提示态：显示纯文本（如“无效的粘贴位置”），无进度条/对钩，暂不响应点击。

        与 show_available 同生命周期（协调者 _HINT_MS=1s 后自动收起），用于轻量
        toast 式反馈，不打断用户操作。
        """
        self._stop_all()
        self._refresh_theme()
        self._hint_mode = True
        self._title.setText(text)
        self._hint.setVisible(False)
        self._bar.setVisible(False)
        self._bar.setValue(0)
        self._icon.setVisible(False)
        self._queue_waiting = 0
        self._transferring = False
        self._present()

    def show_error(self, title: str, subtitle: str):
        """错误提示态（投递失败）：标题行警示色 + 双行文字，自动收起。

        与 show_hint 同一生命周期（协调者定时收起），用于“远程文件不可用”
        等失败反馈；不配图标，仅以标题警示色与内容区分，克制不突兀。
        """
        self._stop_all()
        self._refresh_theme()
        self._hint_mode = True
        # 标题行改用警示色，其余状态进入时 _refresh_theme() 自动复位
        self._title.setStyleSheet(
            f"color: {self._error_color}; font-size: 13px; font-weight: 600;")
        self._title.setText(title)
        self._hint.setText(subtitle)
        self._hint.setVisible(True)
        self._bar.setVisible(False)
        self._bar.setValue(0)
        self._icon.setVisible(False)
        self._queue_waiting = 0
        self._transferring = False
        self._present()

    def show_announcement(self, text: str):
        """公告提示态：左侧“公告”标签 + 纯文本胶囊，不可点击，由协调者定时收起。

        公告与投递同款标签样式（左侧蓝底小标，文字换成“公告”）；正文全量
        显示不做 320px 中段省略——放开标题宽度上限，仅在超过屏幕可用宽度时
        才按屏幕边缘省略。复用提示态生命周期（协调者按正文长度决定悬浮时长）。
        与 show_hint 同样不抢焦点、不打断用户操作。
        """
        self._stop_all()
        self._refresh_theme()
        self._hint_mode = True
        self._tag.setText(I18n.tr('announcement'))
        self._tag.setVisible(True)
        self._set_tag_kind(True)
        # 全量显示：解除标题 320px 宽度上限（超出屏幕宽时才由 _screen_max_w 兜底省略）
        self._title.set_max_width(100000)
        self._title.setText(text)
        self._hint.setVisible(False)
        self._bar.setVisible(False)
        self._bar.setValue(0)
        self._icon.setVisible(False)
        self._queue_waiting = 0
        self._transferring = False
        self._present()

    def ask_replace(self, title: str, subtitle: str):
        """询问态：目标目录已有同名文件，展示"替换/取消"按钮等待用户决策。

        与 show_hint 同为不可整体点击的提示型状态，但带按钮响应；不自动收起，
        由协调者在用户点击按钮后收起并广播决策。
        """
        self._stop_all()
        self._refresh_theme()
        self._hint_mode = True
        self._title.setText(title)
        self._hint.setText(subtitle)
        self._hint.setVisible(True)
        self._bar.setVisible(False)
        self._bar.setValue(0)
        self._icon.setVisible(False)
        self._queue_waiting = 0
        self._transferring = False
        # 文案随当前界面语言刷新（胶囊实例被复用，语言切换后仍显示正确文案）
        self._confirm_btn.setText(I18n.tr('capsule_replace_btn'))
        self._cancel_btn.setText(I18n.tr('cancel'))
        self._confirm_btn.setVisible(True)
        self._cancel_btn.setVisible(True)
        self._present()

    def begin_transfer(self, file_name: str, total_bytes: int):
        """状态2 —— 开始传输：露出文件名 + 淡蓝进度条（从 0 起步）。

        进度分母锁定为通知元数据大小（_total_bytes），之后 set_progress 一律
        以它为 total（文件在复制时已完整，与 FILE_BEGIN 真实大小一致）。
        """
        self._stop_all()
        self._refresh_theme()
        self._hint_mode = False
        self._total_bytes = int(total_bytes)
        self._title.setText(file_name)
        self._hint.setText(I18n.tr('capsule_delivering',
                                   size=format_bytes(self._total_bytes)))
        self._hint.setVisible(True)
        self._bar.setVisible(True)
        self._bar.setEnabled(True)
        self._bar.setValue(0)
        self._bar.setFormat(f"0%  ·  0 B / {format_bytes(self._total_bytes)}")
        self._icon.setVisible(False)
        self._queue_waiting = 0
        self._transfer_hint = I18n.tr('capsule_delivering',
                                      size=format_bytes(self._total_bytes))
        self._transferring = True
        # 传输态展示红色"取消"按钮（最右侧，随进度条一起出现）
        self._fetch_cancel_btn.setText(I18n.tr('cancel'))
        self._fetch_cancel_btn.setVisible(True)
        self._present()
        self._sync_bar_visibility()

    def set_progress(self, received: int, total: int):
        """更新传输进度（received / total），同步显示百分比与已接收/总量。

        分母以 begin_transfer 锁定的 _total_bytes（通知元数据大小）为主；文件在
        复制时已完整，信号 total（FILE_BEGIN 真实大小）与之相等，仅作兜底跟进，
        不回跳。跟进后同步更新"正在投递 X"提示为真实总量。
        """
        self._bar.setEnabled(True)
        received = max(0, int(received))
        total_arg = int(total)
        if self._total_bytes > 0:
            denominator = max(self._total_bytes, total_arg, received)
        else:
            denominator = total_arg
        # 学到比锁定的元数据更大的真实总量：分母跟进，并同步刷新"正在投递 X"
        if denominator > self._total_bytes:
            self._total_bytes = denominator
            self._transfer_hint = I18n.tr('capsule_delivering',
                                          size=format_bytes(denominator))
            if self._queue_waiting == 0:
                self._hint.setText(self._transfer_hint)
        percent = int(received / denominator * 100) if denominator > 0 else 0
        self._bar.setValue(max(0, min(1000, int(received / denominator * 1000)
                                      if denominator > 0 else 0)))
        if denominator > 0:
            self._bar.setFormat(
                f"{percent}%  ·  {format_bytes(received)} / {format_bytes(denominator)}")
        self._sync_bar_visibility()   # 胶囊宽度足够时显示进度条，不足时保持隐藏

    def is_transferring(self) -> bool:
        """胶囊当前是否处于传输态（以状态位为准；进度条可能因胶囊过窄暂隐）。"""
        return self.isVisible() and self._transferring

    def set_queue_waiting(self, count: int):
        """传输态下显示排队等待数（“{count} 等待”）；非传输态忽略。

        胶囊宽度随内容自适应：已完全展开则做长度伸缩动画；
        展开动画进行中只更新完整宽度目标，让在途动画按新宽度走到底，避免回弹。
        """
        if not self.isVisible() or not self.is_transferring():
            return
        count = max(0, int(count))
        if count == self._queue_waiting:
            return
        self._queue_waiting = count
        self._hint.setText(self._transfer_hint if count == 0
                           else f"{self._transfer_hint}  ·  "
                                f"{I18n.tr('capsule_waiting_count', count=count)}")
        if self._expand >= 0.99:
            self._present()
        else:
            w, _ = self._content_size()
            self._full_w = w
            # 展开动画进行中：内容立即钉到新完整宽度（超宽部分由胶囊裁剪），
            # 在途动画继续按新宽度走到底，文字保持最终省略形态不逐帧重排
            self._content.setFixedWidth(w)

    def complete(self):
        """状态3 —— 完成：进度封顶，播放对钩动画后淡出隐藏。"""
        if not self.isVisible():
            return
        self._bar.setValue(1000)
        self._bar.setVisible(False)
        self._hint.setVisible(False)
        self._fetch_cancel_btn.setVisible(False)
        self._icon.set_color("#51cf66")
        self._icon.setVisible(True)
        self._queue_waiting = 0
        self._transferring = False
        # 完成态收起提示与进度条，内容整体淡入 + 长度收缩；高度保持不变，
        # 避免收起进度条/提示后胶囊高度被重新测量而明显变窄
        self._present(keep_height=True)
        self._check_anim.stop()
        self._check_anim.setStartValue(0.0)
        self._check_anim.setEndValue(1.0)
        self._check_anim.start()

    def show_cancelled(self):
        """取消态 —— 取消当前投递：样式参考完成态，仅以红色对钩 + "投递已取消"
        文字区分，停留片刻后自动收起。

        进度条与"取消"按钮同时收起，播放对钩动画后淡出（复用完成态生命周期）。
        """
        if not self.isVisible():
            return
        self._bar.setValue(0)
        self._bar.setVisible(False)
        self._hint.setVisible(False)
        self._fetch_cancel_btn.setVisible(False)
        self._queue_waiting = 0
        self._transferring = False
        self._title.setText(I18n.tr('clipboard_deliver_cancelled'))
        self._icon.set_color("#f03e3e")
        self._icon.setVisible(True)
        self._present(keep_height=True)
        self._check_anim.stop()
        self._check_anim.setStartValue(0.0)
        self._check_anim.setEndValue(1.0)
        self._check_anim.start()

    def dismiss(self):
        """手动收起（动画）"""
        self._hide_anim()

    def mouseReleaseEvent(self, event):
        """点击胶囊（收到通知态）请求粘贴远程文件；提示态/传输态不响应点击。"""
        if self._hint_mode:
            return
        if event.button() == Qt.LeftButton and not self._transferring:
            self.paste_requested.emit()
        super().mouseReleaseEvent(event)

    # ---------------------------------------------------------------- 动画

    def _refresh_measure(self):
        """递归失效嵌套布局与子控件尺寸缓存，使 _content_size 量出最新内容。

        Qt 的 QWidgetItem 对子控件尺寸有独立缓存：仅对顶层布局 invalidate()
        不会刷新它——接管时（长名→短名）inner 仍读到 text_box 的旧长文本宽度，
        导致胶囊宽度不收缩、多余空间把左侧"投递"标签拉伸；等待后缀同理会量出
        过小宽度而把"N 等待"挤出。这里对每个子控件补 updateGeometry()（刷新其
        QWidgetItem 缓存）并递归失效所有嵌套布局。
        """

        def refresh_layout(lay):
            for i in range(lay.count()):
                item = lay.itemAt(i)
                wdg = item.widget()
                if wdg is not None:
                    wdg.updateGeometry()
                    refresh_widget(wdg)
                elif item.layout() is not None:
                    refresh_layout(item.layout())
            lay.invalidate()

        def refresh_widget(w):
            lay = w.layout()
            if lay is None:
                w.updateGeometry()
            else:
                refresh_layout(lay)

        refresh_widget(self._content)

    def _content_size(self):
        """当前内容的完整尺寸（宽/高），作为长度伸缩的目标。

        收起/hide 后子部件 sizeHint 会缓存为空内容，重新展开前必须先
        失效并激活布局，否则量出过小尺寸导致内容溢出/文字重叠。
        传输态测量始终计入进度条（即使当前因胶囊过窄暂隐），并顺带刷新
        _bar_fit_w（进度条不溢出的最小胶囊宽度）；最终宽度受屏幕上限钳制，
        超长文件名省略显示而不把胶囊撑到屏幕外。
        """
        c = self._content
        bar_vis = self._bar.isVisible()
        if self._transferring and not bar_vis:
            self._bar.setVisible(True)     # 传输态测量必须包含进度条
        self._refresh_measure()
        lay = c.layout()
        lay.activate()
        sh = lay.sizeHint()
        if self._transferring:
            self._bar_fit_w = lay.minimumSize().width()
            if not bar_vis:
                self._bar.setVisible(False)   # 还原隐藏（胶囊过窄期间不显示进度条）
        w = min(sh.width(), self._screen_max_w())
        return max(self._min_w, w), max(40, sh.height())

    def _screen_max_w(self) -> int:
        """胶囊最大宽度：屏幕可用宽度左右各留 24px 边距（超长文件名省略显示，
        进度条不被挤出屏幕右缘）。"""
        S = self._screen_geo()
        return max(self._min_w, S.width() - 48)

    def _screen_geo(self):
        """胶囊当前屏幕的可用几何区（居中定位/宽度上限用）。

        Linux 下部分合成器按“顶层窗口实际所处屏幕”而非 primaryScreen 放置，
        用 primaryScreen 会算错中心导致胶囊落在左上角；改用窗口自身所在屏幕
        计算。Windows/macOS 固守 primaryScreen（与旧行为一致）。
        """
        if Config.IS_LINUX:
            scr = self.screen()
            if scr is not None:
                return scr.availableGeometry()
        return QApplication.primaryScreen().availableGeometry()

    def showEvent(self, event):
        super().showEvent(event)
        if Config.IS_LINUX:
            # 部分 Linux 合成器忽略窗口首次显示前发出的 move()，首帧落在左上角
            # （比预想偏移更多）；可见后按自身实际屏幕重新居中一次。
            self._apply_slot()

    def _sync_bar_visibility(self):
        """按当前胶囊宽度决定进度条显隐：宽度不足以完整容纳进度条时隐藏，
        避免进度条右缘超出胶囊被裁剪（展开/伸缩动画中间态的关键修复）。

        内容钉在最终宽度期间，进度条按最终位置布局；胶囊宽度须至少达到进度条
        右缘（full_w - 右内边距 20）才显示，未达到时保持隐藏。
        """
        if not self._transferring or self._bar_fit_w <= 0:
            return
        fits = self.width() >= self._bar_fit_w and self.width() >= self._full_w - 20
        if fits:
            if not self._bar.isVisible():
                self._bar.setVisible(True)
        elif self._bar.isVisible():
            self._bar.setVisible(False)

    def _present(self, keep_height: bool = False):
        """内容就位后统一呈现：已完全展开则长度伸缩，否则走展开动画。

        Args:
            keep_height: True 时保持当前高度不变（完成态收起进度条/提示后，
                内容高度会变小，但胶囊高度不应随之变窄），仅伸缩宽度。
        """
        if self.isVisible() and self._expand >= 0.99:
            w, h = self._content_size()
            self._full_w = w
            self._resize_to(w, self.height() if keep_height else h)
        elif self.isVisible() and self._expand > 0.001:
            # 展开动画进行中内容切换（小文件秒传完成、同胶囊过渡等）：
            # 宽度由 _w_anim 从当前值平滑过渡到新内容宽度，垂直滑入继续由展开
            # 动画推进——避免 _show_anim 按新 full_w 重新插值导致宽度瞬间跳变
            w, h = self._content_size()
            self._full_w = w
            self._content.setFixedWidth(w)
            self._resize_group.stop()
            self._w_anim.setStartValue(self.width())
            self._w_anim.setEndValue(float(w))
            self._h_anim.setStartValue(self.height())
            self._h_anim.setEndValue(float(self.height() if keep_height else h))
            self._resize_group.start()
        else:
            self._show_anim()

    def _resize_to(self, target_w: int, target_h: int):
        """内容长度动态伸缩：宽/高并行平滑动画适配到目标尺寸。"""
        target_w = max(self._min_w, int(target_w))
        target_h = max(40, int(target_h))
        if abs(target_w - self.width()) < 1 and abs(target_h - self.height()) < 1:
            return
        self._resize_group.stop()
        self._w_anim.setStartValue(self.width())
        self._w_anim.setEndValue(float(target_w))
        self._h_anim.setStartValue(self.height())
        self._h_anim.setEndValue(float(target_h))
        self._resize_group.start()

    def _show_anim(self):
        self._anim_target = 1.0
        self._clear_fade()           # 中断收起淡出时移除法，恢复干净展开
        self._resize_group.stop()
        # 顶层窗口须先显示再测量：隐藏状态下 isVisible() 为 False，布局会误把
        # 提示文本等子项排除，量出过小高度导致内容溢出/文字纵向重叠。
        self.setFixedWidth(self._min_w)      # 起手为小药丸，再由 expand 扩张到完整宽度
        self._park_above()                   # 先摆到屏幕上方之外（收起位），避免首帧闪现
        self.setVisible(True)
        self.raise_()
        w, h = self._content_size()
        self._full_w = w
        # 内容钉在最终宽度：动画全程文字按最终省略形态布局（宽于胶囊的部分由父级
        # 矩形裁剪），随胶囊伸展渐进露出，省略文字长度恒定、无逐帧跳动
        self._content.setFixedWidth(w)
        self.setFixedHeight(h)
        self._sync_bar_visibility()   # 起手宽度（小药丸）不足以容纳进度条 → 先隐藏
        self._anim.stop()
        self._anim.setStartValue(self._expand)
        self._anim.setEndValue(1.0)
        self._anim.start()

    def _hide_anim(self):
        if self._expand <= 0.001 and not self.isVisible():
            self._anim_target = 0.0
            return
        self._anim_target = 0.0
        self._check_anim.stop()
        self._resize_group.stop()
        self._full_w = max(self._min_w, self.width())  # 从当前完整宽度收窄到小药丸
        self._anim.stop()
        self._anim.setStartValue(self._expand)
        self._anim.setEndValue(0.0)
        self._anim.start()
        # 淡出与本条几何收起并行；隐藏落点会移除效果，避免缓存残留
        self._start_fade_out()

    def _start_fade_out(self):
        """收起时挂载临时透明度效果并淡出（仅射线收起，非展开状态）。
        """
        if self.width() >= int(self._screen_max_w() * 0.8):
            return
        self._clear_fade()
        effect = QGraphicsOpacityEffect(self)
        effect.setOpacity(1.0)
        self.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, QByteArray(b"opacity"), self)
        anim.setDuration(int(self._ANIM_MS * 0.9))
        anim.setStartValue(1.0)
        anim.setEndValue(0.0)
        anim.setEasingCurve(self._EASE)
        anim.start()
        self._fade_effect = effect
        self._fade_anim = anim

    def _clear_fade(self):
        """移除透明度效果（收起落点/重新展开前调用），恢复直接绘制。"""
        if self._fade_anim is not None:
            self._fade_anim.stop()
            self._fade_anim = None
        if self._fade_effect is not None:
            self.setGraphicsEffect(None)
            self._fade_effect = None

    def _on_anim_finished(self):
        # 收起方向滑到底才真正隐藏，避免展开首帧误触发 setVisible(False)
        if self._anim_target <= 0.0:
            self._expand = 0.0
            self.hide()
            self._clear_fade()   # 隐藏后丢弃透明度效果，防止缓存源图残留
            # 收起后重置全部内容状态，下次单独拉出时从干净状态展开，
            # 避免旧文字残留导致纵向重叠等问题
            self._reset_content()
            self.layout_dirty.emit()   # 本胶囊已消失 → 协调者重排剩余胶囊回中

    def _reset_content(self):
        """清空提示/标题/进度条/对钩/询问按钮，回到初始空白状态。"""
        self._title.clear()
        self._hint.clear()
        self._hint.setVisible(False)
        self._bar.setVisible(False)
        self._bar.setValue(0)
        self._icon.setVisible(False)
        self._confirm_btn.setVisible(False)
        self._cancel_btn.setVisible(False)
        self._fetch_cancel_btn.setVisible(False)
        if self._receive_btn is not None:
            self._receive_btn.setVisible(False)
        self._icon.set_color("#51cf66")
        self._set_tag_kind(False)
        self._queue_waiting = 0
        self._transferring = False

    def _set_tag_kind(self, announce: bool):
        """切换标签图标：公告=喇叭 A1，投递=链环 N2。

        两种标签共用同款淡蓝软底胶囊：底板高 22px、内部左右 8px、图标与文字间距 4px；
        内容区统一 11px 四边距（底板距胶囊左右边缘 11px，垂直居中；正文右侧距胶囊边缘 11px）。
        """
        self._tag_icon.set_kind("announcement" if announce else "delivery")

    def _stop_all(self):
        self._anim.stop()
        self._check_anim.stop()
        self._resize_group.stop()
        # 公告提示态会换用“公告”标签并放开标题宽度上限；其余任何状态进入时
        # 一律复位为“投递”标签（链环）+ 标题 320px 省略上限
        self._tag.setText(I18n.tr('capsule_tag_delivery'))
        self._tag.setVisible(True)
        self._set_tag_kind(False)
        self._title.set_max_width(320)
        # Linux"接收"按钮仅在可用态展示：进入提示/错误/公告/询问/传输态前隐藏
        if self._receive_btn is not None:
            self._receive_btn.setVisible(False)
        # 传输"取消"按钮仅传输态展示：其他任何状态进入前隐藏
        self._fetch_cancel_btn.setVisible(False)
        # 对钩底色复位为完成绿（取消态会临时改为红）
        self._icon.set_color("#51cf66")

    def _on_check_done(self):
        # 对钩停留片刻后淡出
        from PySide6.QtCore import QTimer
        if self._wait_timer is not None:
            self._wait_timer.stop()
        self._wait_timer = QTimer(self)
        self._wait_timer.setSingleShot(True)
        self._wait_timer.timeout.connect(self._hide_anim)
        self._wait_timer.start(320)

    # ----------------------------------------------------------------- 主题

    def _is_dark(self) -> bool:
        from PySide6.QtGui import QPalette
        win = self.window()
        pal = win.palette() if (win is not None) else self.palette()
        c = pal.color(QPalette.Window)
        return (c.red() * 0.299 + c.green() * 0.587 + c.blue() * 0.114) < 128

    def _bar_style(self, pct_color: str, meta_color: str,
                   track_color: str, fill_color: str):
        """胶囊进度条主题化：自绘细条 + 上下两行文字配色。"""
        self._bar.set_capsule_colors(pct_color, meta_color, track_color, fill_color)

    def _refresh_theme(self):
        """按当前深浅主题刷新胶囊配色（纯色背景、文字、标签、进度条与按钮）。"""
        dark = self._is_dark()
        if dark:
            title, hint, accent = "#f5f5f5", "#a6a6ab", "#62a9f2"
            error = "#ff9059"
            track, fill = "#3a3a3e", "#4b98ea"
            primary, primary_hover = "#2f7ed8", "#3d8be4"
            danger, danger_hover = "#d64a4d", "#c73e41"
            self._tag_plate_color = QColor(98, 169, 242, 41)   # 16% 淡蓝
        else:
            title, hint, accent = "#1c1c1f", "#68686d", "#1f6fc5"
            error = "#c9470f"
            track, fill = "#e7e7ea", "#2476d6"
            primary, primary_hover = "#1f73cb", "#1c68b8"
            danger, danger_hover = "#d43f43", "#c03438"
            self._tag_plate_color = QColor("#e8f2fd")
        self._error_color = error
        self._title.setStyleSheet(f"color: {title}; font-size: 13px; font-weight: 600;")
        self._hint.setStyleSheet(f"color: {hint}; font-size: 11px;")
        self._tag.setStyleSheet(
            f"color: {accent}; background: transparent; border: none;"
            f"font-size: 11px; font-weight: 700; letter-spacing: 1px;")
        self._tag_icon.set_color(accent)
        self._tag_box.set_plate(True, self._tag_plate_color)
        self._bar_style(title, hint, track, fill)

        def _btn_css(bg: str, hover: str) -> str:
            return (
                f"QPushButton {{ background-color: {bg}; color: #ffffff;"
                f"border: none; border-radius: 11px; padding: 0 12px;"
                f"font-size: 11px; font-weight: 600; }}"
                f"QPushButton:hover {{ background-color: {hover}; }}")
        self._confirm_btn.setStyleSheet(_btn_css(primary, primary_hover))
        self._cancel_btn.setStyleSheet(_btn_css(danger, danger_hover))
        # 传输"取消"按钮：红色白字，与"取消"（询问态）同款警示配色
        self._fetch_cancel_btn.setStyleSheet(_btn_css(danger, danger_hover))
        # Linux"接收"按钮：与"替换"同款主题蓝，深浅模式白字对比恒成立
        if self._receive_btn is not None:
            self._receive_btn.setStyleSheet(_btn_css(primary, primary_hover))

    def paintEvent(self, event):
        # 轻实色药丸：纯色实底 + 一圈细描边，无渐变、无高光、无玻璃效果
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = rect.height() / 2.0
        dark = QApplication.palette().color(QPalette.Window).lightness() < 128
        if dark:
            bg, border = QColor("#232325"), QColor("#4d4d52")
        else:
            bg, border = QColor("#ffffff"), QColor("#c9c9cd")
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(rect, radius, radius)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(border, 1))
        p.drawRoundedRect(rect, radius, radius)
        p.end()
        super().paintEvent(event)

    # ------------------------------------------------------------ expand

    def get_expand(self) -> float:
        return self._expand

    def set_expand(self, value: float):
        value = max(0.0, min(1.0, value))
        self._expand = value
        if not self.isVisible() and value > 0.0:
            self.setVisible(True)
            self.raise_()
        # 宽度伸缩：由小药丸线性扩张到完整内容宽度（内容随几何一起收放，无残留）。
        # 内容长度伸缩动画（_resize_group）运行时宽度改由 _w_anim 接管，此处只
        # 推进垂直滑入与内容钉住——避免两套宽度源互相覆盖导致展开中切换时跳变
        if self._resize_group.state() != QAbstractAnimation.Running:
            w = int(self._min_w + (self._full_w - self._min_w) * value)
            self.setFixedWidth(w)
        # 内容钉在最终宽度：动画全程省略文字恒定，超出胶囊的部分由父级矩形裁剪
        # 渐进露出——避免每帧按当前宽度重排导致省略文字长度逐帧跳动
        if self._content.width() != self._full_w:
            self._content.setFixedWidth(self._full_w)
        self.layout().activate()   # 手动路径同样每帧同步布局（与 _set_content_width 一致）
        self._sync_bar_visibility()   # 宽度足够容纳进度条前保持隐藏
        self._apply_slot()
        self.layout_dirty.emit()   # 几何变化 → 协调者实时居中整组
        self.update()

    def apply_slot(self, x: int):
        """协调者下发的水平槽位：整组居中后的本胶囊左边缘。"""
        self._slot_x = int(x)
        self._apply_slot()

    def _apply_slot(self):
        """按当前 expand 摆放：水平用 _slot_x，纵向由展开度滑入/滑出。"""
        S = self._screen_geo()
        y_full = S.y() + self._TOP_GAP                     # 完全展开静止位置
        hidden = S.y() - self.height() - self._TOP_GAP     # 收起位：整条滑出屏幕上方
        y = int(round(hidden + (y_full - hidden) * self._expand))
        self.move(self._slot_x, y)

    def _park_above(self):
        """显示前先停在屏幕上方之外（收起位），避免首帧闪现。"""
        S = self._screen_geo()
        self.move(self._slot_x, S.y() - self.height() - self._TOP_GAP)

    expand = Property(float, get_expand, set_expand)

    # ------------------------------------------- contentWidth / contentHeight

    def _get_content_width(self) -> float:
        return self.width()

    def _set_content_width(self, value: float):
        self.setFixedWidth(int(value))
        # 内容钉在最终宽度（与展开动画同一策略）：伸缩动画全程省略文字恒定，
        # 超出胶囊的部分由父级矩形裁剪渐进露出，文字长度无逐帧跳动
        if self._content.width() != self._full_w:
            self._content.setFixedWidth(self._full_w)
        self.layout().activate()
        self._sync_bar_visibility()   # 长度伸缩动画中间态同样按宽度控制进度条显隐
        self.layout_dirty.emit()   # 宽度伸缩中 → 协调者实时居中整组

    def _get_content_height(self) -> float:
        return self.height()

    def _set_content_height(self, value: float):
        self.setFixedHeight(int(value))
        # 仅完全展开时保持顶部锚定静止位；展开动画进行中（expand<1）不干预，
        # 垂直滑入由 _apply_slot 按 expand 驱动，避免两处 move 互相覆盖造成抖动
        if self._expand >= 0.99:
            S = self._screen_geo()
            self.move(self.x(), S.y() + self._TOP_GAP)

    contentWidth = Property(float, _get_content_width, _set_content_width)
    contentHeight = Property(float, _get_content_height, _set_content_height)


class CapsuleNotification(QObject):
    """多胶囊协调者：可用提示（瞬态）在左、传输胶囊在右，整组实时居中。

    对外 API 与旧版单胶囊完全一致，sync_window / DropZone 无需改动：
    show_available / begin_transfer / set_progress / is_transferring /
    set_queue_waiting / complete / dismiss / isVisible / frameGeometry / close。

    行为：
    - 新可用消息：独立胶囊悬浮 _AVAIL_MS(2.5s) 后自动收起；传输中则在传输胶囊左侧
      并排显示，收起后传输胶囊随整组重排平滑回中。
    - 可用胶囊在场时开始传输：同一胶囊就地过渡为传输态（同胶囊过渡），不另起新
      传输胶囊；换位后备用胶囊承担新的“可用”角色。
    - 传输胶囊永远不被“可用”顶掉；多条可用以最新替换（始终单条可用胶囊）。
    - 点击可用胶囊 → 收起该瞬态胶囊并发出 paste_requested（与旧版点击触发热点一致）。
    """

    paste_requested = Signal()
    # Linux/macOS：可用态胶囊"接收"按钮被点击（聚合自 _available，sender 守卫）。
    # Windows 无此按钮，信号永不发射。
    receive_requested = Signal()
    # 传输胶囊"取消"按钮被点击（聚合自 _transfer，sender 守卫）→ 请求取消当前投递
    cancel_requested = Signal()
    # 冲突询问（目标已有同名文件）用户决策：True=替换(覆盖)，False=取消(跳过)
    replace_confirmed = Signal(bool)
    # 瞬态"可用远程文件"胶囊已收起/隐藏（超时、点击或被动 dismiss 均触发）：
    # 调用方（sync_window）据此释放系统级 Ctrl+V 劫持
    available_hidden = Signal()

    _AVAIL_MS = 2500   # 新可用消息悬浮时长（到时自动收起）
    _HINT_MS = 1000    # 提示态（如"无效的粘贴位置"）悬浮时长，短于可用消息，轻量 toast 即时收起
    _ERROR_MS = 2000   # 投递失败错误提示悬浮时长（双行内容，比单行提示稍长保证可读）
    _GAP = 14          # 并排胶囊间距

    def __init__(self, parent=None):
        super().__init__(parent)
        self._available = _CapsuleItem()   # 瞬态"有可用文件"提示（最新为主，最多一条）
        self._transfer = _CapsuleItem()    # 持久传输胶囊（进度/排队/对钩）
        # 两条胶囊共用角色信号：同胶囊过渡时会换位（可用↔传输），点击/隐藏
        # 广播一律以"触发者是否仍为可用角色"为准（sender 守卫），换位无需重接线
        for cap in (self._available, self._transfer):
            cap.paste_requested.connect(self._on_available_clicked)
            cap.confirm_chosen.connect(self._on_confirm_chosen)
            cap.receive_requested.connect(self._on_receive_requested)
            cap.cancel_requested.connect(self._on_cancel_requested)
            cap.layout_dirty.connect(self._relayout)
            cap.layout_dirty.connect(self._on_available_layout_dirty)
        self._avail_timer = QTimer(self)
        self._avail_timer.setSingleShot(True)
        self._avail_timer.timeout.connect(self._on_avail_timeout)
        # 提示态（如"无效的粘贴位置"）期间新可用消息不得覆盖提示
        self._hint_active = False
        # 冲突询问（"替换/取消"）期间新可用/提示/错误均不得覆盖，等待用户决策
        self._ask_active = False
        # 当前"可用"胶囊代表的会话 id（与 begin_transfer 比对，决定是否同胶囊过渡）
        self._available_session = None

    # ------------------------------------------------------------ 对外 API

    def show_available(self, file_name: str, total_bytes: int, session_id=None,
                       play_sound: bool = True):
        """新可用消息：瞬态胶囊悬浮 2.5s 后自动收起（最新为主，重启计时）。

        提示态（如"无效的粘贴位置"）期间不覆盖提示，避免无效提示被新到的
        可用消息遮挡；提示收起后才恢复正常。冲突询问期间同样不覆盖（等用户决策）。
        play_sound=False 用于恢复展示（如取消保存目录后还原胶囊），不重复响铃。
        """
        if self._hint_active or self._ask_active:
            return
        self._avail_timer.stop()
        self._available_session = session_id
        self._available.show_available(file_name, total_bytes)
        if play_sound:
            play_delivery_sound()
        self._relayout()
        self._avail_timer.start(self._AVAIL_MS)

    def show_hint(self, text: str):
        """轻提示态：瞬态胶囊显示纯文本（如"无效的粘贴位置"），1s 后自动收起。

        提示态优先于可用消息：顶掉当前"可用远程文件"提示（含其剩余计时），
        期间新到的可用消息不再覆盖提示，直到提示收起。专用 _HINT_MS 计时，
        比可用消息（_AVAIL_MS）更短，保证无效提示即时报错即走。冲突询问期间不覆盖。
        """
        if self._ask_active:
            return
        self._hint_active = True
        self._avail_timer.stop()
        self._available_session = None
        self._available.show_hint(text)
        self._relayout()
        self._avail_timer.start(self._HINT_MS)

    def show_error(self, title: str, subtitle: str, duration_ms: int | None = None):
        """投递失败错误提示：警示胶囊（橙色感叹号 + 双行文字）后自动收起。

        与 show_hint 同理：顶掉当前"可用/提示"（含剩余计时），期间新到的可用
        消息不覆盖，直到错误提示收起。双行内容稍长，默认时长 2s 保证可读；
        "远程文件不可用"等轻量错误由调用方传入 1s 短时长。
        冲突询问期间不覆盖。
        """
        if self._ask_active:
            return
        self._hint_active = True
        self._avail_timer.stop()
        self._available_session = None
        self._available.show_error(title, subtitle)
        self._relayout()
        self._avail_timer.start(duration_ms if duration_ms is not None
                                else self._ERROR_MS)

    def show_announcement(self, text: str, duration_ms: int | None = None):
        """公告提示：顶部胶囊显示公告正文（无"投递"标识），自动收起。

        与 show_hint 同理不抢焦点、不响应点击，期间新到的可用/提示/错误消息
        不覆盖，直到公告收起。悬浮时长默认按正文长度自适应——短公告短显示、
        长公告长显示（约 1.8s + 每字 80ms，上限 8s），避免长短不一的公告
        读不完或空转。冲突询问期间不覆盖。
        """
        if self._ask_active:
            return
        self._hint_active = True
        self._avail_timer.stop()
        self._available_session = None
        self._available.show_announcement(text)
        play_announcement_sound()
        self._relayout()
        if duration_ms is None:
            duration_ms = min(1800 + 80 * len(text), 8000)
        self._avail_timer.start(duration_ms)

    def ask_replace(self, title: str, subtitle: str, session_id=None):
        """冲突询问：可用槽位显示"替换/取消"按钮，等待用户对同名文件的决策。

        与 show_hint 同理不抢焦点，但不自动收起（等用户响应按钮）；期间新的
        可用/提示/错误消息均不覆盖，避免询问被新事件顶掉后粘贴语义丢失。
        session_id 用于决策后 begin_transfer 同胶囊过渡（可用槽位直接转为传输态）。
        """
        self._ask_active = True
        self._hint_active = True
        self._avail_timer.stop()
        self._available_session = session_id
        self._available.ask_replace(title, subtitle)
        self._relayout()

    def begin_transfer(self, file_name: str, total_bytes: int, session_id=None):
        """开始传输：优先让"可用"胶囊就地过渡为传输态（同胶囊过渡）。

        可用提示本身即本次粘贴消费的会话，无需额外弹出一条传输胶囊：
        内容（标题/提示/进度条）在原胶囊内平滑切换，而不是收起可用、另起
        一条传输胶囊。仅当没有可用胶囊悬浮（可用超时后的热键粘贴、排队接管
        时可用已收起），或可用胶囊属于其他会话（排队接管时更新的可用提示仍
        在等待粘贴）时，才由独立传输胶囊呈现。
        """
        self._hint_active = False
        self._avail_timer.stop()
        if (self._available.isVisible()
                and (session_id is None or session_id == self._available_session)):
            # 同胶囊过渡：可用胶囊就地转为传输态；原传输胶囊换位成新的"可用"
            # 待用，并收起旧完成态，避免两条胶囊同时悬浮
            self._available.begin_transfer(file_name, total_bytes)
            spare = self._transfer
            self._available, self._transfer = self._transfer, self._available
            spare.dismiss()
            self._available_session = None
        else:
            self._transfer.begin_transfer(file_name, total_bytes)
        self._relayout()

    def set_progress(self, received: int, total: int):
        self._transfer.set_progress(received, total)

    def is_transferring(self) -> bool:
        """当前是否有传输胶囊处于传输态（进度条可见）。"""
        return self._transfer.is_transferring()

    def set_queue_waiting(self, count: int):
        self._transfer.set_queue_waiting(count)

    def complete(self):
        self._transfer.complete()

    def dismiss(self):
        """手动收起：优先收掉瞬态可用胶囊；无可用时收传输胶囊。"""
        self._hint_active = False
        self._ask_active = False
        if self._available.isVisible():
            self._available_session = None
            self._available.dismiss()
        else:
            self._transfer.dismiss()
        self._avail_timer.stop()

    def isVisible(self) -> bool:
        return self._available.isVisible() or self._transfer.isVisible()

    def available_visible(self) -> bool:
        """瞬态"可用远程文件"胶囊是否悬浮中（尚未被传输消费/收起）。"""
        return self._available.isVisible()

    def frameGeometry(self):
        """整组可见胶囊的包围矩形（DropZone 避让用，与旧版语义一致）。"""
        rect = None
        for cap in (self._available, self._transfer):
            if cap.isVisible():
                rect = cap.frameGeometry() if rect is None else rect.united(cap.frameGeometry())
        if rect is None:
            S = QApplication.primaryScreen().availableGeometry()
            rect = QRect(S.center().x() - 5, S.y() + self._transfer._TOP_GAP, 10, 1)
        return rect

    def close(self):
        self._avail_timer.stop()
        self._hint_active = False
        self._ask_active = False
        self._available.close()
        self._transfer.close()

    # ------------------------------------------------------------ 内部

    def _on_confirm_chosen(self, replace: bool):
        """用户点击"替换/取消"：仅响应可用槽位的按钮，收起询问并广播决策。"""
        if self.sender() is not self._available:
            return
        self._ask_active = False
        self._hint_active = False
        self._avail_timer.stop()
        self._available_session = None
        self._available.dismiss()
        self.replace_confirmed.emit(replace)

    def _on_available_clicked(self):
        """点击瞬态可用胶囊：收起并请求粘贴（上游失败时 dismiss 再次收起为幂等）。

        两条胶囊共用 paste_requested，同胶囊过渡换位后触发者不再是"可用"
        角色（传输态进度条可见时也不发射点击），sender 守卫保证只响应可用胶囊。
        """
        if self.sender() is not self._available:
            return
        self._hint_active = False
        self._avail_timer.stop()
        self._available_session = None
        self._available.dismiss()
        self.paste_requested.emit()

    def _on_receive_requested(self):
        """Linux/macOS：点击可用态胶囊"接收"按钮 → 通知调用方选择保存位置后接收。

        sender 守卫只响应可用槽位（同胶囊过渡换位后触发者不再是"可用"角色）。
        停止超时计时保持胶囊悬浮（保存位置选择是模态框，胶囊不应在此期间消失）；
        调用方用户取消时会重新 show_available 恢复计时，选中后进入接收流程。
        """
        if self.sender() is not self._available:
            return
        self._avail_timer.stop()
        self.receive_requested.emit()

    def _on_cancel_requested(self):
        """点击传输胶囊"取消"按钮 → 通知调用方取消当前投递（接收）任务。

        sender 守卫只响应传输槽位（同胶囊过渡换位后触发者不一定是"可用/传输"，
        以"传输胶囊"为准）。传输态取消后胶囊去向（下一排队/已取消显示）由调用方
        决定并回调，本协调者仅透明转发。
        """
        if self.sender() is not self._transfer:
            return
        self.cancel_requested.emit()

    def show_cancelled(self):
        """取消状态：传输胶囊显示"投递已取消"（样式参考完成态）。"""
        self._transfer.show_cancelled()

    def _on_avail_timeout(self):
        self._hint_active = False
        self._available_session = None
        self._available.dismiss()

    def _on_available_layout_dirty(self):
        """可用胶囊几何变化：仅在其真正隐藏（收起动画到落点）后广播 available_hidden。

        layout_dirty 在展开/收起每一帧都会触发，此处只认"已隐藏"状态，
        供 sync_window 释放系统级 Ctrl+V 劫持（重复广播无副作用）。
        """
        if self.sender() is not self._available:
            return
        if not self._available.isVisible():
            self.available_hidden.emit()

    def _relayout(self):
        """按各胶囊当前宽度整组水平居中：可用在左、传输在右。

        任一胶囊展开/收起/伸缩的每一帧都会触发本方法（见 layout_dirty），
        直接下发槽位完成“实时居中”：
        - 可用胶囊滑入时宽度渐增 → 传输胶囊逐帧左移腾位；
        - 可用胶囊收起时宽度渐减 → 传输胶囊逐帧右移回中；
        - 仅剩单条时即自身居中（与旧版一致）。
        """
        caps = [c for c in (self._available, self._transfer)
                if c.isVisible() and c._expand > 0.001]
        if not caps:
            return
        # Linux：以可用胶囊自身实际屏幕的几何为中心（避免 primaryScreen 与实际
        # 所在屏幕不一致导致整组偏到左上角）；Windows/macOS 沿用 primaryScreen。
        if Config.IS_LINUX:
            scr = caps[0].screen()
            S = scr.availableGeometry() if scr is not None \
                else QApplication.primaryScreen().availableGeometry()
        else:
            S = QApplication.primaryScreen().availableGeometry()
        total_w = sum(c.width() for c in caps) + self._GAP * (len(caps) - 1)
        x = S.center().x() - total_w // 2
        for cap in caps:
            cap.apply_slot(x)
            x += cap.width() + self._GAP