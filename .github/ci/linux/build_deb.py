import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path

MAINTAINER = "Lisselde_E <Lisselde.E@outlook.com>"
ARCH = "amd64"
DEPENDS = "libxcb-cursor0, libgl1, libxkbcommon-x11-0"
INSTALL_ROOT = "/usr/lib"


def build(args) -> None:
    source_dir = Path(args.source_dir).resolve()
    icon = Path(args.icon).resolve()
    output = Path(args.output).resolve()
    if not source_dir.is_dir():
        raise SystemExit(f"missing source dir: {source_dir}")
    if not (source_dir / args.package).is_file():
        raise SystemExit(f"missing executable: {source_dir / args.package}")
    if not icon.is_file():
        raise SystemExit(f"missing icon: {icon}")

    staging = Path(tempfile.mkdtemp(prefix="deb-"))
    try:
        lib_dir = staging / INSTALL_ROOT.lstrip("/") / args.package
        # PyInstaller 在 Linux 上把 Qt 库放在 _internal/PySide6/Qt/lib/，
        # 并在 _internal 根目录建相对符号链接指向它们。copytree 默认
        # symlinks=False 会把链接解引用成实体副本，导致每份 Qt/ICU 库
        # 在包里存两遍（payload 近翻倍），必须保留符号链接。
        shutil.copytree(source_dir, lib_dir, symlinks=True)
        (lib_dir / args.package).chmod(0o755)

        bin_dir = staging / "usr/bin"
        bin_dir.mkdir(parents=True)
        # 注意目标是目录里的可执行文件，不能指向目录本身，否则从菜单启动会失败
        (bin_dir / args.package).symlink_to(
            f"{INSTALL_ROOT}/{args.package}/{args.package}")

        apps_dir = staging / "usr/share/applications"
        apps_dir.mkdir(parents=True)
        (apps_dir / args.desktop_name).write_text(
            "[Desktop Entry]\n"
            "Type=Application\n"
            f"Name={args.app_name}\n"
            "Comment=LAN File Sync Tool\n"
            f"Exec=/usr/bin/{args.package}\n"
            f"Icon={args.package}\n"
            "Terminal=false\n"
            "Categories=Network;FileTransfer;Utility;\n"
            "StartupNotify=true\n"
            # 与 Qt 窗口的 WM_CLASS 对应（Qt 取 applicationName），否则 X11
            # 下任务栏/Dock 无法关联桌面入口，只能显示默认图标
            f"StartupWMClass={args.app_name}\n",
            encoding="utf-8",
        )

        icon_dir = staging / "usr/share/icons/hicolor/256x256/apps"
        icon_dir.mkdir(parents=True)
        shutil.copy2(icon, icon_dir / f"{args.package}.png")

        # 安装/卸载后刷新图标缓存与桌面数据库：仅装文件不刷缓存时，
        # 已运行的桌面环境可能继续显示旧主题缓存里的空白/通用图标
        cache_refresh = (
            "#!/bin/sh\n"
            "set -e\n"
            "if command -v update-icon-caches >/dev/null 2>&1; then\n"
            "    update-icon-caches /usr/share/icons/hicolor || true\n"
            "fi\n"
            "if command -v update-desktop-database >/dev/null 2>&1; then\n"
            "    update-desktop-database -q /usr/share/applications || true\n"
            "fi\n"
            "if command -v gtk-update-icon-cache >/dev/null 2>&1; then\n"
            "    gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true\n"
            "fi\n"
            "exit 0\n"
        )

        # 用 lstat 且跳过符号链接：否则链接会按目标大小重复计入 Installed-Size
        installed_size = sum(f.lstat().st_size for f in staging.rglob("*")
                             if f.is_file() and not f.is_symlink()) // 1024
        debian = staging / "DEBIAN"
        debian.mkdir()
        (debian / "control").write_text(
            f"Package: {args.package}\n"
            f"Version: {args.version}\n"
            f"Architecture: {ARCH}\n"
            f"Maintainer: {MAINTAINER}\n"
            "Section: utils\n"
            "Priority: optional\n"
            f"Installed-Size: {installed_size}\n"
            f"Depends: {DEPENDS}\n"
            f"Description: {args.app_name} - LAN file sync tool\n"
            " Real-time file synchronization over local network.\n",
            encoding="utf-8",
        )
        for script_name in ("postinst", "postrm"):
            script = debian / script_name
            script.write_text(cache_refresh, encoding="utf-8")
            script.chmod(0o755)

        output.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["dpkg-deb", "--build", "--root-owner-group", str(staging), str(output)],
            check=True,
        )
        print(f"deb: {output}")
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--app-name", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--source-dir", required=True)
    parser.add_argument("--icon", required=True)
    parser.add_argument("--package", required=True)
    parser.add_argument("--desktop-name", required=True)
    parser.add_argument("--output", required=True)
    build(parser.parse_args())


if __name__ == "__main__":
    main()