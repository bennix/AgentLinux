#!/usr/bin/python3
"""Database and development tools for the desktop control panel."""
import getpass
import shutil
import subprocess
import sys
from threading import Thread

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

sys.path.insert(0, "/usr/local/lib/zenmux")
from development import connect, status
from odbc_wizard import EXAMPLE, connect_fields, dsn_path, open_wizard

mode = sys.argv[1]
zh = GLib.get_language_names()[0].startswith("zh")


def tr(en, cn):
    return cn if zh else en


titles = {"odbc": tr("ODBC Data Sources", "ODBC 数据源"),
          "mysql": tr("MySQL Administration", "MySQL 管理"),
          "python": tr("Python and Development", "Python 与开发工具")}
window = Gtk.Window(title=titles[mode])
window.set_default_size(610, 310)
window.set_border_width(16)
window.connect("destroy", Gtk.main_quit)
box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
window.add(box)
output = Gtk.Label(xalign=0, selectable=True, wrap=True)
box.pack_start(output, False, False, 0)
result = Gtk.Label(xalign=0, wrap=True)
box.pack_end(result, False, False, 0)
buttons = Gtk.Box(spacing=8)
box.pack_end(buttons, False, False, 0)


def report(message):
    result.set_text(message)
    return GLib.SOURCE_REMOVE


def button(label, callback):
    widget = Gtk.Button(label=label)
    widget.connect("clicked", callback)
    buttons.pack_start(widget, False, False, 0)
    return widget


def run_command(*args):
    try:
        subprocess.Popen(args, start_new_session=True)
        report("")
    except OSError:
        report(tr("Could not open the requested tool.", "无法打开所选工具。"))


def edit_dsn(_button):
    path = dsn_path()
    try:
        path.touch(mode=0o600, exist_ok=True)
    except OSError:
        report(tr("Could not open the user DSN file.", "无法打开用户数据源配置文件。"))
        return
    editor = shutil.which("pluma") or shutil.which("mousepad") or "xdg-open"
    run_command(editor, str(path))


def test_dsn(widget):
    name = sources.get_active_text()
    if not name:
        return
    widget.set_sensitive(False)
    report(tr("Testing connection…", "正在测试连接…"))

    def finish(message):
        widget.set_sensitive(bool(sources.get_active_text()))
        return report(message)

    def probe():
        try:
            with connect(name) as connection:
                connection.cursor().execute("SELECT 1").fetchone()
            message = tr("Connection succeeded.", "连接成功。")
        except ValueError:
            message = tr("Connection failed. Check the DSN and credentials.", "连接失败，请检查数据源和凭据。")
        GLib.idle_add(finish, message)

    Thread(target=probe, daemon=True).start()


def refresh(_button=None):
    info = status()
    if mode == "odbc":
        selected = sources.get_active_text()
        sources.remove_all()
        drivers = ", ".join(info.get("odbc_drivers", [])) or tr("None", "暂无")
        output.set_text(tr("Registered drivers: ", "已注册驱动：") + drivers + "\n" +
                        tr("Select a configured source or edit the user DSN file.",
                           "请选择已配置的数据源，或编辑用户数据源文件。"))
        for index, name in enumerate(sorted(info.get("odbc_sources", {}))):
            sources.append_text(name)
            if index == 0 or selected == name:
                sources.set_active(index)
        test.set_sensitive(sources.get_active() >= 0)
        add_source.set_sensitive(bool(info.get("odbc_drivers")))
    elif mode == "mysql":
        state = subprocess.run(["systemctl", "is-active", "mysql.service"], text=True,
                               capture_output=True, check=False, timeout=4).stdout.strip()
        version = subprocess.run(["mysql", "--version"], text=True,
                                 capture_output=True, timeout=4).stdout.strip() if shutil.which("mysql") else "—"
        output.set_text(tr("Service: ", "服务状态：") + (state or "unknown") + "\n" + version + "\n" +
                        tr("The client uses 127.0.0.1 and prompts for your MySQL password.",
                           "客户端连接 127.0.0.1，并在终端提示输入 MySQL 密码。"))
        client.set_sensitive(bool(shutil.which("mysql")))
        demo.set_sensitive(state == "active" and bool(info.get("odbc_drivers")))
    else:
        tools = ", ".join(tool for tool, available in info["commands"].items() if available)
        output.set_text("Python " + info["python"] + "\n" + tr("Installed tools: ", "已安装工具：") + tools)
    report("")


def new_data_source(_button):
    def saved(name):
        refresh()
        for index, value in enumerate(sorted(status().get("odbc_sources", {}))):
            if value == name:
                sources.set_active(index)
                break
        report(tr("Saved data source: ", "已保存数据源：") + name)

    open_wizard(window, tr, saved)


def verify_sample(widget):
    widget.set_sensitive(False)
    report(tr("Testing the sample…", "正在测试示例……"))

    def finish(message):
        widget.set_sensitive(True)
        return report(message)

    def probe():
        import pyodbc
        try:
            driver = next(name for name in pyodbc.drivers() if "mariadb" in name.lower() or "mysql" in name.lower())
            value = connect_fields({"Driver": driver, **EXAMPLE})
            message = tr("Example connected successfully: ", "示例库连接成功：") + str(value)
        except (StopIteration, ValueError, pyodbc.Error):
            message = tr("The local sample is unavailable. Check MySQL service status.", "本机示例库尚不可用，请检查 MySQL 服务状态。")
        GLib.idle_add(finish, message)

    Thread(target=probe, daemon=True).start()


if mode == "odbc":
    sources = Gtk.ComboBoxText()
    sources.get_accessible().set_name(tr("Data source", "数据源"))
    box.pack_start(sources, False, False, 0)
    add_source = button(tr("New Data Source…", "新建数据源…"), new_data_source)
    test = button(tr("Test Connection", "测试连接"), test_dsn)
    button(tr("Edit User DSNs", "编辑用户数据源"), edit_dsn)
elif mode == "mysql":
    username = Gtk.Entry(text=getpass.getuser())
    username.get_accessible().set_name(tr("MySQL user", "MySQL 用户"))
    box.pack_start(username, False, False, 0)
    button(tr("Open MySQL Workbench", "打开 MySQL 工作台"), lambda _: run_command("gtk-launch", "agentlinux-mysql-workbench"))
    demo = button(tr("Test Sample Connection", "测试示例连接"), verify_sample)
    client = button(tr("Open MySQL Client", "打开 MySQL 客户端"), lambda _:
                    run_command("mate-terminal", "--", "mysql", "--protocol=TCP", "--host=127.0.0.1",
                                "--user=" + username.get_text().strip(), "--password"))
else:
    button(tr("Open ZenCode", "打开 ZenCode"), lambda _: run_command("gtk-launch", "zcode"))
    button(tr("Open Python Console", "打开 Python 控制台"), lambda _:
           run_command("mate-terminal", "--", "python3"))
button(tr("Refresh", "刷新"), refresh)
refresh()
window.show_all()
Gtk.main()
