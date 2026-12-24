"""
LANSyncBox 配置文件
Copyright (c) 2026 Lisselde_E <Lisselde.E@outlook.com>.
Licensed under the GNU General Public License v3.0.
"""
import os
import sys
import json
from pathlib import Path

def _detect_platform() -> str:
    """运行时识别当前系统平台：'w' Windows / 'l' Linux / 'm' macOS。"""
    if sys.platform.startswith("win"):
        return "w"
    if sys.platform.startswith("linux"):
        return "l"
    if sys.platform == "darwin":
        return "m"
    return "w"

# 平台码与序列号字母映射：w→W / l→L / m→M（序列号中的平台字母据此自动填充）
_PLATFORM = _detect_platform()
_PLATFORM_LETTER = {"w": "W", "l": "L", "m": "M"}.get(_PLATFORM, "W")


def _detect_system_language() -> str:
    """按系统语言返回界面语言代码（仅支持 zh_CN / en_US，其余语言回退英文）"""
    import locale
    name = ""
    try:
        name = locale.getlocale()[0] or ""
    except (ValueError, TypeError):
        pass
    if not name:
        try:
            name = locale.getdefaultlocale()[0] or ""
        except (ValueError, TypeError):
            name = ""
    if not name:
        name = os.environ.get("LANG", "")
    lowered = name.lower()
    if lowered.startswith("zh") or "chinese" in lowered:
        return "zh_CN"
    return "en_US"


class Config:
    """应用配置"""

    # 应用信息
    APP_NAME = "LANSyncBox"
    APP_VERSION = "R1.2.8.0"
    # 同步逻辑版本号：权限策略快照（PERM_POLICY）加入后必须双端一致，故提升
    SYNC_LOGIC_VERSION = "26.11C3"
    # 序列号：P(历史沿用前缀) + 构建年月 YYMM(发布时手改) + . + 平台字母(自动识别) + H(GitHub 发布源固定)
    APP_SERIAL_DATE = "2612"
    APP_SERIAL = f"P{APP_SERIAL_DATE}.{_PLATFORM_LETTER}H"
    APP_SERIAL_FULL = ".".join(x for x in (APP_NAME, APP_VERSION, APP_SERIAL) if x)
    APP_VERSION_SERIAL = ".".join(x for x in (APP_VERSION, APP_SERIAL) if x)
    APP_AUTHOR = "Lisselde_E"
    APP_AUMID = "Lisselde_E.LANSyncBox.App.1"
    APP_AUTHOR_LINK = "https://lisseldee.github.io"  # 作者主页链接
    PLATFORM = _PLATFORM

    IS_WINDOWS = PLATFORM == 'w'
    IS_LINUX = PLATFORM == 'l'
    IS_MACOS = PLATFORM == 'm'

    # 功能开关
    # 检查更新按钮：True=显示（开源直装版），False=隐藏（微软商店版本）
    ENABLE_CHECK_UPDATE = True

    # 仓库信息
    GITHUB_REPO = "LisseldeE/LANSyncBox"
    GITEE_REPO = "Lisselde_E/LANSyncBox"

    # 更新清单托管于官网纯文本文件（版本号/哈希/下载地址/更新日志；
    # GitHub Pages 在部分网络下不可达）。文件名保持不变，旧客户端仍按此路径拉取。
    UPDATE_URL = "https://lansyncbox.com/version/lansyncboxpro"
    # 用户协议与隐私政策（官网托管页面）
    TERMS_URL = "https://lansyncbox.com/terms"
    PRIVACY_URL = "https://lansyncbox.com/privacy"
    # 在线文档：加入房间遇到问题时的排查入口
    DOCS_TROUBLE_URL = "https://docs.lansyncbox.com/#trouble"
    # 条款版本号：协议内容有实质变更时同步修改（客户端据此判断是否需要重新确认）
    TERMS_VERSION = "2026-11-10"
    PRIVACY_VERSION = "2026-12-04"
    ANNOUNCEMENT_URL = "https://lansyncbox.com/announcement/v1"
    # 节日日期表：按年份每年一个文件（内容由官网维护，客户端只读）
    FESTIVAL_URL = "https://lansyncbox.com/festival/{year}"
    # 下载落地页（按语言区分，保持不变）
    GITHUB_RELEASES = f"https://github.com/{GITHUB_REPO}/releases"
    GITEE_RELEASES = f"https://gitee.com/{GITEE_REPO}/releases"
    # 官网下载区（检查更新跳转目标），按语言区分
    DOWNLOAD_WIZARD_URL_ZH = "https://lansyncbox.com/#download"
    DOWNLOAD_WIZARD_URL_EN = "https://lansyncbox.com/?lang=en#download"

    @staticmethod
    def get_download_wizard_url(language: str) -> str:
        """按语言返回官网下载区 URL（中文版，其他英文版）。

        调用方传入 I18n.get_language()（'zh_CN'/'en' 等）；config 不依赖 I18n，避免循环导入。
        """
        if str(language).lower() in ('zh_cn', 'zh', 'zh-cn', '中文', '简体中文'):
            return Config.DOWNLOAD_WIZARD_URL_ZH
        return Config.DOWNLOAD_WIZARD_URL_EN

    # 默认同步文件夹
    SYNC_FOLDER_NAME = "SyncFolder"

    # 同步根目录内的本地提示文件：只在本机存在，不参与同步
    SYNC_NOTICE_NAME = "请勿直接操作此目录.txt"
    SYNC_NOTICE_TEXT = (
        "LANSyncBox 同步目录使用提示\n"
        "================================\n\n"
        "为保证多台设备之间的文件同步准确，避免文件丢失、重复或版本错乱，\n"
        "请勿直接在本目录（含下方各房间目录）中新建、修改、删除、重命名或移动文件。\n\n"
        "请打开 LANSyncBox，在软件内的文件列表中完成全部文件操作：\n"
        "  · 在软件内重命名或移动，会被识别为同一文件的路径变更，不会重复传输；\n"
        "  · 在本目录中直接操作，可能被识别为「新增 + 删除」，造成重复文件或额外传输。\n\n"
        "本提示文件只存在于当前设备，不会同步给其他设备；\n"
        "如果它被删除，下次启动时会自动补建。\n\n"
        "--------------------------------\n"
        "Important\n"
        "To keep files consistent across devices, please do not create, edit,\n"
        "delete, rename or move files in this folder directly. Use LANSyncBox\n"
        "instead. This notice is local only and is never synchronized; it is\n"
        "recreated automatically on the next start if removed.\n"
    )
    
    # 房间号配置
    ROOM_CODE_LENGTH = 6
    ROOM_CODE_MIN = 100000
    ROOM_CODE_MAX = 999999
    
    # 网络配置
    DEFAULT_PORT = 9527
    BUFFER_SIZE = 65536  # 64KB
    MAX_FILE_SIZE = 1024 * 1024 * 1024  # 1GB
    
    # 同步配置
    SYNC_INTERVAL = 1.0  # 秒
    MAX_RETRY_COUNT = 3
    RETRY_DELAY = 2.0  # 秒
    
    # 文件操作配置
    MAX_FILE_NAME_LENGTH = 255
    FORBIDDEN_CHARS = ['<', '>', ':', '"', '|', '?', '*']
    
    # UI配置
    WINDOW_MIN_WIDTH = 900
    WINDOW_MIN_HEIGHT = 600
    FILE_LIST_ROW_HEIGHT = 30
    
    @staticmethod
    def get_app_dir() -> Path:
        """获取应用程序所在目录"""
        # 判断是否在打包环境中运行
        if getattr(sys, 'frozen', False):
            # 打包后：使用exe所在目录
            return Path(sys.executable).parent
        else:
            # 开发环境：使用脚本所在目录
            return Path(__file__).parent

    @staticmethod
    def get_real_appdata() -> Path:
        """获取用户数据存储路径

        各平台统一使用用户主目录下的 LANSyncBox 文件夹：
        - Windows: ~/LANSyncBox（避开 MSIX 虚拟化重定向）
        - Linux:   ~/LANSyncBox（与 Windows 保持一致，便于跨平台共用同步逻辑）
        - macOS:   ~/LANSyncBox（暂未单独实现，沿用统一路径）

        Returns:
            Path: 用户主目录下的 LANSyncBox 文件夹
        """
        override = os.environ.get('LANSYNCBOX_DATA_DIR')
        if override:
            return Path(override)
        return Path.home() / 'LANSyncBox'

    @staticmethod
    def get_data_dir() -> Path:
        """获取用户数据目录（用户主目录\\LANSyncBox），用于存放用户配置

        注意：使用用户主目录下的独立文件夹（避开MSIX虚拟化），确保外部程序也能访问。
        """
        appdata = Config.get_real_appdata()
        data_dir = appdata  # 已经是用户主目录下的LANSyncBox文件夹
        data_dir.mkdir(parents=True, exist_ok=True)
        return data_dir

    @staticmethod
    def get_data_dir_path_only() -> Path:
        """获取用户数据目录路径（不创建文件夹）

        用于UI显示预期路径，避免触发文件系统操作导致窗口闪烁。

        注意：使用用户主目录下的独立文件夹（避开MSIX虚拟化），确保外部程序也能访问。
        """
        return Config.get_real_appdata()  # 已经是用户主目录下的LANSyncBox文件夹

    @staticmethod
    def get_storage_root_path_only() -> Path:
        """同步缓存根目录（不创建文件夹）。

        用户选择自定义位置时为 <所选目录>/LANSyncBox_Files；未选择或当前
        版本不提供配置向导（微软商店版）时，沿用用户主目录下的 LANSyncBox。
        """
        if Config.ENABLE_CHECK_UPDATE:
            custom = UserConfig.get_storage_root()
            if custom:
                path = Path(custom)
                if path.is_absolute():
                    return path
        return Config.get_real_appdata()

    @staticmethod
    def get_storage_root() -> Path:
        """同步缓存根目录（确保存在）。

        自定义位置由向导在用户选择时实测可写后才写入配置，这里不再回退到
        默认位置：位置失效时宁可让调用方报错，也不能把数据悄悄写回旧目录。
        """
        root = Config.get_storage_root_path_only()
        root.mkdir(parents=True, exist_ok=True)
        return root

    @staticmethod
    def get_updates_dir() -> Path:
        """更新缓存目录（缓存根目录/updates）：存放下载的安装包与续传临时文件。

        测试可用 LANSYNCBOX_UPDATES_DIR 环境变量隔离，避免污染真实缓存。
        """
        override = os.environ.get('LANSYNCBOX_UPDATES_DIR')
        directory = Path(override) if override else Config.get_storage_root() / 'updates'
        directory.mkdir(parents=True, exist_ok=True)
        return directory

    @staticmethod
    def get_web_cache_dir() -> Path:
        """网页上传临时缓存目录（缓存根目录/web-cache）。

        上传中的文件先落在这里，收完再移入房间目录；进程崩溃或连接中断
        留下的 .part 也在这里，由服务启动、进入房间或设置页手动清理。
        与同步目录同属一个缓存根目录，跨盘复制退化为同盘原子替换。
        """
        return Config.get_storage_root() / 'web-cache'

    @staticmethod
    def get_downloads_folder() -> Path:
        """获取 Windows 下载文件夹路径（动态获取，应对用户修改默认位置）"""
        if Config.IS_WINDOWS:
            try:
                import ctypes
                from ctypes import wintypes

                # FOLDERID_Downloads GUID: {374DE290-123F-4565-9164-39C4925E467B}
                # GUID 结构体字节序：Data1(4B LE) + Data2(2B LE) + Data3(2B LE) + Data4(8B BE)
                guid_bytes = (ctypes.c_byte * 16)(
                    0x90, 0xE2, 0x4D, 0x37,  # Data1 (LE)
                    0x3F, 0x12,              # Data2 (LE)
                    0x65, 0x45,              # Data3 (LE)
                    0x91, 0x64, 0x39, 0xC4, 0x92, 0x5E, 0x46, 0x7B  # Data4 (BE)
                )

                shgfp = ctypes.windll.shell32.SHGetKnownFolderPath
                shgfp.restype = ctypes.c_long
                shgfp.argtypes = [
                    ctypes.POINTER(ctypes.c_byte * 16),
                    wintypes.DWORD,
                    wintypes.HANDLE,
                    ctypes.POINTER(wintypes.LPWSTR)
                ]

                path_ptr = wintypes.LPWSTR()
                # KF_FLAG_DEFAULT = 0
                result = shgfp(ctypes.byref(guid_bytes), 0, None, ctypes.byref(path_ptr))

                if result == 0:  # S_OK
                    path = path_ptr.value
                    ctypes.windll.ole32.CoTaskMemFree(path_ptr)
                    return Path(path)
            except Exception:
                pass

        # Fallback: 用户主目录下的 Downloads
        return Path.home() / "Downloads"

    @staticmethod
    def get_sync_folder() -> Path:
        """
        获取同步文件夹路径（缓存根目录/SyncFolder）

        缓存根目录默认是用户主目录下的 LANSyncBox；用户选择自定义位置后
        为 <所选目录>/LANSyncBox_Files。
        """
        storage_root = Config.get_storage_root()

        # 默认: C:\\Users\\<用户>\\LANSyncBox\\SyncFolder
        sync_folder = storage_root / Config.SYNC_FOLDER_NAME
        sync_folder.mkdir(parents=True, exist_ok=True)

        return sync_folder

    @staticmethod
    def get_room_folder(room_code: str) -> Path:
        """获取指定房间的同步文件夹（提示文件只放在同步根目录，不进房间目录）"""
        sync_folder = Config.get_sync_folder()
        room_folder = sync_folder / room_code
        room_folder.mkdir(exist_ok=True)
        return room_folder

    @staticmethod
    def is_sync_notice(name: str) -> bool:
        """是否为同步目录提示文件（只比较文件名，大小写不敏感）。"""
        base = os.path.basename(str(name or ''))
        return base.casefold() == Config.SYNC_NOTICE_NAME.casefold()

    @staticmethod
    def ensure_sync_notice(folder) -> None:
        """确保目录内存在提示文件；已存在则保持原样，不覆盖用户改动。"""
        try:
            path = Path(folder) / Config.SYNC_NOTICE_NAME
            if not path.exists():
                path.write_text(Config.SYNC_NOTICE_TEXT, encoding='utf-8')
        except OSError:
            pass  # 只读目录/权限不足：提示文件缺失不影响同步

    @staticmethod
    def ensure_sync_notices() -> None:
        """启动检查：同步根目录补建提示文件，并清理旧版本遗留在房间目录内的副本。

        提示文件只放根目录：根目录不属于任何房间的同步范围，既不会被同步，
        也不会被当成房间缓存内容（曾导致首次加入误报房间缓存不一致）。
        """
        try:
            root = Config.get_sync_folder()
            Config.ensure_sync_notice(root)
            for child in root.iterdir():
                if child.is_dir() and child.name != "preview":
                    stale = child / Config.SYNC_NOTICE_NAME
                    if stale.is_file():
                        stale.unlink()
        except OSError:
            pass

    @staticmethod
    def get_preview_folder(room_code: str = "") -> Path:
        """获取预览文件夹路径（用于只读打开文件）
        Args:
            room_code: 房间号（可选），用于区分不同房间的预览文件
        Returns:
            预览文件夹路径
        """
        sync_folder = Config.get_sync_folder()
        preview_folder = sync_folder / "preview"
        if room_code:
            preview_folder = preview_folder / room_code
        preview_folder.mkdir(parents=True, exist_ok=True)
        return preview_folder

    @staticmethod
    def get_cache_size() -> int:
        """计算缓存目录总大小（字节）
        Returns:
            缓存目录大小（字节），如果目录不存在返回 0
        """
        sync_folder = Config.get_sync_folder()
        total_size = 0
        if sync_folder.exists():
            try:
                for dirpath, dirnames, filenames in os.walk(sync_folder):
                    # 忽略 preview 预览文件夹（不算缓存占用）
                    dirnames[:] = [d for d in dirnames if d != "preview"]
                    for filename in filenames:
                        if Config.is_sync_notice(filename):
                            continue  # 本地提示文件不算缓存占用
                        filepath = os.path.join(dirpath, filename)
                        # 忽略符号链接等特殊情况
                        if os.path.isfile(filepath):
                            try:
                                total_size += os.path.getsize(filepath)
                            except (OSError, PermissionError):
                                # 单个文件访问失败,跳过继续计算
                                pass
            except (OSError, PermissionError):
                # 遍历失败时继续统计网页缓存
                pass

        # 网页上传缓存（缓存根目录/web-cache）：崩溃残留在清理前也算占用
        web_cache = Config.get_web_cache_dir()
        if web_cache.is_dir():
            try:
                for dirpath, _dirnames, filenames in os.walk(web_cache):
                    for filename in filenames:
                        filepath = os.path.join(dirpath, filename)
                        if os.path.isfile(filepath):
                            try:
                                total_size += os.path.getsize(filepath)
                            except (OSError, PermissionError):
                                pass
            except (OSError, PermissionError):
                pass

        return total_size


class UserConfig:
    """用户配置管理（持久化到 config.json）"""

    _config_path: Path = None
    _config_data: dict = None

    @classmethod
    def _get_config_path(cls) -> Path:
        """获取配置文件路径（位于用户主目录\\LANSyncBox\\config.json）"""
        if cls._config_path is None:
            # 使用用户主目录下的独立文件夹（避开MSIX虚拟化）
            appdata = Config.get_real_appdata()  # 已经包含LANSyncBox
            cls._config_path = appdata / "config.json"  # 不再添加APP_NAME
        return cls._config_path

    @classmethod
    def _migrate_if_needed(cls):
        """旧版迁移逻辑已移除，不再处理程序目录下的 config.json"""
        # 新路径已有配置，无需处理
        if cls._get_config_path().exists():
            return

    @classmethod
    def load(cls) -> dict:
        """加载配置（带默认值合并）"""
        if cls._config_data is not None:
            return cls._config_data

        default_config = {
            "language": "zh_CN",
            "fixed_room_code_enabled": False,
            "fixed_room_code": "",
            "clean_cache_enabled": False,
            "confirm_leave_no_ask": False,
            "auto_check_update": True,
            "receive_announcements": True,
            "announcement_sound_enabled": True,
            "chat_sound_enabled": True,
            "star_prompt_done": False,
            "delivery_mode": "all",
            "delivery_text_enabled": True,
            "delivery_file_enabled": True,
            "delivery_sound_enabled": True,
            "last_announcement": "",
            "last_announcement_text": "",
            "end_id": "",
            "room_history": [],
            "default_perm": "rw",
            "room_perm": {},
            "terms_accepted_version": "",
            "privacy_accepted_version": "",
            "festival_enabled": True,
            "festival_region": "auto",
            # 同步/更新缓存的根目录；空串表示默认（用户主目录下的 LANSyncBox）
            "storage_root": "",
            # 存储位置向导是否已完成：与 storage_root 分开记录，避免向导被
            # 意外跳过时把空路径当成有效选择
            "storage_wizard_done": False
        }

        # 首次加载时尝试从旧路径迁移配置
        cls._migrate_if_needed()

        config_path = cls._get_config_path()
        if config_path.exists():
            try:
                with open(config_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                # 合并默认值，防止旧配置缺字段
                for key, value in default_config.items():
                    if key not in data:
                        data[key] = value
                cls._config_data = data
            except (json.JSONDecodeError, IOError, OSError):
                cls._config_data = default_config
        else:
            cls._config_data = default_config

        return cls._config_data

    @classmethod
    def save(cls):
        """保存配置到 config.json"""
        if cls._config_data is None:
            return
        config_path = cls._get_config_path()
        tmp_path = None
        try:
            # 确保配置文件所在目录存在（只在首次保存时创建）
            config_path.parent.mkdir(parents=True, exist_ok=True)
            # 原子写：先写临时文件再 os.replace，进程被杀/断电也不会写坏 config.json
            tmp_path = config_path.with_suffix('.tmp')
            with open(tmp_path, 'w', encoding='utf-8') as f:
                json.dump(cls._config_data, f, ensure_ascii=False, indent=2)
            os.replace(tmp_path, config_path)
        except (IOError, OSError):
            # 失败时清理残留临时文件，避免下次覆盖到前次半成品
            if tmp_path is not None:
                try:
                    if os.path.exists(tmp_path):
                        os.remove(tmp_path)
                except OSError:
                    pass

    @classmethod
    def get(cls, key: str, default=None):
        """获取配置项"""
        data = cls.load()
        return data.get(key, default)

    @classmethod
    def set(cls, key: str, value):
        """设置配置项并立即保存"""
        data = cls.load()
        data[key] = value
        cls.save()

    @classmethod
    def get_default_perm(cls) -> str:
        """获取【新加入连接端】的默认权限（"rw" 读写 / "ro" 只读）"""
        perm = cls.get("default_perm", "rw")
        return perm if perm in ("rw", "ro") else "rw"

    @classmethod
    def set_default_perm(cls, perm: str):
        """设置【新加入连接端】的默认权限并持久化"""
        if perm in ("rw", "ro"):
            cls.set("default_perm", perm)

    @classmethod
    def get_room_perm(cls, room_code: str) -> str:
        """获取某房间最近一次主机下发给本端的权限档位（"rw"读写 / "ro"只读）。

        连接端据此在主机离线期间保持只读不放松；无记录或记录非法时回退默认读写。
        """
        perms = cls.get("room_perm", {}) or {}
        perm = (perms or {}).get(room_code, "")
        return perm if perm in ("rw", "ro") else "rw"

    @classmethod
    def set_room_perm(cls, room_code: str, perm: str):
        """记录某房间最近一次主机下发的权限档位并持久化（主机离线时保持生效）"""
        if not room_code or perm not in ("rw", "ro"):
            return
        data = cls.load()
        perms = dict(data.get("room_perm", {}) or {})
        perms[room_code] = perm
        data["room_perm"] = perms
        cls.save()

    # ---------------------------------------------------------- 存储位置

    @classmethod
    def get_storage_root(cls) -> str:
        """自定义同步缓存根目录；空串表示使用默认位置。"""
        return str(cls.get("storage_root", "") or "")

    @classmethod
    def is_storage_wizard_done(cls) -> bool:
        """存储位置向导是否已完成（未完成时启动会再次弹出）。"""
        return bool(cls.get("storage_wizard_done", False))

    @classmethod
    def complete_storage_wizard(cls, root: str):
        """一次性写入向导结果：根目录与完成标记，避免两次落盘。"""
        data = cls.load()
        data["storage_root"] = str(root or "")
        data["storage_wizard_done"] = True
        cls.save()

    # 房间密码属性：仅内存持有（房间会话属性，随进程存亡），只存 SHA256 摘要不存明文、
    # 不写 config.json。键存在于缓存即"本进程已知该房间密码"；无密码房以空串占位。
    _room_password_cache = {}

    @classmethod
    def has_room_password_record(cls, room_code: str) -> bool:
        """本进程是否已知该房间密码属性（创建或加入成功时记录，重启后即失忆）"""
        return bool(room_code) and room_code in cls._room_password_cache

    @classmethod
    def get_room_password_hash(cls, room_code: str) -> str:
        """取房间密码 SHA256 摘要；无密码房为空串，未知房间同样空串（须先查 has_room_password_record）"""
        return cls._room_password_cache.get(room_code, "") or ""

    @classmethod
    def set_room_password(cls, room_code: str, password: str):
        """记录房间密码属性（仅内存、仅 SHA256 摘要，不存明文、不落盘）。

        密码属房间属性、与主机无关：创建与加入成功均记录，主机回归据此校验，
        其他连接端加入仍由服务端比对摘要；空密码记为空串（无密码房，仍算"已知"）。
        """
        if not room_code:
            return
        import hashlib
        cls._room_password_cache[room_code] = (
            hashlib.sha256(password.encode()).hexdigest() if password else "")

    @classmethod
    def verify_room_password(cls, room_code: str, password: str) -> bool:
        """校验密码是否与内存摘要一致；未知房间一律不通过（调用方须先查 has_room_password_record）"""
        if not cls.has_room_password_record(room_code):
            return False
        stored = cls.get_room_password_hash(room_code)
        if not stored:
            return password == ""  # 已知的无密码房：仅空密码通过
        import hashlib
        return hashlib.sha256(password.encode()).hexdigest() == stored

    @classmethod
    def get_end_id(cls) -> str:
        """获取本端唯一标识（uuid4，首次访问时生成并持久化到 config.json）

        去中心化架构中作为端身份：版本向量、信号源、对端表的键。
        """
        end_id = cls.get("end_id", "")
        if not end_id:
            import uuid
            end_id = str(uuid.uuid4())
            cls.set("end_id", end_id)
        return end_id

    @classmethod
    def get_language(cls) -> str:
        """获取语言设置"""
        return cls.get("language", "zh_CN")

    @classmethod
    def set_language(cls, lang: str):
        """设置语言"""
        cls.set("language", lang)

    @classmethod
    def get_festival_enabled(cls) -> bool:
        """是否启用节日装扮（关闭后不拉取、不显示）"""
        return bool(cls.get("festival_enabled", True))

    @classmethod
    def set_festival_enabled(cls, enabled: bool):
        cls.set("festival_enabled", bool(enabled))

    @classmethod
    def get_festival_region(cls) -> str:
        """节日地区偏好：auto（跟随语言）/ all / china / united states"""
        region = cls.get("festival_region", "auto")
        return region if region in ("auto", "all", "china",
                                   "united states") else "auto"

    @classmethod
    def set_festival_region(cls, region: str):
        if region in ("auto", "all", "china", "united states"):
            cls.set("festival_region", region)

    @classmethod
    def ensure_first_run_language(cls) -> str:
        """首次启动时按系统语言初始化一次界面语言，之后以用户选择为准。

        config.json 不存在，或存在但缺少 language 键（旧版升级）时视为首次启动；
        返回最终使用的语言代码（zh_CN / en）。
        """
        path = cls._get_config_path()
        if path.exists():
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    raw = json.load(f)
                if isinstance(raw, dict) and raw.get("language"):
                    return cls.get_language()
            except (json.JSONDecodeError, IOError, OSError):
                pass
        lang = _detect_system_language()
        cls.set_language(lang)
        return lang

    @classmethod
    def get_terms_accepted_version(cls) -> str:
        """获取用户已同意的《用户协议》版本（空串表示从未确认）"""
        return str(cls.get("terms_accepted_version", ""))

    @classmethod
    def get_privacy_accepted_version(cls) -> str:
        """获取用户已同意的《隐私政策》版本（空串表示从未确认）"""
        return str(cls.get("privacy_accepted_version", ""))

    @classmethod
    def set_accepted_legal_versions(cls, terms_version: str, privacy_version: str):
        """记录用户当前同意的两个协议版本（一次写入，避免两次落盘）"""
        data = cls.load()
        data["terms_accepted_version"] = str(terms_version)
        data["privacy_accepted_version"] = str(privacy_version)
        cls.save()

    @classmethod
    def get_fixed_room_code_enabled(cls) -> bool:
        """获取固定房间号启用状态"""
        return bool(cls.get("fixed_room_code_enabled", False))

    @classmethod
    def set_fixed_room_code_enabled(cls, enabled: bool):
        """设置固定房间号启用状态"""
        cls.set("fixed_room_code_enabled", bool(enabled))

    @classmethod
    def get_fixed_room_code(cls) -> str:
        """获取固定的房间号"""
        return cls.get("fixed_room_code", "")

    @classmethod
    def set_fixed_room_code(cls, code: str):
        """设置固定的房间号"""
        cls.set("fixed_room_code", code)

    @classmethod
    def get_clean_cache_enabled(cls) -> bool:
        """获取清理缓存开关启用状态"""
        return bool(cls.get("clean_cache_enabled", False))

    @classmethod
    def set_clean_cache_enabled(cls, enabled: bool):
        """设置清理缓存开关启用状态"""
        cls.set("clean_cache_enabled", bool(enabled))

    @classmethod
    def get_confirm_leave_no_ask(cls) -> bool:
        """获取「退出且不再询问」启用状态（勾选后退出房间不再二次确认）"""
        return bool(cls.get("confirm_leave_no_ask", False))

    @classmethod
    def set_confirm_leave_no_ask(cls, enabled: bool):
        """设置「退出且不再询问」启用状态"""
        cls.set("confirm_leave_no_ask", bool(enabled))

    @classmethod
    def get_auto_check_update(cls) -> bool:
        """获取「自动检查更新」启用状态"""
        return bool(cls.get("auto_check_update", True))

    @classmethod
    def set_auto_check_update(cls, enabled: bool):
        """设置「自动检查更新」启用状态"""
        cls.set("auto_check_update", bool(enabled))

    @classmethod
    def get_receive_announcements(cls) -> bool:
        """获取「接收推送公告」启用状态"""
        return bool(cls.get("receive_announcements", True))

    @classmethod
    def set_receive_announcements(cls, enabled: bool):
        """设置「接收推送公告」启用状态"""
        cls.set("receive_announcements", bool(enabled))

    @classmethod
    def get_star_prompt_done(cls) -> bool:
        """点星挂件是否已点击过（点击后不再显示）"""
        return bool(cls.get("star_prompt_done", False))

    @classmethod
    def set_star_prompt_done(cls, done: bool):
        """设置点星挂件是否已点击过并持久化"""
        cls.set("star_prompt_done", bool(done))

    @classmethod
    def get_capsule_announcements(cls) -> bool:
        """获取「新公告通过胶囊栏显示」状态（默认开启）"""
        return bool(cls.get("capsule_announcements", True))

    @classmethod
    def set_capsule_announcements(cls, enabled: bool):
        """设置「新公告通过胶囊栏显示」并持久化"""
        cls.set("capsule_announcements", bool(enabled))

    @classmethod
    def get_announcement_sound_enabled(cls) -> bool:
        """获取「公告提示音」开关状态（默认开启）"""
        return bool(cls.get("announcement_sound_enabled", True))

    @classmethod
    def set_announcement_sound_enabled(cls, enabled: bool):
        """设置「公告提示音」开关并持久化"""
        cls.set("announcement_sound_enabled", bool(enabled))

    @classmethod
    def get_chat_sound_enabled(cls) -> bool:
        """获取「私信提示音」开关状态（默认开启）"""
        return bool(cls.get("chat_sound_enabled", True))

    @classmethod
    def set_chat_sound_enabled(cls, enabled: bool):
        """设置「私信提示音」开关并持久化"""
        cls.set("chat_sound_enabled", bool(enabled))

    @classmethod
    def get_drop_zone_enabled(cls) -> bool:
        """获取「屏幕顶部快捷添加」状态（默认开启）"""
        return bool(cls.get("drop_zone_enabled", True))

    @classmethod
    def set_drop_zone_enabled(cls, enabled: bool):
        """设置「屏幕顶部快捷添加」并持久化"""
        cls.set("drop_zone_enabled", bool(enabled))

    # ---------- 投递设置 ----------

    @classmethod
    def get_delivery_mode(cls) -> str:
        """获取投递总开关："all" 全部 / "send" 仅发送 / "recv" 仅接收 / "off" 关闭"""
        mode = cls.get("delivery_mode", "all")
        return mode if mode in ("all", "send", "recv", "off") else "all"

    @classmethod
    def set_delivery_mode(cls, mode: str):
        """设置投递总开关并持久化"""
        if mode in ("all", "send", "recv", "off"):
            cls.set("delivery_mode", mode)

    @classmethod
    def get_delivery_text_enabled(cls) -> bool:
        """获取「文本剪切板」投递开关（关闭总开关时仍保留该状态）"""
        return bool(cls.get("delivery_text_enabled", True))

    @classmethod
    def set_delivery_text_enabled(cls, enabled: bool):
        """设置「文本剪切板」投递开关并持久化"""
        cls.set("delivery_text_enabled", bool(enabled))

    @classmethod
    def get_delivery_file_enabled(cls) -> bool:
        """获取「文件（含图片）」投递开关（关闭总开关时仍保留该状态）"""
        return bool(cls.get("delivery_file_enabled", True))

    @classmethod
    def set_delivery_file_enabled(cls, enabled: bool):
        """设置「文件（含图片）」投递开关并持久化"""
        cls.set("delivery_file_enabled", bool(enabled))

    @classmethod
    def get_delivery_sound_enabled(cls) -> bool:
        """获取「投递提示音」开关状态（默认开启）"""
        return bool(cls.get("delivery_sound_enabled", True))

    @classmethod
    def set_delivery_sound_enabled(cls, enabled: bool):
        """设置「投递提示音」开关并持久化"""
        cls.set("delivery_sound_enabled", bool(enabled))

    @classmethod
    def is_delivery_send_enabled(cls) -> bool:
        """是否允许发送投递（总开关为全部/仅发送）"""
        return cls.get_delivery_mode() in ("all", "send")

    @classmethod
    def is_delivery_recv_enabled(cls) -> bool:
        """是否允许接收投递（总开关为全部/仅接收）"""
        return cls.get_delivery_mode() in ("all", "recv")

    @classmethod
    def get_last_announcement(cls) -> str:
        """获取已显示公告的版本号（config.json 中的记录，空串表示从未显示）"""
        return str(cls.get("last_announcement", ""))

    @classmethod
    def set_last_announcement(cls, version: str):
        """记录已显示公告的版本号，避免下次启动重复显示"""
        cls.set("last_announcement", str(version))

    @classmethod
    def get_last_announcement_texts(cls) -> dict:
        """获取已接收公告的正文（按语言分别保存，config.json 中以 JSON 字符串存储）。

        旧版本仅存单一语言纯文本：解析失败时按中英文各一份返回，切换语言不丢失内容。
        """
        raw = cls.get("last_announcement_text", "")
        if not raw or not isinstance(raw, str):
            return {}
        try:
            data = json.loads(raw)
        except ValueError:
            return {"zh_CN": raw, "en_US": raw}
        if not isinstance(data, dict):
            return {}
        return {str(k): str(v) for k, v in data.items()}

    @classmethod
    def set_last_announcement_texts(cls, texts: dict):
        """记录已接收公告的各语言正文，供主界面入口启动时按语言持久显示"""
        cls.set("last_announcement_text", json.dumps(texts, ensure_ascii=False))

    @classmethod
    def update_reference_info(cls, exe_path: str):
        """更新参考信息到配置文件末尾（仅在 ENABLE_CHECK_UPDATE=True 时）

        Args:
            exe_path: 程序/脚本的完整路径（由调用者提供）

        参考信息包括：
        - version: 程序实时版本号
        - exe_path: 程序自身位置
        - app_name: 程序名称
        """
        if not Config.ENABLE_CHECK_UPDATE:
            return

        data = cls.load()

        # 写入参考信息
        data["version"] = Config.APP_VERSION
        data["exe_path"] = exe_path
        data["app_name"] = Config.APP_NAME

        cls.save()

    # 历史房间号键（键名沿用旧版，保证已有 config.json 数据可直接读取）：
    # 旧标准版只解析 "room_history"(room_code+ip)，天然忽略本键 → 互不污染、不读崩。
    # 历史以房间号为主键；ip 只在"用户手动指定主机 IP 且连接成功"时记录，作为
    # 下次扫描的定向探活线索（UDP 摸不到时用），广播发现仍是主路径。
    PRO_ROOM_HISTORY_KEY = "pro_room_history"

    @classmethod
    def _ensure_pro_history(cls, data: dict) -> list:
        if cls.PRO_ROOM_HISTORY_KEY not in data:
            codes = []
            legacy = data.get("room_history", [])
            for h in legacy:
                c = h.get("room_code") if isinstance(h, dict) else None
                if c and c not in codes:
                    codes.append(c)
            data[cls.PRO_ROOM_HISTORY_KEY] = [{"room_code": c} for c in codes[:3]]
            # 清理旧版里无 IP 的遗留条目（保留带 IP 的，那仍属旧标准版可用数据）
            cleaned = [
                h for h in legacy
                if not (isinstance(h, dict) and h.get("room_code") and not h.get("ip"))
            ]
            data["room_history"] = cleaned
            # 是否实际改动了数据（新键播种或清掉了无 IP 条目）——供调用方决定是否落盘
            changed = bool(codes) or len(cleaned) != len(legacy)
            return data.get(cls.PRO_ROOM_HISTORY_KEY, []), changed
        return data.get(cls.PRO_ROOM_HISTORY_KEY, []), False

    @classmethod
    def get_room_history_entries(cls) -> list:
        """获取历史房间条目（最新在前，去重，容量 3）

        Returns:
            [{"room_code": str, "ip": str}, ...]（ip 为空串表示未记录定向线索）
        """
        data = cls.load()
        history, changed = cls._ensure_pro_history(data)
        if changed:
            cls.save()  # 首次迁移实际改了数据（清无 IP 条目/播种新键）时落盘，避免延迟
        entries = []
        seen = set()
        for h in data.get(cls.PRO_ROOM_HISTORY_KEY, []):
            if not isinstance(h, dict):
                continue
            code = h.get("room_code")
            if not code or code in seen:
                continue
            seen.add(code)
            entries.append({"room_code": code, "ip": (h.get("ip") or "").strip()})
        return entries[:3]

    @classmethod
    def add_room_history(cls, room_code: str, ip: str = ""):
        """记录一条成功加入的房间历史（上限 3 条，超出丢弃最旧）

        房间号始终记录；ip 仅在"用户手动指定主机 IP 且连接成功"时传入，作为定向探活
        线索。未传 ip 时不覆盖该房间已有的旧线索（旧 IP 仍可能有效）。
        写入历史专用命名空间，不影响旧标准版 history。
        Args:
            room_code: 房间号
            ip: 上次手动指定的主机 IP（非手动输入模式传空串）
        """
        if not room_code:
            return
        data = cls.load()
        history, _ = cls._ensure_pro_history(data)
        # 兼容脏数据：仅保留 dict 条目，避免残留的畸形数据导致崩溃
        history = [h for h in history if isinstance(h, dict)]
        ip = (ip or "").strip()
        # 未传 ip 时保留该房间原有线索，避免广播/列表加入把已记录的手输 IP 抹掉
        if not ip:
            for h in history:
                if h.get("room_code") == room_code and h.get("ip"):
                    ip = h.get("ip")
                    break
        # 去重：该房间号已存在则先移除，再作为最新插入
        filtered = [h for h in history if h.get("room_code") != room_code]
        entry = {"room_code": room_code}
        if ip:
            entry["ip"] = ip
        filtered.insert(0, entry)
        data[cls.PRO_ROOM_HISTORY_KEY] = filtered[:3]  # 只保留最新 3 条
        cls.save()

    @classmethod
    def remove_room_history(cls, room_code: str):
        """从历史记录中移除指定房间号"""
        data = cls.load()
        history, _ = cls._ensure_pro_history(data)
        # 兼容脏数据：仅保留 dict 条目
        history = [h for h in history if isinstance(h, dict)]
        data[cls.PRO_ROOM_HISTORY_KEY] = [h for h in history if h.get("room_code") != room_code]
        cls.save()