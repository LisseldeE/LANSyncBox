"""
设置对话框
主界面入口：左侧分类菜单（常规/系统/缓存）+ 右侧内容区
Copyright (c) 2026 Lisselde_E <Lisselde.E@outlook.com>.
Licensed under the GNU General Public License v3.0.
"""
import os
from pathlib import Path

from PySide6.QtWidgets import (
    QDialog, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QScrollArea, QFrame, QApplication, QMessageBox, QStackedWidget, QComboBox,
    QProgressBar,
)
from PySide6.QtCore import Qt, Signal, QRectF, QUrl, QThread
from PySide6.QtGui import QPainter, QColor, QFont, QPalette, QDesktopServices

from config import Config, UserConfig
from i18n import I18n
from ui.widgets import (
    ToggleSwitch, AnimatedButton, BUTTON_STYLES, DeliverySettingsPanel,
)
from utils.nickname import nickname
from sync.file_manager import safe_rmtree
from ui.storage_wizard import StorageWizardDialog
from utils.storage_migration import FAIL_NO_SPACE


def _is_dark(widget=None) -> bool:
    """判断当前是否深色主题（基于窗口调色板亮度）"""
    win = widget.window() if widget is not None else None
    pal = win.palette() if win is not None else QApplication.palette()
    bg = pal.color(QPalette.Window)
    return (bg.red() * 0.299 + bg.green() * 0.587 + bg.blue() * 0.114) < 128


def _dir_size(path: Path) -> int:
    """计算单个目录占用大小（字节），失败项跳过（供后台线程调用）"""
    total = 0
    try:
        for dirpath, _dirnames, filenames in os.walk(str(path)):
            for fn in filenames:
                try:
                    total += os.path.getsize(os.path.join(dirpath, fn))
                except (OSError, PermissionError):
                    pass
    except (OSError, PermissionError):
        pass
    return total


class _CacheClearWorker(QThread):
    """后台删除缓存目录：大目录递归删除时不再阻塞界面"""
    cleared = Signal(str)  # 目录名

    def __init__(self, path: Path, parent=None, discard_db: bool = True):
        super().__init__(parent)
        self._path = path
        self._discard_db = discard_db

    def run(self):
        # 先失效房间库：库残留而目录被清空，重入同房间会被判成本地全量删除
        if self._discard_db:
            from sync import room_instance as room_inst
            db_path = room_inst.room_db_path(self._path.name)
            if not room_inst.discard_room_db(db_path):
                self.cleared.emit(self._path.name)
                return
        try:
            safe_rmtree(str(self._path))
        except Exception:
            pass
        self.cleared.emit(self._path.name)


class _CacheSizeWorker(QThread):
    """后台统计目录占用，逐个目录回传，避免大量 stat 调用卡住界面"""
    # 字节数用 64 位整型：目录超过 2GB 时 32 位 int 会溢出（shiboken 警告并截断）
    size_ready = Signal(int, str, 'qlonglong')  # 批次号, 目录名, 字节

    def __init__(self, paths, generation: int, parent=None):
        super().__init__(parent)
        self._paths = list(paths)
        self._generation = generation

    def run(self):
        for p in self._paths:
            if self.isInterruptionRequested():
                return
            self.size_ready.emit(self._generation, p.name, _dir_size(p))


class _CategoryList(QWidget):
    """左侧分类菜单：自绘竖直胶囊列表，选中高亮 + 悬停反馈"""

    picked = Signal(int)

    ITEM_H, GAP, START = 34, 4, 4

    def __init__(self, parent=None):
        super().__init__(parent)
        self.items = []
        self._active = 0
        self._hover = -1
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedWidth(72)

    def set_items(self, titles):
        self.items = list(titles)
        self._active = min(self._active, len(self.items) - 1)
        self._hover = -1
        self.update()

    def set_active(self, idx):
        if idx is not None and idx != self._active:
            self._active = idx
            self.update()

    def _index_at(self, pos):
        if not self.items:
            return -1
        rel = pos.y() - self.START
        if rel < 0:
            return -1
        step = self.ITEM_H + self.GAP
        idx = rel // step
        return idx if idx < len(self.items) else -1

    def _item_rect(self, i):
        y = self.START + i * (self.ITEM_H + self.GAP)
        return QRectF(self.START, y, self.width() - 2 * self.START, self.ITEM_H)

    def paintEvent(self, _):
        if not self.items:
            return
        dark = _is_dark(self)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        f = QFont(self.font())
        f.setPointSize(10)
        f.setWeight(QFont.Weight.DemiBold)
        f_accent = QFont(f)
        f_accent.setWeight(QFont.Weight.Bold)
        p.setFont(f)
        for i, t in enumerate(self.items):
            r = self._item_rect(i)
            # 悬停灰底：即便该项正处于选中态也保留（切换后鼠标未离开时不消失）
            if i == self._hover:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#eef0f3") if not dark else QColor("#2d3036"))
                p.drawRoundedRect(r, 6, 6)
            if i == self._active:
                # 选中：左缘一条纤细灰条（贴合边缘，不参与文字排版）+ 选中文字居中加粗变深
                bar = QRectF(r.left(), r.top() + (r.height() - 16) / 2, 3, 16)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#5a626f") if not dark else QColor("#cdd3db"))
                p.drawRoundedRect(bar, 1.5, 1.5)
                p.setPen(QColor("#1a1d21") if not dark else QColor("#eef0f3"))
                p.setFont(f_accent)
            elif i == self._hover:
                p.setPen(QColor("#212529") if not dark else QColor("#ced4da"))
                p.setFont(f)
            else:
                p.setPen(QColor("#868e96") if not dark else QColor("#9aa0a8"))
                p.setFont(f)
            # 文字相对按钮居中，不因指示条偏移
            p.drawText(r, Qt.AlignCenter, t)
        p.end()

    def mousePressEvent(self, e):
        idx = self._index_at(e.position().toPoint())
        if idx >= 0:
            self.picked.emit(idx)
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        h = self._index_at(e.position().toPoint())
        if h != self._hover:
            self._hover = h
            self.update()

    def leaveEvent(self, e):
        if self._hover != -1:
            self._hover = -1
            self.update()
        super().leaveEvent(e)


class SettingsDialog(QDialog):
    """设置对话框

    左侧分类菜单（常规/系统/投递/缓存）+ 右侧内容区，分类切换带淡出淡入过渡。
    - 常规：子分类「通用」= 退出房间询问（confirm_leave_no_ask 取反）、自动检查更新
      （Config.ENABLE_CHECK_UPDATE=False 时整行隐藏）；子分类「辅助」= 屏幕顶部快捷添加
    - 系统：接收推送公告、新公告通过胶囊栏显示、公告提示音、私信提示音
    - 缓存：列出 SyncFolder 下全部一级子目录（排除 preview，含空目录与
      非房间号干扰目录），每项显示名称/占用/「清空」按钮（删除整个目录），
      右上角「缓存位置」打开位置向导、「管理文件夹」打开 SyncFolder
    """

    cache_changed = Signal()  # 缓存目录被清空，通知主窗刷新缓存占用
    storage_changed = Signal()  # 缓存位置变化（无迁移的快速切换），通知主窗重设监听
    announcements_toggled = Signal(bool)  # 「接收推送公告」开关变化（True=开启）
    drop_zone_toggled = Signal(bool)  # 「屏幕顶部快捷添加」开关变化（True=开启）
    clean_cache_toggled = Signal(bool)  # 「退出房间时清理缓存」开关变化（True=开启）
    festival_changed = Signal()  # 节日装扮开关或地区偏好变化，通知主窗重建装饰

    def __init__(self, parent=None, storage_controller=None):
        super().__init__(parent)
        self.setWindowTitle(I18n.tr('settings'))
        # 非模态面板：带系统关闭按钮，不阻塞主窗口
        self.setWindowFlags(Qt.Dialog | Qt.WindowCloseButtonHint)
        # 尺寸参考创建房间对话框（固定宽度 400，高度可调整）
        self.setFixedWidth(400)
        self.setMinimumHeight(360)
        self.resize(400, 400)

        self._menu = None
        self._stack = None
        self._auto_update_row = None
        self._toggles = {}
        self._cache_rows = {}          # 目录名 -> 行 widget
        self._cache_size_labels = {}   # 目录名 -> 占用文本 label
        self._cache_clear_buttons = {} # 目录名 -> 清空按钮
        self._cache_sizes = {}         # 目录名 -> 已统计字节数（跨重建复用，避免重复扫描）
        self._cache_rows_layout = None
        self._cache_empty_label = None
        self._cache_watcher = None
        self._cache_refresh_timer = None
        self._size_workers = []        # 持有后台统计线程引用，防止运行中就被回收
        self._size_generation = 0      # 统计批次号：重建列表后旧批次结果作废
        self._clear_workers = []       # 持有后台删除线程引用
        self._clearing = set()         # 正在后台删除的目录名
        self._trust_rows_layout = None # 信任设备列表容器
        self._storage_controller = storage_controller
        self._storage_dialog = None     # 「缓存位置」弹窗（非模态）
        self._storage_progress = None
        self._storage_status = None
        self._storage_path_label = None
        self._storage_status_error = False

        self._init_ui()
        self._connect_storage_controller()
        self._setup_cache_watcher()
        self._rebuild_cache_rows()
        self._rebuild_trust_rows()

    # ---------- UI ----------

    def _init_ui(self):
        # 布局间距与创建/加入对话框一致（20px 外边距、15px 间距）
        root = QHBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(15)

        # 左侧分类菜单
        self._menu = _CategoryList(self)
        self._menu.set_items([
            I18n.tr('settings_category_general'),
            I18n.tr('settings_category_system'),
            I18n.tr('settings_category_delivery'),
            I18n.tr('settings_category_cache'),
            I18n.tr('settings_category_trust'),
        ])
        self._menu.picked.connect(self._switch_category)
        root.addWidget(self._menu)

        # 右侧内容区（切换动画作用对象）
        self._stack = QStackedWidget(self)
        self._stack.addWidget(self._build_general_page())
        self._stack.addWidget(self._build_system_page())
        self._stack.addWidget(self._build_delivery_page())
        self._stack.addWidget(self._build_cache_page())
        self._stack.addWidget(self._build_trust_page())
        root.addWidget(self._stack, 1)

        self._menu.set_active(0)
        self._stack.setCurrentIndex(0)

    def _build_general_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 14, 0, 0)
        lay.setSpacing(12)

        # 分组小标题（与创建/加入对话框的字段标签一致：灰色小字）
        lay.addWidget(self._make_section_label(I18n.tr('settings_section_general')))

        # 细线紧贴子分类「通用」字样下方，再排选项
        lay.addWidget(self._make_divider())

        # 退出房间询问（= confirm_leave_no_ask 取反）
        leave_row, leave_sw = self._make_switch_row(
            I18n.tr('settings_confirm_leave_ask'),
            not UserConfig.get_confirm_leave_no_ask(),
            lambda checked: UserConfig.set_confirm_leave_no_ask(not checked),
        )
        lay.addWidget(leave_row)

        # 自动检查更新（Config.ENABLE_CHECK_UPDATE=False 时整行隐藏）
        self._auto_update_row, auto_sw = self._make_switch_row(
            I18n.tr('settings_auto_check_update'),
            UserConfig.get_auto_check_update(),
            lambda checked: UserConfig.set_auto_check_update(checked),
        )
        if not Config.ENABLE_CHECK_UPDATE:
            self._auto_update_row.setVisible(False)
        lay.addWidget(self._auto_update_row)

        # 子分类「辅助」：屏幕顶部快捷添加等辅助能力
        lay.addSpacing(8)
        lay.addWidget(self._make_section_label(I18n.tr('settings_section_aux')))
        lay.addWidget(self._make_divider())
        drop_row, drop_sw = self._make_switch_row(
            I18n.tr('settings_drop_zone'),
            UserConfig.get_drop_zone_enabled(),
            lambda checked: UserConfig.set_drop_zone_enabled(checked),
        )
        drop_sw.stateChanged.connect(self.drop_zone_toggled.emit)
        lay.addWidget(drop_row)

        # 子分类「节日装扮」：总开关 + 地区偏好
        lay.addSpacing(8)
        lay.addWidget(self._make_section_label(I18n.tr('settings_section_festival')))
        lay.addWidget(self._make_divider())
        fest_row, fest_sw = self._make_switch_row(
            I18n.tr('settings_festival_enabled'),
            UserConfig.get_festival_enabled(),
            self._on_festival_switch,
        )
        lay.addWidget(fest_row)
        self._festival_region_row = self._make_choice_row(
            I18n.tr('settings_festival_region'),
            [
                ('auto', I18n.tr('festival_region_auto')),
                ('all', I18n.tr('festival_region_all')),
                ('china', I18n.tr('festival_region_china')),
                ('united states', I18n.tr('festival_region_us')),
            ],
            UserConfig.get_festival_region(),
            self._on_festival_region,
        )
        self._festival_region_row.setEnabled(UserConfig.get_festival_enabled())
        lay.addWidget(self._festival_region_row)

        lay.addStretch()
        return page

    def _on_festival_switch(self, checked: bool):
        UserConfig.set_festival_enabled(checked)
        self._festival_region_row.setEnabled(checked)
        self.festival_changed.emit()

    def _on_festival_region(self, region: str):
        UserConfig.set_festival_region(region)
        self.festival_changed.emit()

    def _build_system_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 14, 0, 0)
        lay.setSpacing(12)

        lay.addWidget(self._make_section_label(I18n.tr('settings_section_notify')))

        # 细线紧贴子分类「通知」字样下方，再排选项
        lay.addWidget(self._make_divider())

        # 接收推送公告（关闭后主界面不显示公告入口；重新开启时恢复已接收公告）
        announce_row, announce_sw = self._make_switch_row(
            I18n.tr('settings_receive_announcements'),
            UserConfig.get_receive_announcements(),
            lambda checked: UserConfig.set_receive_announcements(checked),
        )
        announce_sw.stateChanged.connect(self.announcements_toggled.emit)
        lay.addWidget(announce_row)

        # 新公告通过胶囊栏显示（关闭后公告仅在主界面显示，不播放胶囊）
        capsule_row, capsule_sw = self._make_switch_row(
            I18n.tr('settings_capsule_announcements'),
            UserConfig.get_capsule_announcements(),
            lambda checked: UserConfig.set_capsule_announcements(checked),
        )
        lay.addWidget(capsule_row)

        # 公告提示音（关闭后公告胶囊静音）
        sound_row, sound_sw = self._make_switch_row(
            I18n.tr('settings_announcement_sound'),
            UserConfig.get_announcement_sound_enabled(),
            lambda checked: UserConfig.set_announcement_sound_enabled(checked),
        )
        lay.addWidget(sound_row)

        # 私信提示音（关闭后收到私信不再响铃，未读角标仍正常）
        chat_sound_row, chat_sound_sw = self._make_switch_row(
            I18n.tr('settings_chat_sound'),
            UserConfig.get_chat_sound_enabled(),
            lambda checked: UserConfig.set_chat_sound_enabled(checked),
        )
        lay.addWidget(chat_sound_row)

        lay.addStretch()
        return page

    def _build_delivery_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 14, 0, 0)
        lay.setSpacing(12)

        lay.addWidget(self._make_section_label(I18n.tr('settings_section_delivery')))
        lay.addWidget(self._make_divider())

        # 总开关 + 文本/文件内容开关（与同步界面胶囊浮层共用同一份配置）
        self._delivery_panel = DeliverySettingsPanel()
        lay.addWidget(self._delivery_panel)

        lay.addStretch()
        return page

    def _build_cache_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 14, 0, 0)
        lay.setSpacing(12)

        # 缓存目录标题 + 管理文件夹按钮同一行（标题居左，按钮居右）
        top = QHBoxLayout()
        top.setSpacing(8)
        sec_label = self._make_section_label(I18n.tr('settings_section_cache'))
        # 行高被右侧按钮撑高：文字顶对齐，保持与其它页标题同一基线
        sec_label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        top.addWidget(sec_label)
        top.addStretch()
        # 右侧「缓存位置」「管理文件夹」：可点击文字，与标题同为 11px 且顶部对齐
        dark = _is_dark(self)
        link_color = '#4dabf7' if dark else '#228be6'
        storage_link = QLabel(
            f'<a href="storage" style="color: {link_color};'
            f' text-decoration: none;">{I18n.tr("settings_storage_location")}</a>')
        storage_link.setTextFormat(Qt.RichText)
        storage_link.setTextInteractionFlags(Qt.LinksAccessibleByMouse)
        storage_link.setCursor(Qt.PointingHandCursor)
        storage_link.setStyleSheet('font-size: 11px;')
        storage_link.linkActivated.connect(lambda _href: self._on_change_storage_location())
        top.addWidget(storage_link, 0, Qt.AlignTop)
        if Config.ENABLE_CHECK_UPDATE:
            top.addSpacing(10)
        else:
            # 商店版不允许自定义缓存位置：入口隐藏，只保留「管理文件夹」
            storage_link.setVisible(False)
        self._storage_link = storage_link
        manage_link = QLabel(
            f'<a href="manage" style="color: {link_color};'
            f' text-decoration: none;">{I18n.tr("settings_manage_folders")}</a>')
        manage_link.setTextFormat(Qt.RichText)
        manage_link.setTextInteractionFlags(Qt.LinksAccessibleByMouse)
        manage_link.setCursor(Qt.PointingHandCursor)
        manage_link.setStyleSheet('font-size: 11px;')
        manage_link.linkActivated.connect(lambda _href: self._on_manage_folders())
        top.addWidget(manage_link, 0, Qt.AlignTop)
        lay.addLayout(top)
        lay.addWidget(self._make_divider())

        # 缓存位置：显示当前目录，迁移进行中在下方显示进度条
        storage_row = QWidget()
        storage_lay = QVBoxLayout(storage_row)
        storage_lay.setContentsMargins(0, 0, 0, 0)
        storage_lay.setSpacing(5)
        storage_title = QLabel(I18n.tr('settings_storage_current'))
        storage_title.setStyleSheet('font-size: 12px;')
        storage_lay.addWidget(storage_title)
        self._storage_path_label = QLabel()
        self._storage_path_label.setStyleSheet('font-size: 11px; color: #868e96;')
        storage_lay.addWidget(self._storage_path_label)
        self._storage_progress = QProgressBar()
        self._storage_progress.setRange(0, 1000)
        self._storage_progress.setValue(0)
        self._storage_progress.setTextVisible(False)
        self._storage_progress.setFixedHeight(6)
        self._storage_progress.setStyleSheet("""
            QProgressBar {
                border: none;
                border-radius: 3px;
                background-color: rgba(127, 127, 127, 55);
            }
            QProgressBar::chunk {
                border-radius: 3px;
                background-color: #339af0;
            }
        """)
        self._storage_progress.setVisible(False)
        storage_lay.addWidget(self._storage_progress)
        self._storage_status = QLabel('')
        self._storage_status.setWordWrap(True)
        self._storage_status.setStyleSheet('font-size: 11px; color: #868e96;')
        self._storage_status.setVisible(False)
        storage_lay.addWidget(self._storage_status)
        lay.addWidget(storage_row)
        # 商店版没有自定义位置：当前位置行（含迁移进度）一并隐藏
        if not Config.ENABLE_CHECK_UPDATE:
            storage_row.setVisible(False)

        # 退出房间时清理缓存（与同步界面底部开关共用同一份配置）
        clean_row, self._clean_cache_switch = self._make_switch_row(
            I18n.tr('settings_clean_cache'),
            UserConfig.get_clean_cache_enabled(),
            lambda checked: UserConfig.set_clean_cache_enabled(checked),
        )
        self._clean_cache_switch.setToolTip(I18n.tr('clean_cache_tooltip'))
        self._clean_cache_switch.stateChanged.connect(self.clean_cache_toggled.emit)
        lay.addWidget(clean_row)

        # 缓存目录列表滚动区
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        container = QWidget()
        self._cache_rows_layout = QVBoxLayout(container)
        self._cache_rows_layout.setContentsMargins(0, 0, 0, 0)
        self._cache_rows_layout.setSpacing(10)
        self._cache_rows_layout.addStretch()
        scroll.setWidget(container)
        lay.addWidget(scroll, stretch=1)
        return page

    def _build_trust_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 14, 0, 0)
        lay.setSpacing(12)

        lay.addWidget(self._make_section_label(I18n.tr('settings_section_trust')))
        lay.addWidget(self._make_divider())

        # 信任设备列表滚动区
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        container = QWidget()
        self._trust_rows_layout = QVBoxLayout(container)
        self._trust_rows_layout.setContentsMargins(0, 0, 0, 0)
        self._trust_rows_layout.setSpacing(10)
        scroll.setWidget(container)
        lay.addWidget(scroll, stretch=1)
        return page

    def _rebuild_trust_rows(self):
        """重建信任设备列表。设置只在房间外打开，期间信任表不会变化，无需监听。"""
        lay = self._trust_rows_layout
        if lay is None:
            return
        while lay.count():
            item = lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        error = ''
        pins = {}
        try:
            from network import identity
            pins = identity.list_pins()
        except Exception:
            error = I18n.tr('settings_trust_error')

        if not pins:
            dark = _is_dark(self)
            lbl = QLabel(error or I18n.tr('settings_trust_empty'))
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setStyleSheet(
                f"font-size: 12px; color: {'#a0a0a0' if dark else '#adb5bd'};"
            )
            lay.addWidget(lbl)
            lay.addStretch()
            return

        for end_id, cert_fp in sorted(pins.items(), key=lambda kv: nickname(kv[0])):
            lay.addWidget(self._make_trust_row(end_id, cert_fp))
        lay.addStretch()

    def _make_trust_row(self, end_id: str, cert_fp: str) -> QWidget:
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(12)
        dark = _is_dark(self)

        name_label = QLabel(nickname(end_id))
        name_label.setToolTip(end_id)
        lay.addWidget(name_label)

        fp_label = QLabel(cert_fp[:12])
        fp_label.setToolTip(cert_fp)
        fp_label.setStyleSheet(
            f"font-size: 11px; color: {'#a0a0a0' if dark else '#868e96'};"
        )
        lay.addWidget(fp_label)
        lay.addStretch()

        rm_btn = AnimatedButton(I18n.tr('settings_trust_remove'))
        rm_btn.setCursor(Qt.PointingHandCursor)
        rm_btn.setFixedSize(64, 30)
        rm_btn.setStyleSheet(BUTTON_STYLES['danger'])
        rm_btn.clicked.connect(lambda _, e=end_id: self._on_remove_pin(e))
        lay.addWidget(rm_btn)
        return row

    def _on_remove_pin(self, end_id: str):
        """移除一条信任（仅遗忘；不主动断开，对端下次连接会重新按 TOFU 登记）"""
        try:
            from network import identity
            identity.remove_pin(end_id)
        except Exception:
            pass
        self._rebuild_trust_rows()

    def _make_section_label(self, text: str) -> QLabel:
        """分组小标题：灰色小字（与创建/加入对话框字段标签一致的层级感）"""
        dark = _is_dark(self)
        lbl = QLabel(text)
        lbl.setStyleSheet(
            f"font-size: 11px; color: {'#a0a0a0' if dark else '#868e96'};"
        )
        return lbl

    def _make_divider(self) -> QWidget:
        """子分类下方的细分割线（落到整个子分类之下，而非每个选项下方）"""
        dark = _is_dark(self)
        line = QWidget()
        line.setFixedHeight(1)
        # 用普通 QWidget 承载背景色：QFrame 的 HLine 会叠加 frame 绘制，
        # 导致同类分割线在不同位置出现色差
        line.setAttribute(Qt.WA_StyledBackground, True)
        line.setStyleSheet(
            f"background: {'rgba(255,255,255,32)' if dark else 'rgba(0,0,20,44)'};"
        )
        return line

    def _make_switch_row(self, label_text: str, checked: bool, on_changed):
        """构建「标签 + stretch + ToggleSwitch」单行，返回 (行widget, 开关)
        标签使用默认调色板文字色，与创建/加入对话框的字段标签一致。
        行本身不再画分割线——分隔线统一落在子分类下方（见 _make_divider）。
        """
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 4, 0, 4)
        lay.setSpacing(12)
        label = QLabel(label_text)
        lay.addWidget(label)
        lay.addStretch()
        sw = ToggleSwitch(checked=checked)
        sw.stateChanged.connect(on_changed)
        lay.addWidget(sw)
        return row, sw

    def _make_choice_row(self, label_text: str, options, current, on_changed):
        """构建「标签 + stretch + 下拉框」单行，options 为 [(值, 显示文本)]。"""
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 4, 0, 4)
        lay.setSpacing(12)
        lay.addWidget(QLabel(label_text))
        lay.addStretch()

        combo = QComboBox(row)
        for value, text in options:
            combo.addItem(text, value)
        index = combo.findData(current)
        if index >= 0:
            combo.setCurrentIndex(index)
        combo.setMinimumWidth(120)
        combo.currentIndexChanged.connect(
            lambda _i: on_changed(combo.currentData()))
        lay.addWidget(combo)
        return row

    def set_clean_cache_enabled(self, enabled: bool):
        """同步界面开关变化时回填设置里的开关，避免两处状态不一致"""
        sw = self._clean_cache_switch
        if sw.isChecked() == enabled:
            return
        sw.blockSignals(True)
        sw.setChecked(enabled, animate=False)
        sw.blockSignals(False)

    # ---------- 分类切换 ----------

    def _switch_category(self, idx: int):
        """切换分类：菜单高亮与内容同帧切换（不做过渡动画）。"""
        if idx < 0 or idx >= self._stack.count() or idx == self._stack.currentIndex():
            return
        self._menu.set_active(idx)
        self._stack.setCurrentIndex(idx)

    # ---------- 缓存页 ----------

    def _setup_cache_watcher(self):
        from PySide6.QtCore import QFileSystemWatcher, QTimer
        self._cache_watcher = QFileSystemWatcher(self)
        self._cache_refresh_timer = QTimer(self)
        self._cache_refresh_timer.setSingleShot(True)
        self._cache_refresh_timer.timeout.connect(self._rebuild_cache_rows)
        self._cache_watcher.directoryChanged.connect(self._delayed_refresh_cache)
        self._refresh_watcher()

    def _refresh_watcher(self):
        """重挂文件系统监听（目录被清空后旧路径失效，需 removePath 后重挂）"""
        try:
            dirs = self._cache_watcher.directories()
            if dirs:
                self._cache_watcher.removePaths(dirs)
        except Exception:
            pass
        sync_folder = Config.get_sync_folder()
        paths = [str(sync_folder)]
        if sync_folder.exists():
            for root, dirs, files in os.walk(str(sync_folder)):
                for d in dirs:
                    paths.append(os.path.join(root, d))
        for p in paths:
            if os.path.exists(p):
                try:
                    self._cache_watcher.addPath(p)
                except Exception:
                    pass

    def _delayed_refresh_cache(self):
        if self._cache_refresh_timer.isActive():
            self._cache_refresh_timer.stop()
        self._cache_refresh_timer.start(500)

    def _rebuild_cache_rows(self):
        """重建缓存目录行（含空目录、非房间号干扰目录，排除 preview）"""
        for row in self._cache_rows.values():
            self._cache_rows_layout.removeWidget(row)
            row.deleteLater()
        self._cache_rows = {}
        self._cache_size_labels = {}
        self._cache_clear_buttons = {}

        sync_folder = Config.get_sync_folder()
        dirs = []
        if sync_folder.exists():
            for d in sync_folder.iterdir():
                if d.is_dir() and d.name != "preview":
                    dirs.append(d)
        # 网页上传缓存：上传中断/崩溃的残留会留在这里，允许手动清除
        web_cache = Config.get_web_cache_dir()
        if web_cache.is_dir():
            dirs.append(web_cache)
        dirs.sort(key=lambda p: p.name)

        # 丢弃已不存在目录的历史统计值
        names = {d.name for d in dirs}
        self._cache_sizes = {k: v for k, v in self._cache_sizes.items() if k in names}

        for d in dirs:
            label = I18n.tr('settings_web_cache') if d == web_cache else ''
            self._add_cache_row(d, label)

        empty = not dirs
        if self._cache_empty_label is None:
            self._cache_empty_label = QLabel(I18n.tr('settings_cache_empty'))
            dark = _is_dark(self)
            self._cache_empty_label.setStyleSheet(
                f"font-size: 12px; color: {'#a0a0a0' if dark else '#adb5bd'};"
            )
            self._cache_empty_label.setAlignment(Qt.AlignCenter)
            self._cache_rows_layout.insertWidget(0, self._cache_empty_label)
        self._cache_empty_label.setVisible(empty)

        self._refresh_watcher()
        self._start_size_scan(dirs)

    def _add_cache_row(self, path: Path, label: str = ''):
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(12)
        dark = _is_dark(self)

        # 目录名使用默认调色板文字色（与创建/加入对话框字段一致）
        name_label = QLabel(label or path.name)
        name_label.setToolTip(str(path))
        lay.addWidget(name_label)

        lay.addStretch()

        cached_size = self._cache_sizes.get(path.name)
        size_label = QLabel(self._format_size(cached_size) if cached_size is not None else "…")
        size_label.setStyleSheet(
            f"font-size: 11px; color: {'#a0a0a0' if dark else '#868e96'};"
        )
        lay.addWidget(size_label)
        self._cache_size_labels[path.name] = size_label

        clear_btn = AnimatedButton(I18n.tr('settings_clear'))
        clear_btn.setCursor(Qt.PointingHandCursor)
        clear_btn.setFixedSize(64, 30)
        clear_btn.setStyleSheet(BUTTON_STYLES['danger'])
        clear_btn.clicked.connect(lambda _, p=path: self._on_clear_dir(p))
        # 后台删除中的目录保持禁用，避免重复点击
        if path.name in self._clearing:
            clear_btn.setEnabled(False)
            clear_btn.setText(I18n.tr('settings_clearing'))
        lay.addWidget(clear_btn)
        self._cache_clear_buttons[path.name] = clear_btn

        self._cache_rows[path.name] = row
        self._cache_rows_layout.insertWidget(self._cache_rows_layout.count() - 1, row)

    def _on_clear_dir(self, path: Path):
        """清空一个缓存目录：后台删除整个目录（非仅内容），无需二次确认"""
        name = path.name
        if name in self._clearing:
            return
        self._clearing.add(name)
        btn = self._cache_clear_buttons.get(name)
        if btn is not None:
            btn.setEnabled(False)
            btn.setText(I18n.tr('settings_clearing'))
        worker = _CacheClearWorker(path, self,
                                   discard_db=path != Config.get_web_cache_dir())
        worker.cleared.connect(self._on_cleared)
        worker.finished.connect(lambda w=worker: self._forget_worker(self._clear_workers, w))
        self._clear_workers.append(worker)
        worker.start()

    def _on_cleared(self, name: str):
        """后台删除完成：刷新列表并通知主窗"""
        self._clearing.discard(name)
        self._cache_sizes.pop(name, None)
        self._rebuild_cache_rows()
        self.cache_changed.emit()

    def _start_size_scan(self, dirs):
        """后台统计各目录占用，逐目录回填；未统计过的目录显示省略号"""
        for w in self._size_workers:
            w.requestInterruption()
        self._size_workers = [w for w in self._size_workers if w.isRunning()]
        pending = [d for d in dirs if d.name not in self._cache_sizes]
        if not pending:
            return
        self._size_generation += 1
        worker = _CacheSizeWorker(pending, self._size_generation, self)
        worker.size_ready.connect(self._on_size_ready)
        worker.finished.connect(lambda w=worker: self._forget_worker(self._size_workers, w))
        self._size_workers.append(worker)
        worker.start()

    def _on_size_ready(self, generation: int, name: str, size: int):
        if generation != self._size_generation:
            return  # 过期批次（期间列表已重建）
        self._cache_sizes[name] = size
        label = self._cache_size_labels.get(name)
        if label is not None:
            label.setText(self._format_size(size))

    @staticmethod
    def _forget_worker(workers, worker):
        """线程结束后从引用列表移除（保留引用只为防止运行中被回收）"""
        try:
            workers.remove(worker)
        except ValueError:
            pass

    def closeEvent(self, event):
        """关闭前先收尾后台线程，避免线程随对话框销毁导致 Qt 崩溃"""
        for w in self._size_workers + self._clear_workers:
            try:
                w.requestInterruption()
                w.wait()
            except RuntimeError:
                pass
        super().closeEvent(event)

    def _on_manage_folders(self):
        """打开 SyncFolder 根目录（原主界面「管理缓存」逻辑）"""
        sync_folder = Config.get_sync_folder()
        if not sync_folder.exists():
            QMessageBox.warning(self, I18n.tr('manage_cache'), I18n.tr('manage_cache_not_found'))
            return
        url = QUrl.fromLocalFile(str(sync_folder))
        if not QDesktopServices.openUrl(url):
            QMessageBox.warning(self, I18n.tr('manage_cache'), I18n.tr('manage_cache_error'))

    # ---------- 缓存位置 ----------

    def _connect_storage_controller(self):
        self._update_storage_path_label()
        c = self._storage_controller
        if c is None:
            return
        c.busy_changed.connect(self._on_storage_busy)
        c.scanned.connect(self._on_storage_scanned)
        c.progress.connect(self._on_storage_progress)
        c.succeeded.connect(self._on_storage_succeeded)
        c.failed.connect(self._on_storage_failed)
        # 设置页在迁移途中被重新打开：直接恢复进度显示
        if c.is_busy():
            self._on_storage_busy(True)
            done, total = c.last_progress()
            self._on_storage_progress(done, total)

    def _update_storage_path_label(self):
        text = str(Config.get_storage_root_path_only())
        self._storage_path_label.setToolTip(text)
        fm = self._storage_path_label.fontMetrics()
        self._storage_path_label.setText(fm.elidedText(text, Qt.ElideMiddle, 210))

    def _set_storage_status(self, text: str, error: bool = False):
        self._storage_status.setText(text)
        self._storage_status.setStyleSheet(
            f"font-size: 11px; color: {'#e03131' if error else '#868e96'};")
        self._storage_status.setVisible(bool(text))
        self._storage_status_error = error

    def _on_change_storage_location(self):
        if self._storage_controller is None:
            return
        if self._storage_controller.is_busy():
            if self._storage_dialog is not None:
                self._storage_dialog.show()
                self._storage_dialog.raise_()
                self._storage_dialog.activateWindow()
            return
        if self._storage_dialog is None:
            self._storage_dialog = StorageWizardDialog(self._storage_controller, self)
            self._storage_dialog.finished.connect(self._on_storage_dialog_finished)
        self._storage_dialog.show()
        self._storage_dialog.raise_()
        self._storage_dialog.activateWindow()

    def _on_storage_dialog_finished(self, _result: int):
        dlg = self._storage_dialog
        if dlg is None:
            return
        # 迁移中关闭：保留隐藏窗口（迁移与进度都还在），设置页继续显示进度
        if self._storage_controller is not None and self._storage_controller.is_busy():
            return
        # 无数据、直接切换位置时控制器不会发成功信号，这里补一次刷新
        wizard = getattr(dlg, 'wizard', None)
        if wizard is not None and wizard._done and not wizard._migrated:
            self._update_storage_path_label()
            self._refresh_watcher()
            self._rebuild_cache_rows()
            self.storage_changed.emit()
        dlg.deleteLater()
        self._storage_dialog = None

    def _on_storage_busy(self, busy: bool):
        self._storage_progress.setVisible(busy)
        if busy:
            self._storage_progress.setRange(0, 0)  # 等待统计时的不确定进度
            self._set_storage_status(I18n.tr('settings_storage_migrating'))
        else:
            if not getattr(self, '_storage_status_error', False):
                self._set_storage_status("")
            self._update_storage_path_label()

    def _on_storage_scanned(self, total: int):
        if total <= 0:
            self._storage_progress.setRange(0, 0)
            return
        self._storage_progress.setRange(0, 1000)
        self._on_storage_progress(0, total)

    def _on_storage_progress(self, done: int, total: int):
        if total > 0:
            self._storage_progress.setRange(0, 1000)
            self._storage_progress.setValue(min(1000, int(done * 1000 / total)))
            self._set_storage_status(
                f"{I18n.tr('settings_storage_migrating')}  "
                f"{self._format_size(done)} / {self._format_size(total)}")
        else:
            self._set_storage_status(I18n.tr('settings_storage_migrating'))

    def _on_storage_succeeded(self, _root: str):
        self._storage_progress.setVisible(False)
        self._set_storage_status("")
        self._update_storage_path_label()
        self._refresh_watcher()
        self._rebuild_cache_rows()
        self.cache_changed.emit()

    def _on_storage_failed(self, code: str):
        self._storage_progress.setVisible(False)
        message = I18n.tr('storage_wizard_no_space') if code == FAIL_NO_SPACE \
            else I18n.tr('storage_wizard_migrate_failed', error=code)
        self._set_storage_status(message, error=True)

    @staticmethod
    def _format_size(size_bytes: int) -> str:
        if size_bytes == 0:
            return "0 B"
        units = ['B', 'KB', 'MB', 'GB', 'TB']
        unit_index = 0
        size = float(size_bytes)
        while size >= 1024 and unit_index < len(units) - 1:
            size /= 1024
            unit_index += 1
        if unit_index < 2:
            return f"{int(size)} {units[unit_index]}"
        return f"{size:.2f} {units[unit_index]}"
