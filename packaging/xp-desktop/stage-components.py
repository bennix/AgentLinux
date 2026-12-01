"""Stage the rebuilt amd64 desktop components into a live/install image layer."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("components", type=Path, help="output of build-click-components.sh")
parser.add_argument("overlay", type=Path)
parser.add_argument("--debs", type=Path, default=Path(__file__).resolve().parents[2] / "build/xp/debs",
                    help="directory containing WinTC theme packages")
parser.add_argument("--development-packages", type=Path,
                    help="indexed offline APT repository with development and database packages")
parser.add_argument("--opencut-deb", type=Path, help="official OpenCut AI amd64 desktop package")
parser.add_argument("--opencut-mcp", type=Path, help="Linux x86-64 OpenCut MCP binary")
args = parser.parse_args()
if bool(args.opencut_deb) != bool(args.opencut_mcp) or (args.opencut_deb and not args.development_packages):
    parser.error("OpenCut requires both artifacts and the offline development repository")
assets = Path(__file__).resolve().parents[2] / "tools/xp-desktop"
user_assets = Path("etc/skel/.local/share/agentlinux-xp")
installer_assets = Path("usr/share/desktop-provision")
files = [
    (assets.parents[1] / "overlay/usr/local/bin/agentlinux-obscura", Path("usr/local/bin/agentlinux-obscura"), 0o755),
    (assets.parents[1] / "overlay/usr/share/applications/obscura-firefox.desktop", Path("usr/share/applications/obscura-firefox.desktop"), 0o644),
    (Path(__file__).with_name("85-agentlinux-connection-time"), Path("etc/NetworkManager/dispatcher.d/85-agentlinux-connection-time"), 0o755),
    (Path(__file__).with_name("41agentlinux-xp-background"), Path("etc/X11/Xsession.d/41agentlinux-xp-background"), 0o644),
    (assets.parents[1] / "packaging/myime/settings.py", Path("usr/bin/myime-settings"), 0o755),
    (Path(__file__).with_name("mimeapps.list"), Path("etc/skel/.config/mimeapps.list"), 0o644),
    (args.components / "gtk30-zh_CN.mo", Path("usr/share/locale-langpack/zh_CN/LC_MESSAGES/gtk30.mo"), 0o644),
    (args.components / "libpeony.so.3.2.2", Path("usr/lib/x86_64-linux-gnu/libpeony.so.3.2.2"), 0o644),
    (args.components / "agentlinux-volume-control", Path("usr/local/libexec/ukui-volume-control-applet-qt"), 0o755),
    (Path(__file__).with_name("volume-applet"), Path("usr/local/libexec/agentlinux-volume-applet"), 0o755),
    (Path(__file__).with_name("ukui-volume-control-applet.desktop"), Path("etc/skel/.config/autostart/ukui-volume-control-applet.desktop"), 0o644),
    (Path(__file__).with_name("ukui-volume-control-applet.desktop"), Path("etc/xdg/autostart/ukui-volume-control-applet.desktop"), 0o644),
    (assets.parents[1] / "packaging/portable/install-entry.desktop", Path("usr/local/share/agentlinux/agentlinux-install-to-disk.desktop"), 0o644),
    (assets.parents[1] / "packaging/portable/install-to-disk", Path("usr/local/bin/agentlinux-install-to-disk"), 0o755),
    (assets.parents[1] / "packaging/portable/42_agentlinux_installer", Path("etc/grub.d/42_agentlinux_installer"), 0o755),
    (Path(__file__).with_name("installer") / "launch-ui", Path("usr/local/libexec/agentlinux-xp-install-ui"), 0o755),
    (args.components.parent / "installer-artifacts/libapp.so", Path("usr/local/share/agentlinux-xp/installer/libapp.so"), 0o644),
    (Path(__file__).with_name("whitelabel.yml"), installer_assets / "whitelabel.yml", 0o644),
    (assets.parents[1] / "packaging/branding/greeter-logo.png", installer_assets / "images/college-emblem.png", 0o644),
]
slides = Path(__file__).with_name("installer") / "slides"
for category in ("ADDRESS", "COLLATE", "CTYPE", "IDENTIFICATION", "MEASUREMENT",
                 "MESSAGES/SYS_LC_MESSAGES", "MONETARY", "NAME", "NUMERIC", "PAPER",
                 "TELEPHONE", "TIME"):
    relative = Path("en_US.utf8") / ("LC_" + category)
    files.append((args.components / relative, Path("usr/lib/locale") / relative, 0o644))
for lang in ("C", "zh_CN"):
    files.append((Path(__file__).with_name("help") / lang / "index.page",
                  Path("usr/share/help") / lang / "agentlinux-xp/index.page", 0o644))
for slide in sorted(slides.glob("*/*.html")):
    files.append((slide, installer_assets / "slides" / slide.relative_to(slides), 0o644))
for icon in sorted((assets.parents[1] / "packaging/branding/studio-icons").glob("*.png")):
    files.append((icon, Path("usr/local/share/agentlinux/studio-icons") / icon.name, 0o644))
for decoration in sorted((assets.parents[1] / "packaging/branding/studio-xfwm4").iterdir()):
    target = Path("usr/share/themes/AgentLinux Studio/xfwm4") / decoration.name
    files.append((decoration, target, 0o644))
for relative in ("accesskeys", "clock-entry.so", "start-actions.so", "task-manager-run.so", "taskmgr-localized", "notepad", "new-task", "mount-compat.so", "run-shortcut",
                 "explorer-toolbar.so", "explorer-newmenu.so", "run-network.so", "display-language.so",
                 "peony-qt-desktop", "explorer-lib/libwintc-comctl.so.1", "explorer-lib/libwintc-shell.so.1"):
    source = args.components / relative
    with source.open("rb") as binary:
        header = binary.read(20)
    if header[:6] != b"\x7fELF\x02\x01" or header[18:20] != b"\x3e\x00":
        parser.error(f"{source} must be an x86-64 Linux ELF file")
    files.append((source, user_assets / relative, 0o755))
for name in (
    "install-panel-entries.sh", "help-center.py", "control-panel.py", "system-properties.py", "input-properties.py",
    "cursor-settings.py", "sound-properties.py", "date-properties.py", "power-properties.py",
    "programs.py", "fonts.py", "accessibility.py", "user-accounts.py", "network-places.py",
    "connections.py", "wireless.py", "search-files.py", "default-programs.py", "printers.py", "add-printer.py", "printer_test_page.py", "dns_properties.py",
    "login-start.sh", "shell-start.sh", "session-env.sh", "taskbar.sh", "task-manager.sh", "display-mode.py",
    "desktop-panel.sh", "studio-panel.py", "window-appearance.py",
    "session-dialog.py", "menu-open.sh", "explorer-launch.sh", "run-dialog.sh", "control-command.sh",
    "network_details.py", "task_pane.py", "cursor_preview.py",
):
    files.append((assets / name, user_assets / name, 0o755))
files.extend([
    (Path(__file__).with_name("org.kde.kscreen.service"), Path("usr/local/share/dbus-1/services/org.kde.kscreen.service"), 0o644),
    (Path(__file__).with_name("kscreen-theme.conf"), Path("etc/systemd/user/plasma-kscreen.service.d/theme.conf"), 0o644),
    (assets / "lid-backlight.py", Path("usr/local/libexec/agentlinux-xp-lid"), 0o755),
    (Path(__file__).with_name("lid.desktop"), Path("etc/xdg/autostart/agentlinux-xp-lid.desktop"), 0o644),
    (assets / "desktop-theme", Path("usr/local/bin/agentlinux-desktop-theme"), 0o755),
    (Path(__file__).with_name("desktop-theme.desktop"), Path("usr/share/applications/agentlinux-desktop-theme.desktop"), 0o644),
    (assets.parents[1] / "packaging/branding/studio-wallpaper.jpg", Path("usr/local/share/agentlinux/studio-wallpaper.jpg"), 0o644),
    (assets / "restore-keyboard-focus.py", Path("usr/local/libexec/agentlinux-xp-restore-keyboard-focus"), 0o755),
    (Path(__file__).with_name("restore-keyboard-focus.desktop"), Path("etc/xdg/autostart/agentlinux-xp-restore-keyboard-focus.desktop"), 0o644),
    (assets.parents[1] / "packaging/branding/greeter-logo.png", user_assets / "college-emblem.png", 0o644),
    (Path(__file__).with_name("xsessionrc"), Path("etc/skel/.xsessionrc"), 0o644),
    (Path(__file__).with_name("xfwm4.xml"), Path("etc/skel/.config/xfce4/xfconf/xfce-perchannel-xml/xfwm4.xml"), 0o644),
    (Path(__file__).with_name("xsettings.xml"), Path("etc/skel/.config/xfce4/xfconf/xfce-perchannel-xml/xsettings.xml"), 0o644),
    (Path(__file__).with_name("fcitx-xp-theme.conf"), Path("usr/share/fcitx5/themes/agentlinux-xp/theme.conf"), 0o644),
    (Path(__file__).with_name("classicui.conf"), Path("etc/skel/.config/fcitx5/conf/classicui.conf"), 0o644),
    (Path(__file__).with_name("gtk-settings.ini"), Path("etc/skel/.config/gtk-3.0/settings.ini"), 0o644),
    (Path(__file__).with_name("gtk-settings.ini"), Path("etc/skel/.config/gtk-4.0/settings.ini"), 0o644),
    (Path(__file__).with_name("gtkrc-2.0"), Path("etc/skel/.gtkrc-2.0"), 0o644),
    (Path(__file__).with_name("peony-desktop.desktop"), Path("etc/skel/.config/autostart/peony-desktop.desktop"), 0o644),
    (Path(__file__).with_name("panel-entries.desktop"), Path("etc/skel/.config/autostart/agentlinux-xp-panel-entries.desktop"), 0o644),
    (assets / "nm-connection-editor", Path("usr/local/bin/nm-connection-editor"), 0o755),
    (Path(__file__).with_name("network-settings-link.desktop"), Path("usr/share/applications/network-settings-link.desktop"), 0o644),
    (assets / "install-panel-entries.sh", Path("usr/local/libexec/agentlinux-xp-panel-setup"), 0o755),
    (assets / "start-desktop-manager.sh", Path("usr/local/libexec/agentlinux-xp-desktop"), 0o755),
    (assets / "agentlinux-xp-desktop.desktop", Path("usr/share/applications/agentlinux-xp-desktop.desktop"), 0o644),
])
for name in ("AgentLinux.jpg", "AgentLinux-Nodes.jpg", "AgentLinux-Studio.jpg", "college-bliss.svg"):
    files.append((assets.parents[1] / "packaging/branding" / name, Path("usr/share/backgrounds") / name, 0o644))
greeter = Path(__file__).with_name("greeter")
resource_dir = Path("usr/local/share/agentlinux-xp/greeter")
files.extend([
    (assets / "screensaver-defaults.py", Path("usr/local/libexec/agentlinux-xp-screensaver-defaults"), 0o755),
    (greeter / "lock-background.svg", resource_dir / "lock-background.svg", 0o644),
    (greeter / "bliss.png", Path("usr/local/share/agentlinux-xp/screensaver/bliss.png"), 0o644),
    (assets.parents[1] / "overlay/usr/local/bin/agentlinux-components", Path("usr/local/bin/agentlinux-components"), 0o755),
    (args.components / "agentlinux-logonui", Path("usr/local/libexec/agentlinux-logonui"), 0o755),
    (assets / "login-greeter.sh", Path("usr/local/libexec/agentlinux-xp-greeter"), 0o755),
    (greeter / "agentlinux-xp.desktop", Path("usr/share/xgreeters/agentlinux-xp.desktop"), 0o644),
    (Path(__file__).with_name("lightdm-locale.conf"), Path("etc/systemd/system/lightdm.service.d/locale.conf"), 0o644),
    (greeter / "99-agentlinux-xp.conf", Path("etc/lightdm/lightdm.conf.d/99-agentlinux-xp.conf"), 0o644),
])
for name in ("logo.png", "mini-logo.png", "userpic.png"):
    files.append((assets.parents[1] / "packaging/branding/greeter-logo.png", resource_dir / "branding" / name, 0o644))
for resource in (*greeter.glob("*/*.ui"), *greeter.glob("*/*.css")):
    files.append((resource, resource_dir / resource.relative_to(greeter), 0o644))

catalog = args.overlay / "usr/share/locale/zh_CN/LC_MESSAGES/agentlinux.mo"
catalog.parent.mkdir(parents=True, exist_ok=True)
subprocess.run(["msgfmt", "-o", catalog, assets.parents[1] / "packaging/i18n/zh_CN.po"], check=True)

browser = Path("opt/obscura-firefox")
for resource in ("defaults/pref/agentlinux-system-language.js",
                 "distribution/extensions/langpack-zh-CN@firefox.mozilla.org.xpi"):
    relative = browser / resource
    files.append((assets.parents[1] / "overlay" / relative, relative, 0o644))

for name in ("accessible.py", "backend.py", "components.py", "desktop.py", "development.py", "mysql_workbench.py"):
    relative = Path("usr/local/lib/zenmux") / name
    files.append((assets.parents[1] / "overlay" / relative, relative, 0o755 if name == "desktop.py" else 0o644))

if args.development_packages:
    package_index = args.development_packages / "Packages.gz"
    packages = sorted(args.development_packages.glob("*.deb"))
    if not package_index.is_file() or not packages:
        parser.error("--development-packages must contain Packages.gz and .deb files")
    development = Path(__file__).resolve().parents[1] / "development"
    files.append((development / "settings.py", Path("usr/local/libexec/agentlinux-development-settings"), 0o755))
    files.append((development / "odbc_wizard.py", Path("usr/local/libexec/odbc_wizard.py"), 0o644))
    files.append((development / "seed-mysql", Path("usr/local/libexec/agentlinux-seed-mysql"), 0o755))
    files.append((development / "mysql-gui.py", Path("usr/local/libexec/agentlinux-mysql-workbench"), 0o755))
    files.append((development / "mysql_ai.py", Path("usr/local/libexec/mysql_ai.py"), 0o644))
    files.append((development / "borland-workbench.py", Path("usr/local/libexec/agentlinux-borland-workbench"), 0o755))
    for module in ("borland_ai.py", "borland_debug.py", "borland_terminal.py"):
        files.append((development / module, Path("usr/local/libexec") / module, 0o644))
    files.append((development / "agentlinux-borland-workbench.png", Path("usr/share/icons/hicolor/48x48/apps/agentlinux-borland-workbench.png"), 0o644))
    for utility in ("odbc", "mysql", "python", "mysql-workbench", "borland-workbench"):
        name = f"agentlinux-{utility}.desktop"
        files.append((development / name, Path("usr/share/applications") / name, 0o644))
    files.append((development / "install", Path("usr/local/libexec/agentlinux-install-development"), 0o755))
    files.append((development / "mysql-local.cnf", Path("etc/mysql/conf.d/99-agentlinux-local.cnf"), 0o644))
    for suffix in ("service", "timer"):
        name = f"agentlinux-development.{suffix}"
        files.append((development / name, Path("etc/systemd/system") / name, 0o644))
    for package in [package_index, *packages]:
        files.append((package, Path("usr/local/share/agentlinux-development/packages") / package.name, 0o644))

if args.opencut_deb:
    opencut = Path(__file__).resolve().parents[1] / "opencut"
    files.extend([
        (args.opencut_deb, Path("usr/local/share/agentlinux-development/opencut.deb"), 0o644),
        (args.opencut_mcp, Path("usr/local/libexec/agentlinux-opencut-mcp"), 0o755),
        (opencut / "opencut-mcp", Path("usr/local/bin/agentlinux-opencut-mcp"), 0o755),
    ])

for directory in ("taskbar-zh", "explorer-zh", "shell-zh", "appwiz-zh", "wizard97-zh", "taskmgr-zh", "taskmgr-en"):
    for resource in Path(__file__).with_name(directory).glob("*.ui"):
        files.append((resource, user_assets / directory / resource.name, 0o644))

network_zh = Path(__file__).with_name("network-zh")
files.extend([
    (network_zh / "nm-applet.mo", Path("usr/share/locale-langpack/zh_CN/LC_MESSAGES/nm-applet.mo"), 0o644),
    (network_zh / "copyright", Path("usr/share/doc/agentlinux-network-zh/copyright"), 0o644),
])

boot_theme = Path("usr/share/plymouth/themes/agentlinux-xp")
for resource in Path(__file__).with_name("boot").joinpath("theme").iterdir():
    files.append((resource, boot_theme / resource.name, 0o644))

archives = []
for package in ("gparted", "gparted-common", "libparted-fs-resize0t64",
                "exo-utils", "libexo-2-0", "libexo-common", "xfce4-helpers", "xfce4-settings",
                "python3-packaging", "xfwm4", "xfconf", "libxfconf-0-3", "libgarcon-common", "libgarcon-1-0", "libgarcon-gtk3-1-0",
                "libxfce4ui-2-0", "libxfce4ui-common", "libxfce4util7", "libxfce4util-common"):
    archive = args.debs.parent / "ubuntu-debs" / (package + ".deb")
    archives.append(archive)

for package in ("wintc-taskband", "wintc-notepad", "wintc-taskmgr", "wintc-explorer", "wintc-shell-run", "wintc-cpl-desk", "libwintc-wizard97",
                "wintc-sound-theme-xp", "wintc-cursor-theme-standard-with-shadow", "wintc-cursor-theme-standard-no-shadow",
                "libwintc-exec", "libwintc-shelldpa", "libwintc-shellext", "libwintc-sndapi",
                "libwintc-syscfg", "libwintc-registry", "libwintc-shell", "wintc-regsvc", "wintc-icon-theme-luna", "wintc-theme-luna-blue", "wintc-logonui",
                "libwintc-comctl", "libwintc-comgtk", "libwintc-msgina", "libwintc-shlang",
                "libwintc-shcommon", "libwintc-winbrand"):
    archives.append(args.debs / (package + ".deb"))

archives.append(args.components / "wintc-cpl-appwiz.deb")
archives.append(args.components / "ukui-media_3.1.1.2-1+agentlinux1_amd64.deb")

for archive in archives:
    subprocess.run(["dpkg-deb", "--extract", archive, args.overlay], check=True)
    files.append((archive, Path("usr/local/share/agentlinux-xp/packages") / archive.name, 0o644))
files.extend([
    (Path(__file__).with_name("normalize-gtk3-theme"), Path("usr/local/libexec/agentlinux-xp-normalize-gtk3-theme"), 0o755),
    (Path(__file__).with_name("register-packages"), Path("usr/local/libexec/agentlinux-xp-register-packages"), 0o755),
    (Path(__file__).with_name("register-packages.service"), Path("etc/systemd/system/agentlinux-xp-packages.service"), 0o644),
])

# The Ubuntu base aliases /lib to /usr/lib. A real /lib directory in the
# upper SquashFS would hide that link, including the display-manager unit.
legacy_lib = args.overlay / "lib"
if legacy_lib.is_dir() and not legacy_lib.is_symlink():
    shutil.copytree(legacy_lib, args.overlay / "usr/lib", symlinks=True, dirs_exist_ok=True)
    shutil.rmtree(legacy_lib)

# WinTC references GTK touch handles and slider images supplied by the Kylin base.
theme_assets = args.overlay / "usr/share/themes/Windows XP style (Blue)/gtk-3.0/assets"
subprocess.run([Path(__file__).with_name("normalize-gtk3-theme"), args.overlay], check=True)
gtk4_theme = theme_assets.parents[1] / "gtk-4.0"
gtk4_theme.mkdir(parents=True, exist_ok=True)
shutil.copyfile(Path(__file__).with_name("gtk4") / "gtk.css", gtk4_theme / "gtk.css")
gtk2_resources = Path(__file__).with_name("gtk2-resources")
for resource in gtk2_resources.rglob("*"):
    target = theme_assets.parents[1] / resource.relative_to(gtk2_resources)
    if resource.is_dir():
        target.mkdir(parents=True, exist_ok=True)
    elif resource.is_symlink():
        if not target.is_symlink() or target.readlink() != resource.readlink():
            target.unlink(missing_ok=True)
            target.symlink_to(resource.readlink())
    else:
        shutil.copyfile(resource, target)
if not theme_assets.exists() and not theme_assets.is_symlink():
    theme_assets.symlink_to("../../ukui/gtk-3.0/assets", target_is_directory=True)

for source, relative, mode in files:
    target = args.overlay / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.resolve() != target.resolve():
        shutil.copyfile(source, target)
    target.chmod(mode)

# Keep dpkg's record for the rebuilt library consistent in Live and installed systems.
library = Path("usr/lib/x86_64-linux-gnu/libpeony.so.3.2.2")
manifest = "libpeony3t64.md5sums"
entries = (args.components / manifest).read_text().splitlines()
matching = [i for i, line in enumerate(entries) if line.split(maxsplit=1)[-1] == str(library)]
if len(matching) != 1:
    parser.error(f"{manifest} must contain exactly one entry for {library}")
checksum = hashlib.md5((args.overlay / library).read_bytes()).hexdigest()
entries[matching[0]] = f"{checksum}  {library}"
record = args.overlay / "var/lib/dpkg/info" / manifest
record.parent.mkdir(parents=True, exist_ok=True)
record.write_text("\n".join(entries) + "\n")

commands = {"run": "run-dialog.sh", "exo-open": "menu-open.sh", "system-config-printer": "printers.py", "wintc-exitwin": "session-dialog.py",
            "xfce4-settings-manager": "control-panel.py"}
links = {user_assets / "menu-commands" / name: "../" + script for name, script in commands.items()}
for name in ("control", "control.exe", "cmd", "cmd.exe", "calc", "calc.exe", "explorer.exe", "notepad.exe", "taskmgr.exe", "winver", "fsmgmt.msc", "diskmgmt.msc", "devmgmt.msc", "sysdm.cpl",
             "mmsys.cpl", "powercfg.cpl", "main.cpl", "ncpa.cpl", "timedate.cpl", "nusrmgr.cpl",
             "desk.cpl", "appwiz.cpl", "access.cpl", "intl.cpl"):
    links[Path("etc/skel/.local/bin") / name] = "../share/agentlinux-xp/control-command.sh"
links[Path("etc/skel/.local/bin/taskmgr")] = "../share/agentlinux-xp/task-manager.sh"
links[Path("etc/skel/.local/bin/notepad")] = "../share/agentlinux-xp/notepad"
links[Path("etc/systemd/system/multi-user.target.wants/agentlinux-xp-packages.service")] = "../agentlinux-xp-packages.service"
links[Path("etc/alternatives/default.plymouth")] = "/" + str(boot_theme / "agentlinux-xp.plymouth")
if args.development_packages:
    links[Path("etc/systemd/system/timers.target.wants/agentlinux-development.timer")] = "../agentlinux-development.timer"
for relative, destination in links.items():
    link = args.overlay / relative
    link.parent.mkdir(parents=True, exist_ok=True)
    if link.is_symlink():
        link.unlink()
    link.symlink_to(destination)
