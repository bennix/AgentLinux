"""Create and test MySQL-compatible per-user unixODBC data sources."""
from contextlib import closing
import fcntl
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from threading import Thread

from gi.repository import GLib, Gtk

EXAMPLE = {
    "Server": "127.0.0.1", "Database": "agentlinux_sample",
    "User": "agentlinux_demo", "Password": "AgentLinux-demo-2026!", "Port": "3306",
}
EXAMPLE_DSN = "AgentLinuxDemo"


def dsn_path():
    return Path.home() / os.environ.get("ODBCINI", ".odbc.ini")


def save_dsn(name, fields):
    path = dsn_path().resolve()
    with path.with_name(path.name + ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        original = path.read_bytes() if path.exists() else b""
        sections = re.findall(rb"^\s*\[([^\]\r\n]+)\]", original, flags=re.MULTILINE)
        if name.casefold().encode() in (section.strip().lower() for section in sections):
            raise FileExistsError(name)
        content = original.rstrip(b"\n") + (b"\n\n" if original else b"")
        content += (f"[{name}]\n" + "".join(f"{key}={value}\n" for key, value in fields.items())).encode()
        with NamedTemporaryFile(dir=path.parent, delete=False) as file:
            try:
                file.write(content)
                file.flush()
                os.fsync(file.fileno())
                os.replace(file.name, path)
            finally:
                Path(file.name).unlink(missing_ok=True)


def connect_fields(fields):
    import pyodbc
    attributes = {"User": "UID", "Password": "PWD"}
    connection_string = ";".join(
        attributes.get(key, key) + "={" + value.replace("}", "}}") + "}"
        for key, value in fields.items()
    )
    with closing(pyodbc.connect(connection_string, readonly=True, timeout=5)) as connection:
        connection.timeout = 8
        query = "SELECT name FROM projects WHERE id = 1" if fields["Database"] == EXAMPLE["Database"] else "SELECT 1"
        result = connection.cursor().execute(query).fetchone()
        if not result:
            raise ValueError("Verification query returned no data")
        return result[0]


def open_wizard(parent, tr, saved):
    import pyodbc

    wizard = Gtk.Assistant(transient_for=parent, modal=True)
    wizard.set_title(tr("New ODBC Data Source", "新建 ODBC 数据源"))
    wizard.set_default_size(660, 465)
    grid = Gtk.Grid(column_spacing=12, row_spacing=8, margin=16)
    review = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin=16)
    for page, title, kind in (
        (grid, tr("Connection Settings", "连接设置"), Gtk.AssistantPageType.INTRO),
        (review, tr("Test and Save", "测试并保存"), Gtk.AssistantPageType.CONFIRM),
    ):
        wizard.append_page(page)
        wizard.set_page_title(page, title)
        wizard.set_page_type(page, kind)
    wizard.connect("cancel", lambda _: wizard.destroy())
    wizard.connect("close", lambda _: wizard.destroy())

    drivers = Gtk.ComboBoxText()
    for driver in pyodbc.drivers():
        if "mysql" in driver.lower() or "mariadb" in driver.lower():
            drivers.append_text(driver)
    drivers.set_active(0)
    spin = Gtk.SpinButton.new_with_range(1, 65535, 1)
    spin.set_value(3306)
    widgets = {
        "Name": Gtk.Entry(text=EXAMPLE_DSN), "Driver": drivers,
        "Server": Gtk.Entry(text=EXAMPLE["Server"]), "Port": spin,
        "Database": Gtk.Entry(text=EXAMPLE["Database"]), "User": Gtk.Entry(text=EXAMPLE["User"]),
        "Password": Gtk.Entry(text=EXAMPLE["Password"], visibility=False),
    }
    labels = (tr("Data source name", "数据源名称"), tr("Driver", "驱动"), tr("Server", "服务器"),
              tr("Port", "端口"), tr("Database", "数据库"), tr("User", "账号"), tr("Password", "密码"))
    for row, (label, widget) in enumerate(zip(labels, widgets.values())):
        caption = Gtk.Label.new_with_mnemonic(label)
        caption.set_xalign(0)
        caption.set_mnemonic_widget(widget)
        widget.get_accessible().set_name(label)
        widget.set_hexpand(True)
        grid.attach(caption, 0, row, 1, 1)
        grid.attach(widget, 1, row, 1, 1)
    guide = Gtk.Label(xalign=0, wrap=True)
    grid.attach(guide, 0, len(widgets), 2, 1)
    summary = Gtk.Label(xalign=0, wrap=True)
    review.pack_start(summary, False, False, 0)
    remember = Gtk.CheckButton(label=tr("Save password in my local DSN file", "将密码保存到本机用户数据源文件"))
    remember.set_tooltip_text(tr("The DSN file stores the password as plain text and is readable by your account.",
                                 "数据源文件以明文保存密码，仅当前账户可读。"))
    review.pack_start(remember, False, False, 0)
    test = Gtk.Button(label=tr("Test Connection", "测试连接"))
    review.pack_start(test, False, False, 0)
    feedback = Gtk.Label(xalign=0, wrap=True)
    review.pack_start(feedback, False, False, 0)

    def values():
        return {key: (drivers.get_active_text() or "") if key == "Driver" else
                str(spin.get_value_as_int()) if key == "Port" else
                widget.get_text() if key == "Password" else widget.get_text().strip()
                for key, widget in widgets.items()}

    def validate(*_):
        data = values()
        name = data["Name"]
        valid = re.fullmatch(r"[A-Za-z0-9_. -]{1,64}", name) and all(data[k] for k in ("Driver", "Server", "Database", "User"))
        safe = all(not any(char in value for char in ("\r", "\n", "\0"))
                   for value in data.values())
        exists = name.casefold() in {dsn.casefold() for dsn in pyodbc.dataSources()}
        message = tr("The form is prefilled for the local read-only MySQL sample.",
                     "已预填本机只读 MySQL 示例库的连接信息。")
        if exists:
            message = tr("This data source already exists. Choose a different name.",
                         "此数据源已存在，请换一个名称。")
        wizard.set_page_complete(grid, bool(valid and safe and not exists))
        guide.set_text(message)

    for key, widget in widgets.items():
        widget.connect("value-changed" if key == "Port" else "changed", validate)

    def prepare(_, page):
        if page != review:
            return
        data = values()
        summary.set_text(f'{data["Name"]}\n{data["Server"]}:{data["Port"]} / {data["Database"]}')
        remember.set_active(False)
        remember.set_visible(not all(data[key] == value for key, value in EXAMPLE.items()))
        wizard.set_page_complete(review, False)
        finish_test()

    def finish_test(*_):
        feedback.set_text(tr("Test the connection before saving.", "请先测试连接，再保存。"))
        test.set_sensitive(True)
        return GLib.SOURCE_REMOVE

    def test_connection(_):
        data = values()
        data.pop("Name")
        test.set_sensitive(False)
        feedback.set_text(tr("Testing connection…", "正在测试连接…"))

        def finish(value):
            if wizard.get_mapped() and wizard.get_current_page() == 1 and all(values()[k] == v for k, v in data.items()):
                test.set_sensitive(True)
                if value is not None:
                    feedback.set_text(tr("Connection succeeded. Verification result: ", "连接成功。验证结果：") + str(value))
                    wizard.set_page_complete(review, True)
                else:
                    feedback.set_text(tr("Connection failed. Check the service, driver and credentials.",
                                         "连接失败，请检查服务、驱动和账号密码。"))
                    wizard.set_page_complete(review, False)
            return GLib.SOURCE_REMOVE

        def probe():
            try:
                value = connect_fields(data)
            except (ValueError, pyodbc.Error):
                value = None
            GLib.idle_add(finish, value)

        Thread(target=probe, daemon=True).start()

    def apply(_):
        data = values()
        name = data.pop("Name")
        if not remember.get_active() and not all(data[key] == value for key, value in EXAMPLE.items()):
            data.pop("Password")
        try:
            save_dsn(name, data)
        except OSError:
            feedback.set_text(tr("Could not save the data source. Check its name and file permissions.",
                                 "无法保存数据源，请检查名称和文件权限。"))
            return
        def finish_save():
            wizard.destroy()
            saved(name)
            parent.present()
            return GLib.SOURCE_REMOVE

        GLib.idle_add(finish_save)

    wizard.connect("prepare", prepare)
    wizard.connect("apply", apply)
    test.connect("clicked", test_connection)
    validate()
    wizard.show_all()
