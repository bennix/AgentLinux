#!/usr/bin/python3
"""MySQL object browser and tabbed query editor."""
import csv
from pathlib import Path
import sys
from threading import Thread

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

sys.path.insert(0, "/usr/local/lib/zenmux")
from development import status
from mysql_workbench import SAMPLE, SAMPLE_SQL, databases, describe, identifier, objects, query, read
from mysql_ai import open_dialog

zh = GLib.get_language_names()[0].startswith("zh")


def tr(en, cn):
    return cn if zh else en


def scroll(widget):
    view = Gtk.ScrolledWindow()
    view.add(widget)
    return view


def result_grid(grid, data):
    for column in grid.get_columns():
        grid.remove_column(column)
    model = Gtk.ListStore(*([str] * len(data["columns"])))
    for row in data["rows"]:
        model.append(["NULL" if value is None else str(value) for value in row])
    grid.set_model(model)
    for index, name in enumerate(data["columns"]):
        column = Gtk.TreeViewColumn(name, Gtk.CellRendererText(), text=index)
        column.set_resizable(True)
        column.set_sort_column_id(index)
        grid.append_column(column)


class Workbench:
    def __init__(self):
        self.window = Gtk.Window(title=tr("MySQL Workbench", "MySQL 工作台"), default_width=1120, default_height=690)
        self.window.connect("destroy", Gtk.main_quit)
        layout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, border_width=12)
        self.window.add(layout)
        toolbar = Gtk.Box(spacing=8)
        layout.pack_start(toolbar, False, False, 0)
        self.source = Gtk.ComboBoxText()
        self.source.get_accessible().set_name(tr("Database connection", "数据库连接"))
        toolbar.pack_start(self.source, True, True, 0)
        for en, cn, callback in (
            ("ODBC Data Sources…", "ODBC 数据源…", self.manage_connections),
            ("Refresh Connections", "刷新连接", self.load_connections),
            ("New Query", "新建查询", self.new_query),
            ("Open SQL…", "打开 SQL…", self.open_sql),
            ("Database AI…", "数据库 AI…", lambda button: GLib.idle_add(self.open_ai, button)),
        ):
            self.button(toolbar, tr(en, cn), callback)
        main = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL, position=265)
        layout.pack_start(main, True, True, 0)
        browser = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_end=8)
        main.pack1(browser, False, False)
        self.database = Gtk.ComboBoxText()
        self.database.get_accessible().set_name(tr("Database", "数据库"))
        browser.pack_start(self.database, False, False, 0)
        self.search = Gtk.SearchEntry(placeholder_text=tr("Filter tables and views", "筛选表和视图"))
        self.search.connect("search-changed", lambda _: self.object_list.invalidate_filter())
        browser.pack_start(self.search, False, False, 0)
        self.object_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.object_list.get_accessible().set_name(tr("Tables and views", "表和视图"))
        self.object_list.set_filter_func(lambda row: self.search.get_text().casefold() in row.object_name.casefold())
        self.object_list.connect("row-activated", self.open_data)
        browser.pack_start(scroll(self.object_list), True, True, 0)
        self.button(browser, tr("Browse Tables", "浏览数据表"), self.load_objects)
        self.button(browser, tr("Table Structure", "表结构"), self.open_structure)
        self.tabs = Gtk.Notebook(scrollable=True)
        main.pack2(self.tabs, True, False)
        self.notice = Gtk.Label(xalign=0, selectable=True, wrap=True)
        layout.pack_end(self.notice, False, False, 0)
        self.source.connect("changed", self.load_databases)
        self.database.connect("changed", self.load_objects)
        self.window.show_all()
        self.load_connections()
        self.new_query()

    @staticmethod
    def button(box, label, callback):
        button = Gtk.Button(label=label)
        button.connect("clicked", callback)
        box.pack_start(button, False, False, 0)
        return button

    def open_ai(self, _):
        page = self.tabs.get_nth_page(self.tabs.get_current_page())
        if page is not None and hasattr(page, "query_context"):
            source, database, selected_sql = page.query_context
            if not database and self.source.get_active_id() == source:
                database = self.database.get_active_text()
            row = self.object_list.get_selected_row() if self.selection() == (source, database) else None
            sql = selected_sql()
        else:
            source, database = self.selection()
            row = self.object_list.get_selected_row()
            sql = ""
        open_dialog(self.window, tr, source, database, row.object_name if row else None, sql, self.notice,
                    lambda draft, connection, schema: self.new_query(
                        text=draft, title=tr("AI Draft", "AI 草稿"), context=(connection, schema)), result_grid)

    def manage_connections(self, _):
        import subprocess
        try:
            subprocess.Popen(["gtk-launch", "agentlinux-odbc"])
        except OSError:
            self.notice.set_text(tr("Unable to open ODBC settings.", "无法打开 ODBC 设置。"))

    def load_connections(self, *_):
        previous = self.source.get_active_id()
        self.source.remove_all()
        self.source.append(SAMPLE, tr("Local MySQL sample", "本机 MySQL 示例库"))
        for name, driver in sorted(status().get("odbc_sources", {}).items()):
            if name != SAMPLE and any(product in driver.lower() for product in ("mysql", "mariadb")):
                self.source.append(name, name)
        if not previous or not self.source.set_active_id(previous):
            self.source.set_active(0)

    def background(self, work, done, valid=lambda: True, failed=lambda: None):
        self.notice.set_text(tr("Running…", "正在执行…"))

        def deliver(data, error):
            if self.window.get_mapped() and valid():
                if error:
                    self.notice.set_text(error)
                    failed()
                else:
                    done(data)
            return GLib.SOURCE_REMOVE

        def worker():
            try:
                result = work()
            except ValueError as error:
                GLib.idle_add(deliver, None, str(error))
            except Exception as error:
                # Show the database error code without exposing connection details.
                code = error.args[0] if error.args else ""
                suffix = f" ({code})" if isinstance(code, int) or (isinstance(code, str) and code.isalnum() and len(code) == 5) else ""
                GLib.idle_add(deliver, None, tr("Query failed. Check the connection and SQL.",
                                               "查询失败，请检查连接和 SQL。") + suffix)
            else:
                GLib.idle_add(deliver, result, None)

        Thread(target=worker, daemon=True).start()

    def selection(self):
        return self.source.get_active_id(), self.database.get_active_text()

    def load_databases(self, *_):
        source = self.source.get_active_id()
        self.database.remove_all()
        self.clear_objects()
        if not source:
            return

        def loaded(data):
            names = [str(row[0]) for row in data["rows"]]
            for name in names:
                self.database.append_text(name)
            preferred = "agentlinux_sample" if source == SAMPLE else next(
                (name for name in names if name not in {"information_schema", "mysql", "performance_schema", "sys"}), "")
            if names:
                self.database.set_active(names.index(preferred) if preferred in names else 0)
            else:
                self.notice.set_text(tr("No databases available.", "没有可用数据库。"))

        self.background(lambda: databases(source), loaded, lambda: self.source.get_active_id() == source)

    def clear_objects(self):
        for row in self.object_list.get_children():
            row.destroy()

    def load_objects(self, *_):
        source, db = self.selection()
        self.clear_objects()
        if not source or not db:
            return

        def loaded(data):
            self.clear_objects()
            for name, kind in data["rows"]:
                row = Gtk.ListBoxRow()
                row.object_name = str(name)
                display = Gtk.Box(spacing=6, margin=5)
                display.pack_start(Gtk.Image.new_from_icon_name(
                    "view-list-symbolic" if kind == "VIEW" else "x-office-spreadsheet-symbolic",
                    Gtk.IconSize.MENU), False, False, 0)
                display.pack_start(Gtk.Label(label=str(name), xalign=0), False, False, 0)
                type_label = Gtk.Label(label=tr("View", "视图") if kind == "VIEW" else tr("Table", "表"), xalign=1)
                type_label.get_style_context().add_class("dim-label")
                display.pack_end(type_label, False, False, 0)
                row.add(display)
                self.object_list.add(row)
            self.object_list.show_all()
            count = len(data["rows"])
            note = tr("Showing the first 200 objects.", "显示前 200 个对象。") if data["truncated"] else tr("{} objects loaded.", "已加载 {} 个对象。").format(count)
            self.notice.set_text(note)

        self.background(lambda: objects(source, db), loaded, lambda: self.selection() == (source, db))

    def tab(self, page, title):
        label = Gtk.Box(spacing=5)
        label.pack_start(Gtk.Label(label=title), True, True, 0)
        close = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU)
        close.set_relief(Gtk.ReliefStyle.NONE)
        close.set_tooltip_text(tr("Close Tab", "关闭标签页"))
        close.connect("clicked", lambda _: page.destroy())
        label.pack_end(close, False, False, 0)
        label.show_all()
        self.tabs.append_page(page, label)
        page.show_all()
        self.tabs.set_current_page(-1)

    def new_query(self, _=None, text=None, title=None, preview_sql=False, context=None):
        source, db = context or self.selection()
        if not source:
            return
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin=6)
        bar = Gtk.Box(spacing=6)
        page.pack_start(bar, False, False, 0)
        bar.pack_start(Gtk.Label(label=f"{source}" + (f" / {db}" if db else "")), True, True, 0)
        editor = Gtk.TextView(monospace=True, left_margin=8, top_margin=8)
        editor.get_accessible().set_name(tr("SQL editor", "SQL 编辑器"))
        buffer = editor.get_buffer()
        buffer.set_text(text if text is not None else SAMPLE_SQL if source == SAMPLE else "")
        pane = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL, position=195)
        pane.pack1(scroll(editor), False, True)
        grid = Gtk.TreeView()
        grid.get_accessible().set_name(tr("Query results", "查询结果"))
        pane.pack2(scroll(grid), True, True)
        page.pack_start(pane, True, True, 0)
        result = None

        def sql():
            return buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False)

        def done(data):
            nonlocal result
            result = data
            result_grid(grid, data)
            export.set_sensitive(True)
            execute.set_sensitive(True)
            self.notice.set_text(tr("Showing the first 200 rows.", "显示前 200 行。") if data["truncated"]
                                 else tr("{} rows returned.", "返回 {} 行。").format(len(data["rows"])))

        def run(_, trusted=False):
            statement = sql()
            execute.set_sensitive(False)
            self.background(lambda: read(source, statement, db) if trusted else query(source, statement, db), done,
                            lambda: bool(page.get_parent()), lambda: execute.set_sensitive(True))

        page.query_context = (source, db, sql)
        execute = self.button(bar, tr("Run SQL", "执行 SQL"), run)
        self.button(bar, tr("Save SQL…", "保存 SQL…"), lambda _: self.save_sql(sql()))
        export = self.button(bar, tr("Export CSV…", "导出 CSV…"), lambda _: self.export_csv(result))
        export.set_sensitive(False)
        self.tab(page, title or tr("Query", "查询"))
        if preview_sql:
            run(None, trusted=True)
        else:
            editor.grab_focus()

    def open_data(self, _, row):
        _, db = self.selection()
        stmt = f"SELECT * FROM {identifier(db)}.{identifier(row.object_name)} LIMIT 50"
        self.new_query(text=stmt, title=row.object_name, preview_sql=True)

    def open_structure(self, _):
        row = self.object_list.get_selected_row()
        source, db = self.selection()
        if not row or not source or not db:
            self.notice.set_text(tr("Select a table or view first.", "请先选择表或视图。"))
            return
        name = row.object_name

        def loaded(data):
            detail = Gtk.Notebook()
            for key, label in (("columns", tr("Columns", "字段")), ("indexes", tr("Indexes", "索引")),
                               ("relationships", tr("Relationships", "外键关系"))):
                grid = Gtk.TreeView()
                result_grid(grid, data[key])
                detail.append_page(scroll(grid), Gtk.Label(label=label))
            self.tab(detail, name + tr(" · Structure", " · 表结构"))
            self.notice.set_text(tr("Structure loaded.", "表结构已加载。"))

        self.background(lambda: describe(source, db, name), loaded)

    def choose(self, title, action, filename=None):
        dialog = Gtk.FileChooserDialog(title=title, transient_for=self.window, action=action)
        dialog.add_buttons(tr("Cancel", "取消"), Gtk.ResponseType.CANCEL,
                           tr("Save", "保存") if filename else tr("Open", "打开"), Gtk.ResponseType.ACCEPT)
        if filename:
            dialog.set_current_name(filename)
            dialog.set_do_overwrite_confirmation(True)
        path = Path(dialog.get_filename()) if dialog.run() == Gtk.ResponseType.ACCEPT else None
        dialog.destroy()
        return path

    def open_sql(self, _):
        path = self.choose(tr("Open SQL", "打开 SQL"), Gtk.FileChooserAction.OPEN)
        if path is None:
            return
        try:
            with path.open("rb") as stream:
                raw = stream.read(32769)
            if len(raw) > 32768:
                raise ValueError
            text = raw.decode("utf-8-sig")
        except (OSError, ValueError):
            self.notice.set_text(tr("Open a UTF-8 SQL file of up to 32 KiB.", "请选择不超过 32 KiB 的 UTF-8 SQL 文件。"))
            return
        self.new_query(text=text, title=path.name)

    def save_sql(self, sql):
        target = self.choose(tr("Save SQL", "保存 SQL"), Gtk.FileChooserAction.SAVE, "query.sql")
        if target:
            try:
                target.write_text(sql, encoding="utf-8")
            except OSError:
                self.notice.set_text(tr("Unable to save SQL.", "无法保存 SQL。"))

    def export_csv(self, data):
        if data is None:
            return
        target = self.choose(tr("Export Results", "导出结果"), Gtk.FileChooserAction.SAVE, "results.csv")
        if target:
            try:
                write_csv(target, data)
                self.notice.set_text(tr("Results exported.", "已导出查询结果。"))
            except OSError:
                self.notice.set_text(tr("Unable to export results.", "无法导出查询结果。"))


def write_csv(target, data):
    def cell(value):
        if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
        return value

    with target.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow([cell(value) for value in data["columns"]])
        writer.writerows([cell(value) for value in row] for row in data["rows"])


if __name__ == "__main__":
    Workbench()
    Gtk.main()
