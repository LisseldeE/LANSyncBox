"""存储位置向导（首次启动主界面首屏 / 设置页弹窗）。
Copyright (c) 2026 Lisselde_E <Lisselde.E@outlook.com>.
Licensed under the GNU General Public License v3.0.
"""
from pathlib import Path

from PySide6.QtCore import (Qt, Signal, QRectF, QPointF, QEasingCurve,
                            QVariantAnimation)
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPalette, QPen
from PySide6.QtWidgets import (
    QApplication, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
    QProgressBar, QStackedWidget, QVBoxLayout, QWidget
)

from config import Config, UserConfig
from i18n import I18n
from ui.widgets import AnimatedButton, BUTTON_STYLES
from utils.storage_migration import (
    FAIL_NO_SPACE, StorageMigrationController,
)

TARGET_FOLDER_NAME = "LANSyncBox_Files"


def _is_dark() -> bool:
    bg = QApplication.palette().color(QPalette.Window)
    return (bg.red() * 0.299 + bg.green() * 0.587 + bg.blue() * 0.114) < 128


def _format_size(size: int) -> str:
    value = float(size)
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if value < 1024 or unit == 'TB':
            return f"{value:.0f} {unit}" if unit == 'B' else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


class _FolderGlyph(QWidget):
    """顶部文件夹线稿，填补首屏留白并点明「缓存目录」主题。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(60, 60)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        accent = QColor("#339af0")
        fill = QColor(accent)
        fill.setAlpha(46 if _is_dark() else 28)
        pen = QPen(accent, 2.4)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(fill)
        # 标签页与主体拼成单一轮廓：分两次画会让标签页下缘透过半透明主体
        # 填充露出半截圆角，看起来像叠了两个方块
        # 标签页左缘取主体左上圆角的终点 (15,21)，两段切线同为竖直，
        # 交点处不会因为圆弧与直线错位而外凸
        path = QPainterPath()
        path.moveTo(15.0, 21.0)
        path.lineTo(15.0, 18.0)
        path.quadTo(15.0, 14.0, 19.0, 14.0)
        path.lineTo(30.0, 14.0)
        path.quadTo(34.0, 14.0, 34.0, 18.0)
        path.lineTo(34.0, 21.0)
        path.lineTo(45.0, 21.0)
        path.quadTo(51.0, 21.0, 51.0, 27.0)
        path.lineTo(51.0, 43.0)
        path.quadTo(51.0, 49.0, 45.0, 49.0)
        path.lineTo(15.0, 49.0)
        path.quadTo(9.0, 49.0, 9.0, 43.0)
        path.lineTo(9.0, 27.0)
        path.quadTo(9.0, 21.0, 15.0, 21.0)
        path.closeSubpath()
        p.drawPath(path)
        # 标签页底部的横线（主体上边穿过标签页的一段，起止与轮廓圆角相接）
        p.drawLine(QPointF(15.0, 21.0), QPointF(34.0, 21.0))
        p.setPen(QPen(accent, 2.0, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(18, 33), QPointF(42, 33))
        p.drawLine(QPointF(18, 39), QPointF(35, 39))
        p.end()


class _ModeSwitch(QWidget):
    """两档分段胶囊：默认 / 自定义（与投递模式胶囊同款观感）。"""

    changed = Signal(int)

    _MARGIN = 3
    _HEIGHT = 30

    def __init__(self, labels, parent=None):
        super().__init__(parent)
        self.setFixedHeight(self._HEIGHT)
        self.setCursor(Qt.PointingHandCursor)
        self._labels = tuple(labels)
        self._index = 0
        self._pos = 0.0
        self._anim = None

    def index(self) -> int:
        return self._index

    def set_index(self, index: int):
        index = max(0, min(index, len(self._labels) - 1))
        if index == self._index:
            return
        self._index = index
        if self._anim is not None:
            self._anim.stop()
            self._anim.deleteLater()
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(200)
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(float(index))
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(lambda v: self._set_pos(float(v)))
        self._anim.finished.connect(self._on_anim_finished)
        self._anim.start()
        self.changed.emit(index)

    def _set_pos(self, value: float):
        self._pos = value
        self.update()

    def _on_anim_finished(self):
        self._anim = None

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            side = self._side_at(event.position().x())
            if side >= 0:
                self.set_index(side)
        super().mousePressEvent(event)

    def _side_at(self, x: float) -> int:
        if x < 0:
            return -1
        n = len(self._labels)
        return min(int(x / (self.width() / float(n))), n - 1)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        dark = _is_dark()
        w, h = self.width(), self.height()
        n = len(self._labels)
        r = h / 2.0
        m = self._MARGIN

        # 轨道
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(15, 23, 42, 24) if not dark else QColor(255, 255, 255, 26))
        painter.drawRoundedRect(QRectF(0, 0, w, h), r, r)

        # 焦点气泡
        seg_w = w / float(n)
        bubble = QRectF(m + self._pos * seg_w, m, seg_w - 2 * m, h - 2 * m)
        radius = (h - 2 * m) / 2.0
        if not dark:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(15, 23, 42, 22))
            painter.drawRoundedRect(
                QRectF(bubble.x(), bubble.y() + 1, bubble.width(), bubble.height()),
                radius, radius)
            painter.setPen(QColor(15, 23, 42, 18))
        painter.setBrush(QColor("#ffffff") if not dark else QColor("#eceef2"))
        painter.drawRoundedRect(bubble, radius, radius)

        # 文字
        font = QFont(self.font())
        font.setPointSize(10)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        for i, label in enumerate(self._labels):
            painter.setPen(QColor("#1f2328") if i == self._index
                           else QColor("#6b7280" if not dark else "#a0a0a0"))
            painter.drawText(QRectF(i * seg_w, 0, seg_w, h),
                             Qt.AlignHCenter | Qt.AlignVCenter, label)
        painter.end()


class StorageWizard(QWidget):
    """存储位置页：首次启动盖在主界面上；设置页则放进弹窗里复用。

    首次启动与主界面同属一个窗口，不存在「关闭向导」的独立入口；
    设置页弹窗关闭不会中断迁移（迁移归共享控制器所有）。
    """

    completed = Signal(str)  # 选择完成（空串=默认位置）

    def __init__(self, parent=None, controller=None):
        super().__init__(parent)
        self._controller = controller or StorageMigrationController(self)
        self._done = False
        self._migrated = False  # 本次是否真正走了控制器迁移（用于设置页刷新）
        self._picked_parent = None  # 自定义档选中的父目录（切换档位时保留）
        self._target_valid = False  # 所选目录是否已实测可写
        self.setAutoFillBackground(True)  # 不透明，盖住下方主界面
        self._build_ui()
        self._connect_controller()
        self._configure_initial_mode()

    def _connect_controller(self):
        c = self._controller
        c.scanned.connect(self._on_scanned)
        c.progress.connect(self._on_progress)
        c.current.connect(self._on_current)
        c.succeeded.connect(self._on_migration_succeeded)
        c.failed.connect(self._on_migrate_failed)

    def _configure_initial_mode(self):
        """设置页打开时按当前配置预选档位；首次启动则保持默认档。"""
        current = UserConfig.get_storage_root()
        if not current:
            return
        path = Path(current)
        # 配置可能来自其它系统（如 Windows 盘符路径被搬到 Linux/macOS）：
        # 非本机绝对路径视为无效，保持默认档，避免拼出相对路径目录
        if not path.is_absolute():
            return
        self._picked_parent = path.parent
        if self._mode.index() == 1:
            self._on_mode_changed(1)
        else:
            self._mode.set_index(1)

    def is_busy(self) -> bool:
        """迁移是否仍在运行（主窗口据此拦截关闭）。"""
        return self._controller.is_busy()

    # ---------------------------------------------------------------- 界面

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._stack = QStackedWidget(self)
        layout.addWidget(self._stack)
        self._choice_page = self._build_choice_page()
        self._migrate_page = self._build_migrate_page()
        self._stack.addWidget(self._choice_page)
        self._stack.addWidget(self._migrate_page)

    def _build_choice_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(30, 24, 30, 24)
        lay.setSpacing(0)

        lay.addStretch(2)
        glyph = _FolderGlyph()
        lay.addWidget(glyph, 0, Qt.AlignHCenter)
        lay.addSpacing(14)

        title = QLabel(I18n.tr('storage_wizard_title'))
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size: 20px; font-weight: bold;")
        lay.addWidget(title)
        lay.addSpacing(6)

        subtitle = QLabel(I18n.tr('storage_wizard_subtitle'))
        subtitle.setAlignment(Qt.AlignCenter)
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet("font-size: 12px; color: #868e96;")
        lay.addWidget(subtitle)
        lay.addSpacing(24)

        self._mode = _ModeSwitch((
            I18n.tr('storage_wizard_default'),
            I18n.tr('storage_wizard_custom'),
        ))
        self._mode.changed.connect(self._on_mode_changed)
        lay.addWidget(self._mode)
        lay.addSpacing(10)

        self._hint = QLabel(self._default_hint_text())
        self._hint.setWordWrap(True)
        self._hint.setFixedHeight(32)  # 固定两行高度，切换档位时文字变化不改变布局
        self._hint.setStyleSheet("font-size: 11px; color: #868e96;")
        lay.addWidget(self._hint)
        lay.addSpacing(8)

        # 路径行始终占位：默认档显示当前路径，自定义档变成可选路径，
        # 高度不变，切换时整块内容不会跳动
        self._custom_holder = QWidget()
        self._custom_holder.setFixedHeight(32)
        holder_lay = QVBoxLayout(self._custom_holder)
        holder_lay.setContentsMargins(0, 0, 0, 0)
        self._custom_row = QWidget()
        row = QHBoxLayout(self._custom_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self._path_edit = QLineEdit()
        self._path_edit.setReadOnly(True)
        self._path_edit.setFocusPolicy(Qt.NoFocus)  # 只作展示/选择结果，不抢焦点
        self._path_edit.setText(str(Config.get_real_appdata()))
        self._path_edit.setToolTip(str(Config.get_real_appdata()))
        self._path_edit.setCursorPosition(0)
        self._path_edit.setPlaceholderText(I18n.tr('storage_wizard_pick_title'))
        self._path_edit.setFixedHeight(32)
        # 底部一条细线，不用输入框方框
        self._path_edit.setStyleSheet("""
            QLineEdit {
                border: none;
                border-bottom: 1px solid rgba(127, 127, 127, 120);
                border-radius: 0;
                padding: 4px 2px;
                background: transparent;
            }
        """)
        self._browse_btn = AnimatedButton(I18n.tr('storage_wizard_browse'))
        self._browse_btn.setFixedSize(84, 32)
        self._browse_btn.setStyleSheet(BUTTON_STYLES['secondary'])
        self._browse_btn.clicked.connect(self._browse)
        self._browse_btn.setVisible(False)
        row.addWidget(self._path_edit, 1)
        row.addWidget(self._browse_btn)
        holder_lay.addWidget(self._custom_row)
        lay.addWidget(self._custom_holder)

        lay.addSpacing(6)
        # 说明与错误共用同一高度槽位：出错时替换说明文字，不推挤下方元素
        footer = QWidget()
        footer.setFixedHeight(34)
        footer_lay = QVBoxLayout(footer)
        footer_lay.setContentsMargins(0, 0, 0, 0)
        footer_lay.setSpacing(0)
        self._note = QLabel(I18n.tr('storage_wizard_note_default'))
        self._note.setAlignment(Qt.AlignCenter)
        self._note.setStyleSheet("font-size: 11px; color: #adb5bd;")
        self._error = QLabel()
        self._error.setWordWrap(True)
        self._error.setAlignment(Qt.AlignCenter)
        self._error.setStyleSheet("font-size: 11px; color: #e03131;")
        self._error.setVisible(False)
        footer_lay.addWidget(self._note)
        footer_lay.addWidget(self._error)
        lay.addWidget(footer)

        lay.addStretch(3)
        self._primary = AnimatedButton(I18n.tr('storage_wizard_continue'))
        self._primary.setFixedHeight(36)
        self._primary.setStyleSheet(BUTTON_STYLES['primary'])
        self._primary.clicked.connect(self._on_continue)
        lay.addWidget(self._primary)
        self._update_primary_state()
        return page

    def _update_primary_state(self):
        """自定义档未选目录或所选目录不可写时继续按钮置灰。"""
        self._primary.setEnabled(
            self._mode.index() == 0
            or (self._picked_parent is not None and self._target_valid))

    def _build_migrate_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(30, 34, 30, 26)
        lay.setSpacing(0)

        self._migrate_title = QLabel(I18n.tr('storage_wizard_migrating'))
        self._migrate_title.setAlignment(Qt.AlignCenter)
        self._migrate_title.setStyleSheet("font-size: 18px; font-weight: bold;")
        lay.addWidget(self._migrate_title)
        lay.addSpacing(8)

        hint = QLabel(I18n.tr('storage_wizard_keep_open'))
        hint.setAlignment(Qt.AlignCenter)
        hint.setWordWrap(True)
        hint.setStyleSheet("font-size: 12px; color: #868e96;")
        lay.addWidget(hint)
        lay.addSpacing(26)

        self._progress = QProgressBar()
        self._progress.setRange(0, 1000)
        self._progress.setValue(0)
        self._progress.setTextVisible(False)
        self._progress.setFixedHeight(8)
        self._progress.setStyleSheet("""
            QProgressBar {
                border: none;
                border-radius: 4px;
                background-color: rgba(127, 127, 127, 55);
            }
            QProgressBar::chunk {
                border-radius: 4px;
                background-color: #339af0;
            }
        """)
        lay.addWidget(self._progress)
        lay.addSpacing(10)

        self._detail = QLabel("")
        self._detail.setAlignment(Qt.AlignCenter)
        self._detail.setStyleSheet("font-size: 11px; color: #868e96;")
        lay.addWidget(self._detail)

        self._file_label = QLabel("")
        self._file_label.setAlignment(Qt.AlignCenter)
        self._file_label.setStyleSheet("font-size: 11px; color: #868e96;")
        lay.addWidget(self._file_label)
        lay.addSpacing(8)
        self._migrate_error = QLabel()
        self._migrate_error.setWordWrap(True)
        self._migrate_error.setAlignment(Qt.AlignCenter)
        self._migrate_error.setStyleSheet("font-size: 11px; color: #e03131;")
        self._migrate_error.setVisible(False)
        lay.addWidget(self._migrate_error)

        lay.addStretch()
        self._back = AnimatedButton(I18n.tr('storage_wizard_back'))
        self._back.setFixedHeight(36)
        self._back.setStyleSheet(BUTTON_STYLES['secondary'])
        self._back.clicked.connect(self._back_to_choice)
        self._back.setVisible(False)
        lay.addWidget(self._back)
        return page

    # ---------------------------------------------------------------- 交互

    def _on_mode_changed(self, index: int):
        custom = index == 1
        self._browse_btn.setVisible(custom)
        text = self._custom_display() if custom else str(Config.get_real_appdata())
        self._path_edit.setText(text)
        self._path_edit.setToolTip(text)
        # 自定义时把光标放到末尾，让追加的 LANSyncBox_Files 始终可见
        self._path_edit.setCursorPosition(len(text) if custom else 0)
        self._hint.setText(I18n.tr('storage_wizard_custom_hint') if custom
                           else self._default_hint_text())
        self._note.setText(I18n.tr(
            'storage_wizard_note_custom' if custom
            else ('storage_wizard_note_default_back' if UserConfig.get_storage_root()
                  else 'storage_wizard_note_default')))
        self._error.setVisible(False)
        self._note.setVisible(True)
        if custom and self._picked_parent is not None:
            self._apply_target_validation(self._target_path())
        else:
            self._target_valid = False
        self._update_primary_state()

    def _custom_display(self) -> str:
        """自定义档显示的完整目标路径（所选目录 + LANSyncBox_Files）。"""
        if self._picked_parent is None:
            return ""
        return str(self._picked_parent / TARGET_FOLDER_NAME)

    def _default_hint_text(self) -> str:
        if UserConfig.get_storage_root():
            return I18n.tr('storage_wizard_default_hint_back')
        return I18n.tr('storage_wizard_default_hint')

    def _browse(self):
        start = str(self._picked_parent) if self._picked_parent else str(Path.home())
        picked = QFileDialog.getExistingDirectory(
            self, I18n.tr('storage_wizard_pick_title'), start)
        if picked:
            self._picked_parent = Path(picked)
            text = self._custom_display()
            self._path_edit.setText(text)
            self._path_edit.setToolTip(text)
            self._path_edit.setCursorPosition(len(text))
            # 选完立即实测：只读/无权写入当场拦下，不等点继续
            self._apply_target_validation(self._target_path())
            self._update_primary_state()

    def _apply_target_validation(self, target: Path):
        """校验目标并同步按钮/提示状态；错误时继续按钮置灰。"""
        message = self._validate_target(target) if target is not None else \
            I18n.tr('storage_wizard_pick_title')
        self._target_valid = not message
        if message:
            self._show_error(message)
        else:
            self._error.setVisible(False)
            self._note.setVisible(True)

    def _target_path(self):
        if self._picked_parent is None:
            return None
        return self._picked_parent / TARGET_FOLDER_NAME

    def _validate_target(self, target: Path) -> str:
        """返回错误文案；空串表示可用。"""
        default_root = Config.get_real_appdata()
        source_root = Config.get_storage_root_path_only()
        try:
            target_real = target.resolve()
            source_real = source_root.resolve()
            default_real = default_root.resolve()
        except OSError:
            target_real, source_real, default_real = target, source_root, default_root

        same_as_current = target_real == source_real
        if not same_as_current:
            # 目标不能落在当前缓存目录内部，否则迁移会把新目录一起搬走
            if source_real in target_real.parents:
                return I18n.tr('storage_wizard_target_inside_current')
            if target_real == default_real or default_real in target_real.parents:
                return I18n.tr('storage_wizard_target_inside')

        if target.exists():
            if not target.is_dir():
                return I18n.tr('storage_wizard_target_invalid')
            if not same_as_current:
                try:
                    if any(target.iterdir()):
                        return I18n.tr('storage_wizard_target_not_empty')
                except OSError:
                    return I18n.tr('storage_wizard_target_invalid')

        # 实测可写：只创建目录与一个探针文件，随后删除
        try:
            target.mkdir(parents=True, exist_ok=True)
            probe = target / ".write_test"
            probe.write_bytes(b"")
            probe.unlink()
        except OSError:
            return I18n.tr('storage_wizard_target_readonly')
        return ""

    def _has_old_data(self, root: Path) -> bool:
        """root 下是否有需要迁移的真实数据：空目录与同步提示文件不算。"""
        try:
            for name in ('db', 'updates', 'web-cache'):
                folder = root / name
                if folder.is_dir() and any(folder.iterdir()):
                    return True
            sync = root / Config.SYNC_FOLDER_NAME
            if sync.is_dir():
                for entry in sync.iterdir():
                    if not Config.is_sync_notice(entry.name):
                        return True
        except OSError:
            return True
        return False

    def _same_path(self, first: Path, second: Path) -> bool:
        try:
            return first.resolve() == second.resolve()
        except OSError:
            return first == second

    def _on_continue(self):
        self._error.setVisible(False)
        self._note.setVisible(True)
        source = Config.get_storage_root_path_only()

        if self._mode.index() == 0:
            target = Config.get_real_appdata()
            commit_root = ""
        else:
            target = self._target_path()
            if target is None:
                self._show_error(I18n.tr('storage_wizard_pick_title'))
                return
            message = self._validate_target(target)
            if message:
                self._target_valid = False
                self._show_error(message)
                self._update_primary_state()
                return
            self._target_valid = True
            commit_root = str(target)

        if self._same_path(source, target):
            self._finish(commit_root)
            return

        if self._has_old_data(source):
            self._start_migration(source, target, commit_root)
        else:
            self._finish(commit_root)

    def _show_error(self, message: str):
        self._error.setText(message)
        self._error.setVisible(True)
        self._note.setVisible(False)

    # ---------------------------------------------------------------- 迁移

    def _start_migration(self, source: Path, target: Path, commit_root: str):
        self._migrate_title.setText(I18n.tr('storage_wizard_scanning'))
        self._progress.setRange(0, 1000)
        self._progress.setValue(0)
        self._detail.setText("")
        self._file_label.setText("")
        self._migrate_error.setVisible(False)
        self._back.setVisible(False)
        self._stack.setCurrentWidget(self._migrate_page)

        if not self._controller.start(source, target, commit_root):
            self._migrate_error.setText(I18n.tr('storage_wizard_migrate_busy'))
            self._migrate_error.setVisible(True)
            self._back.setVisible(True)
        else:
            self._migrated = True

    def _on_scanned(self, total: int):
        self._migrate_title.setText(I18n.tr('storage_wizard_migrating'))
        if total <= 0:
            self._progress.setRange(0, 1)
            self._progress.setValue(1)
        else:
            self._detail.setText(I18n.tr(
                'storage_wizard_progress',
                done=_format_size(0), total=_format_size(total)))

    def _on_progress(self, done: int, total: int):
        if total > 0:
            self._progress.setValue(min(1000, int(done * 1000 / total)))
        self._detail.setText(I18n.tr(
            'storage_wizard_progress',
            done=_format_size(done), total=_format_size(total)))

    def _on_current(self, relative: str):
        # 只显示文件名，避免长路径把窗口撑变形
        name = Path(relative).name
        self._file_label.setToolTip(relative)
        self._file_label.setText(name)

    def _on_migrate_failed(self, code: str):
        self._migrate_title.setText(I18n.tr('storage_wizard_migrating'))
        message = I18n.tr('storage_wizard_no_space') if code == FAIL_NO_SPACE \
            else I18n.tr('storage_wizard_migrate_failed', error=code)
        self._migrate_error.setText(message)
        self._migrate_error.setVisible(True)
        self._back.setVisible(True)

    def _back_to_choice(self):
        if self._controller.is_busy():
            return
        self._stack.setCurrentWidget(self._choice_page)

    def _on_migration_succeeded(self, root: str):
        """控制器已完成迁移与配置落盘，这里只负责通知外层。"""
        if self._done:
            return
        self._done = True
        self.completed.emit(root)

    def _finish(self, root: str):
        if self._done:
            return
        self._done = True
        UserConfig.complete_storage_wizard(root)
        # 先把目录建出来，主窗口的缓存监听与统计直接落在新位置
        Config.get_sync_folder()
        Config.get_updates_dir()
        self.completed.emit(root)


class StorageWizardDialog(QDialog):
    """设置页弹出的「缓存位置」窗口。

    迁移由共享控制器执行，因此迁移中关闭本窗口不会中断迁移；
    设置页继续显示进度，完成后自动落配置并刷新。
    """

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.setWindowTitle(I18n.tr('settings_storage_location'))
        self.setWindowFlags(Qt.Dialog | Qt.WindowCloseButtonHint)
        self.resize(400, 520)
        self.setMinimumSize(400, 500)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.wizard = StorageWizard(self, controller=controller)
        self.wizard.completed.connect(self.accept)
        lay.addWidget(self.wizard)
