"""
权限管理面板
主机端专用：查看并切换各连接端的同步权限（只读 / 读写）
Copyright (c) 2026 Lisselde_E <Lisselde.E@outlook.com>.
Licensed under the GNU General Public License v3.0.
"""
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QFrame,
    QScrollArea, QWidget, QApplication
)
from PySide6.QtCore import Qt, QTimer, QEvent
from PySide6.QtGui import QPalette, QColor, QPainter, QFont, QFontMetrics

from i18n import I18n
from ui.sync_window import PermSegmentedControl
from ui.widgets import AnimatedButton, BUTTON_STYLES
from utils.nickname import nickname


class PermManageDialog(QDialog):
    """权限管理面板（主机端专用）

    每行一个已认证连接端：端昵称（按 end_id 派生，未登记时回退 IP）+ 只读/读写权限胶囊。
    - 切换中：该行胶囊置灰（复用模式切换占位，宽度不变避免布局跳动）
    - 收 ACK：胶囊落定 + 底部状态提示「已切换为只读/读写」
    - 重发超限：胶囊回滚 + 底部状态提示「切换失败（对端无响应）」
    - 断开：移除该行
    """

    def __init__(self, server, parent=None):
        super().__init__(parent)
        self.server = server
        self.setWindowTitle(I18n.tr('perm_dialog_title'))
        # 非模态面板：带系统关闭按钮，不阻塞主窗口
        self.setWindowFlags(Qt.Dialog | Qt.WindowCloseButtonHint)
        self.setMinimumSize(460, 580)
        self.setMaximumWidth(580)

        self._rows = {}          # client_id -> {label, seg}
        self._state_label = None
        self._state_timer = None
        self._empty_label = None

        self._init_ui()

        # 连接服务端权限信号（跨线程信号由 Qt 自动排队回 UI 线程）
        self.server.perm_switching.connect(self._on_perm_switching)
        self.server.perm_ack_received.connect(self._on_perm_ack)
        self.server.perm_switch_failed.connect(self._on_perm_failed)
        self.server.client_connected.connect(lambda cid: self._refresh())
        self.server.client_identity_updated.connect(self._on_client_identity_updated)
        self.server.client_disconnected.connect(self._on_client_disconnected)

        self._refresh()

    # ---------- UI ----------

    def _make_perm_seg(self) -> PermSegmentedControl:
        """统一尺寸的只读/读写胶囊（随面板整体放大）。

        宽度按当前语言文案实测自适应（中文基准 112px，英文等较长文案自动加宽），
        避免固定宽度下「Read-only / Read-write」被半区裁切。
        """
        seg = PermSegmentedControl()
        font = QFont(seg.font())
        font.setPixelSize(12)
        seg.setFont(font)
        fm = QFontMetrics(font)
        text_w = max(
            fm.horizontalAdvance(I18n.tr('perm_read_only')),
            fm.horizontalAdvance(I18n.tr('perm_read_write')),
        )
        # 每半区内气泡左右留白 3px，文字两侧各留约 12px，再取 112px 作为下限
        seg_w = max(112, 2 * (text_w + 12) + 6)
        seg.setFixedSize(seg_w, 28)
        return seg

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(20, 16, 20, 16)

        # 标题
        title_label = QLabel(I18n.tr('perm_dialog_title'))
        title_label.setStyleSheet("""
            QLabel { font-size: 17px; font-weight: bold; color: #339af0; }
        """)
        layout.addWidget(title_label)

        # 新加入连接端的默认权限设置（免去逐个手动修改）
        default_row = QHBoxLayout()
        default_row.setSpacing(8)
        default_label = QLabel(I18n.tr('perm_default_label'))
        dark = self._is_dark()
        default_label.setStyleSheet(
            f"font-size: 13px; color: {'#a0a0a0' if dark else '#495057'};"
        )
        default_row.addWidget(default_label)
        default_row.addStretch()
        self._default_seg = self._make_perm_seg()
        self._default_seg.set_perm(self.server.default_perm, animate=False)
        self._default_seg.perm_switch_requested.connect(self._on_default_perm_requested)
        default_row.addWidget(self._default_seg)
        layout.addLayout(default_row)

        # 默认权限设置与下方房间号列表之间用一条细线分隔
        separator = QFrame()
        separator.setFixedHeight(1)
        separator.setStyleSheet(
            "QFrame { background: %s; border: none; }"
            % ('rgba(255,255,255,40)' if dark else 'rgba(0,0,0,25)')
        )
        layout.addWidget(separator)

        # 连接端列表滚动区
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        # 细圆角浮动滚动条：去掉系统经典箭头与轨道槽，跟随深浅主题
        sb_handle = "#5c5c63" if dark else "#c4c4c9"
        sb_hover = "#787880" if dark else "#a8a8ae"
        scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollBar:vertical { background: transparent; width: 8px; margin: 2px 0; }"
            f"QScrollBar::handle:vertical {{ background: {sb_handle};"
            " border-radius: 3px; min-height: 36px; margin: 0 1px; }"
            f"QScrollBar::handle:vertical:hover {{ background: {sb_hover}; }}"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical"
            " { height: 0; background: none; border: none; }"
            "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical"
            " { background: transparent; }"
        )

        self._list_container = QWidget()
        self._list_layout = QVBoxLayout(self._list_container)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(7)
        self._list_layout.addStretch()
        scroll.setWidget(self._list_container)
        layout.addWidget(scroll, stretch=1)

        # 底部状态提示（轻量反馈，短暂显示后自动清空）
        self._state_label = QLabel('')
        self._state_label.setStyleSheet("font-size: 12px; color: #868e96;")
        self._state_label.setWordWrap(True)
        layout.addWidget(self._state_label)

        self._state_timer = QTimer(self)
        self._state_timer.setSingleShot(True)
        self._state_timer.setInterval(2000)
        self._state_timer.timeout.connect(lambda: self._state_label.setText(''))

        # 关闭按钮：使用全局取消样式（同进度/创建等对话框），深浅色下均不突兀
        # 只钉宽度、高度交由样式内边距决定：固定 30px 会把文字底部裁掉
        close_btn = AnimatedButton(I18n.tr('close'))
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.setFixedWidth(112)
        close_btn.setStyleSheet(BUTTON_STYLES['secondary'])
        close_btn.clicked.connect(self.close)
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

    def _is_dark(self) -> bool:
        win = self.window()
        pal = win.palette() if win is not None and win is not self else QApplication.palette()
        bg = pal.color(QPalette.Window)
        return (bg.red() * 0.299 + bg.green() * 0.587 + bg.blue() * 0.114) < 128

    # ---------- 行管理 ----------

    def _refresh(self):
        """按当前已认证连接端重建行列表（连接/刷新时调用，行状态保留）"""
        with self.server._lock:
            entries = [(cid, info) for cid, info in list(self.server.clients.items())
                       if info.get('authenticated')]

        # 移除已不存在的行
        for cid in list(self._rows.keys()):
            if cid not in {e[0] for e in entries}:
                self._remove_row(cid)

        for cid, info in entries:
            if cid in self._rows:
                self._update_row_label(cid, info)  # end_id 可能晚于建行到达
                continue
            self._add_row(cid, info)

        # 空状态提示
        empty_visible = not entries
        if self._empty_label is None:
            self._empty_label = QLabel(I18n.tr('perm_dialog_empty'))
            self._empty_label.setStyleSheet("font-size: 13px; color: #adb5bd;")
            self._empty_label.setAlignment(Qt.AlignCenter)
            self._list_layout.insertWidget(0, self._empty_label)
        self._empty_label.setVisible(empty_visible)

    def _add_row(self, client_id: str, info: dict):
        """添加一个连接端行：端昵称（未登记 end_id 时回退 IP）+ 权限胶囊"""
        row = QWidget()
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(6, 3, 6, 3)
        row_layout.setSpacing(10)

        nick_label = QLabel()
        dark = self._is_dark()
        nick_label.setStyleSheet(
            f"font-size: 13px; color: {'#a0a0a0' if dark else '#495057'};"
        )
        row_layout.addWidget(nick_label)

        row_layout.addStretch()

        seg = self._make_perm_seg()
        seg.set_perm(info.get('perm', "rw"), animate=False)
        seg.perm_switch_requested.connect(
            lambda perm, cid=client_id: self._on_perm_requested(cid, perm)
        )
        row_layout.addWidget(seg)

        self._rows[client_id] = {'widget': row, 'label': nick_label, 'seg': seg}
        self._list_layout.insertWidget(self._list_layout.count() - 1, row)
        self._update_row_label(client_id, info)

    def _update_row_label(self, client_id: str, info: dict):
        """行标题按 end_id 派生端昵称（与聊天面板/主机浮层同一套逻辑）；
        尚未收到 END_INFO 时回退 IP，IP 始终放在悬浮提示里便于区分。"""
        row = self._rows.get(client_id)
        if row is None:
            return
        nick = nickname(info.get('end_id') or '')
        ip = info.get('ip') or client_id.split(':')[0]
        row['label'].setText(nick or ip)
        row['label'].setToolTip(f"{nick}（{ip}）" if nick else ip)

    def _on_client_identity_updated(self, client_id: str):
        with self.server._lock:
            info = dict(self.server.clients.get(client_id) or {})
        if info:
            self._update_row_label(client_id, info)

    def _remove_row(self, client_id: str):
        """移除一个连接端行"""
        row = self._rows.pop(client_id, None)
        if row:
            row['widget'].deleteLater()

    def _on_client_disconnected(self, client_id: str):
        """连接端断开：移除行"""
        self._remove_row(client_id)
        # 同步刷新空状态
        with self.server._lock:
            remaining = [
                cid for cid, info in self.server.clients.items()
                if info.get('authenticated')
            ]
        if self._empty_label is not None:
            self._empty_label.setVisible(not remaining)

    # ---------- 切换交互 ----------

    def _on_default_perm_requested(self, target_perm: str):
        """顶部默认权限胶囊点击：设置【新加入连接端】的默认权限（即时生效，无需 ACK）"""
        if self.server.set_default_perm(target_perm):
            # 即时生效，无需等 ACK：直接落定档位（带滑动动画，与行内切换视觉一致）
            self._default_seg.set_perm(target_perm, animate=True)
            self._show_state(I18n.tr('perm_default_saved'))
        else:
            # 服务端拒绝：恢复当前档位
            self._default_seg.set_perm(self.server.default_perm, animate=False)

    def _on_perm_requested(self, client_id: str, target_perm: str):
        """行内胶囊点击：向服务端发起权限切换"""
        row = self._rows.get(client_id)
        if not row:
            return
        if not self.server.set_perm(client_id, target_perm):
            # 服务端拒绝（权限未变化/切换进行中）：恢复胶囊原档位（无动画，避免闪烁）
            with self.server._lock:
                info = self.server.clients.get(client_id)
            row['seg'].set_perm((info or {}).get('perm', "rw"), animate=False)
        else:
            # 乐观更新（与模式切换一致）：气泡立即滑向目标侧，切换中置灰等待对端 ACK
            row['seg'].set_perm(target_perm, animate=True)

    def _on_perm_switching(self, client_id: str, new_perm: str):
        """权限切换发起：该行胶囊置灰，等待对端 ACK"""
        row = self._rows.get(client_id)
        if row:
            row['seg'].set_switching(True)

    def _on_perm_ack(self, client_id: str, perm: str):
        """权限应用成功回执：胶囊落定 + 状态提示"""
        row = self._rows.get(client_id)
        if row:
            row['seg'].set_switching(False)
            # 乐观更新早已把气泡滑向目标并设好当前档位；只有 ACK 权限与当前档位
            # 不一致时才需重新落定，否则会 _stop_anim() 掐断正在进行的滑动动画，
            # 造成“行内胶囊没动画、顶部默认胶囊有动画”的观感差异。
            if row['seg'].perm() != perm:
                row['seg'].set_perm(perm, animate=False)
            if perm == "ro":
                self._show_state(I18n.tr('perm_to_readonly'))
            else:
                self._show_state(I18n.tr('perm_to_readwrite'))

    def _on_perm_failed(self, client_id: str, old_perm: str, new_perm: str):
        """权限切换失败（对端无响应）：胶囊回滚 + 状态提示"""
        row = self._rows.get(client_id)
        if row:
            row['seg'].set_switching(False)
            row['seg'].set_perm(old_perm, animate=True)
            self._show_state(I18n.tr('perm_switch_failed'))

    def _show_state(self, message: str):
        """底部状态提示（2 秒后自动清空）"""
        self._state_label.setText(message)
        self._state_timer.start()
