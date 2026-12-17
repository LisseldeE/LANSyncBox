"""存储位置迁移：把同步缓存、房间库与更新缓存搬到新的根目录。
Copyright (c) 2026 Lisselde_E <Lisselde.E@outlook.com>.
Licensed under the GNU General Public License v3.0.
"""
import os
import shutil
from pathlib import Path
from typing import List, Tuple

from PySide6.QtCore import QObject, QThread, Signal

from config import Config, UserConfig
from sync.file_manager import safe_rmtree

# 跟随存储位置迁移的目录：同步缓存 / 房间库 / 更新缓存 / 网页上传缓存
MIGRATED_ENTRIES = (Config.SYNC_FOLDER_NAME, "db", "updates", "web-cache")

# failed 信号的固定代码：由界面翻译，避免后台线程依赖 I18n
FAIL_NO_SPACE = "no_space"


class StorageMigrator(QThread):
    """后台迁移线程（带字节进度）。"""

    scanned = Signal(object)           # 需要迁移的总字节数（Python int，避免 32 位溢出）
    progress = Signal(object, object)  # 已迁移 / 总数
    current = Signal(str)                   # 当前文件（相对路径）
    succeeded = Signal(bool)                # 是否真的搬了东西
    failed = Signal(str)                    # 固定代码或异常文本

    def __init__(self, old_root, new_root, parent=None):
        super().__init__(parent)
        self._old_root = Path(old_root)
        self._new_root = Path(new_root)

    # ---------------------------------------------------------------- 主流程

    def run(self):
        try:
            dirs, files, total = self._collect()
        except OSError as exc:
            self.failed.emit(str(exc))
            return

        self.scanned.emit(total)

        try:
            self._new_root.mkdir(parents=True, exist_ok=True)
            # 目标可能是外接盘：空间不足就没必要开始复制
            if total > shutil.disk_usage(str(self._new_root)).free:
                self.failed.emit(FAIL_NO_SPACE)
                return

            for rel in dirs:
                (self._new_root / rel).mkdir(parents=True, exist_ok=True)

            done = 0
            for src, rel, size in files:
                dst = self._new_root / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                self.current.emit(str(rel))
                shutil.copy2(str(src), str(dst))
                done += size
                self.progress.emit(done, total)
        except OSError as exc:
            self._rollback()
            self.failed.emit(str(exc))
            return

        # 新位置已经完整，再清旧数据；清理失败不影响切换结果
        for name in MIGRATED_ENTRIES:
            src = self._old_root / name
            try:
                if src.is_dir():
                    safe_rmtree(str(src))
                elif src.exists():
                    src.unlink()
            except OSError as exc:
                print(f"清理旧缓存失败 {src}: {exc}")

        self.succeeded.emit(bool(files or dirs))

    # ---------------------------------------------------------------- 内部

    def _collect(self) -> Tuple[List[Path], List[Tuple[Path, Path, int]], int]:
        """收集目录、文件与总字节数（相对旧根目录的路径）。"""
        dirs: List[Path] = []
        files: List[Tuple[Path, Path, int]] = []
        total = 0

        for name in MIGRATED_ENTRIES:
            base = self._old_root / name
            if base.is_dir():
                for root, _dirnames, filenames in os.walk(str(base)):
                    rel_root = Path(root).relative_to(self._old_root)
                    dirs.append(rel_root)
                    for filename in filenames:
                        src = Path(root) / filename
                        try:
                            size = src.stat().st_size
                        except OSError:
                            size = 0
                        files.append((src, rel_root / filename, size))
                        total += size
            elif base.is_file():
                try:
                    size = base.stat().st_size
                except OSError:
                    size = 0
                files.append((base, Path(name), size))
                total += size

        return dirs, files, total

    def _rollback(self):
        """复制阶段失败：清掉新目录里本次写入的条目，旧数据原样保留。"""
        for name in MIGRATED_ENTRIES:
            target = self._new_root / name
            try:
                if target.is_dir():
                    safe_rmtree(str(target))
                elif target.exists():
                    target.unlink()
            except OSError:
                pass
        # 目标根目录若已空，一并移除，不给用户留下半成品空壳
        try:
            self._new_root.rmdir()
        except OSError:
            pass


class StorageMigrationController(QObject):
    """跨界面共享的迁移控制器。

    迁移线程归控制器所有，而不是某个对话框：用户在设置里关闭位置窗口后，
    迁移继续执行；设置页通过本控制器的信号显示进度，成功后再落配置。
    """

    started = Signal()
    scanned = Signal(object)           # 需要迁移的总字节数
    progress = Signal(object, object)  # 已迁移 / 总数
    current = Signal(str)              # 当前文件相对路径
    succeeded = Signal(str)            # 迁移完成后的存储根（空串=默认位置）
    failed = Signal(str)               # 固定代码或异常文本
    busy_changed = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._migrator = None
        self._commit_root = ""
        self._last_done = 0
        self._last_total = 0
        self._last_error = ""

    # ---------------------------------------------------------------- 状态

    def is_busy(self) -> bool:
        return self._migrator is not None and self._migrator.isRunning()

    def last_progress(self):
        return self._last_done, self._last_total

    def last_error(self) -> str:
        return self._last_error

    # ---------------------------------------------------------------- 启动

    def start(self, old_root, new_root, commit_root: str) -> bool:
        """启动一次迁移；已有迁移在跑时拒绝。commit_root 为空表示默认位置。"""
        if self.is_busy():
            return False
        self._commit_root = str(commit_root or "")
        self._last_done = 0
        self._last_total = 0
        self._last_error = ""

        migrator = StorageMigrator(old_root, new_root, self)
        migrator.scanned.connect(self._on_scanned)
        migrator.progress.connect(self._on_progress)
        migrator.current.connect(self.current)
        migrator.succeeded.connect(self._on_succeeded)
        migrator.failed.connect(self._on_failed)
        self._migrator = migrator
        self.busy_changed.emit(True)
        self.started.emit()
        migrator.start()
        return True

    # ---------------------------------------------------------------- 线程事件

    def _on_scanned(self, total: int):
        if not self.is_busy():
            return
        self._last_total = int(total or 0)
        self.scanned.emit(self._last_total)

    def _on_progress(self, done: int, total: int):
        if not self.is_busy():
            return
        self._last_done, self._last_total = int(done), int(total)
        self.progress.emit(self._last_done, self._last_total)

    def _cleanup_thread(self):
        migrator = self._migrator
        self._migrator = None
        if migrator is not None:
            try:
                migrator.wait()
            except RuntimeError:
                pass
            migrator.deleteLater()
        self.busy_changed.emit(False)

    def _on_succeeded(self, _moved: bool):
        try:
            UserConfig.complete_storage_wizard(self._commit_root)
            # 先把目录建出来，后续缓存监听与统计直接落在新位置
            Config.get_sync_folder()
            Config.get_updates_dir()
        except OSError as exc:
            self._cleanup_thread()
            self._last_error = str(exc)
            self.failed.emit(str(exc))
            return
        # 配置落盘后再结束忙碌状态，设置页刷新时读到的已是新位置
        self._cleanup_thread()
        self.succeeded.emit(self._commit_root)

    def _on_failed(self, code: str):
        self._cleanup_thread()
        self._last_error = code
        self.failed.emit(code)
