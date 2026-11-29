#!/usr/bin/python3
"""MySQL table browser and SQL editor."""
import sys
from threading import Thread

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

sys.path.insert(0, "/usr/local/lib/zenmux")
from development import status
from mysql_workbench import SAMPLE, SAMPLE_SQL, query

zh = GLib.get_language_names()[0].startswith("zh")


def tr(en, cn):
    return cn if zh else en


window = Gtk.Window(title=tr("MySQL Workbench", "MySQL SQL 工作台"))
window.set_default_size(940, 600)
window.connect("destroy", Gtk.main_quit)
layout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, border_width=12)
window.add(layout)
toolbar = Gtk.Box(spacing=8)
layout.pack_start(toolbar, False, False, 0)
source = Gtk.ComboBoxText()
source.get_accessible().set_name(tr("Database connection", "数据库连接"))
source.append(SAMPLE, tr("Local MySQL sample", "本机 MySQL 示例库"))
for name, driver in sorted(status().get("odbc_sources", {}).items()):
    if name != SAMPLE and any(product in driver.lower() for product in ("mysql", "mariadb")):
        source.append(name, name)
source.set_active(0)
toolbar.pack_start(source, True, True, 0)
refresh = Gtk.Button(label=tr("Browse Tables", "浏览数据表"))
execute = Gtk.Button(label=tr("Run SQL", "执行 SQL"))
for widget in (refresh, execute):
    toolbar.pack_start(widget, False, False, 0)
main = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
layout.pack_start(main, True, True, 0)
tables = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
tables.get_accessible().set_name(tr("Tables", "数据表"))
sidebar = Gtk.ScrolledWindow()
sidebar.set_min_content_width(175)
sidebar.add(tables)
main.pack1(sidebar, False, False)
right = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL)
main.pack2(right, True, False)
editor = Gtk.TextView(monospace=True, left_margin=8, top_margin=8)
editor.get_accessible().set_name(tr("SQL editor", "SQL 编辑器"))
editor.get_buffer().set_text(SAMPLE_SQL)
entry = Gtk.ScrolledWindow()
entry.add(editor)
right.pack1(entry, True, True)
results = Gtk.TreeView()
results.get_accessible().set_name(tr("Query results", "查询结果"))
scroller = Gtk.ScrolledWindow()
scroller.add(results)
right.pack2(scroller, True, True)
notice = Gtk.Label(label=tr("Read-only queries. Double-click a table to preview its rows.",
                            "查询为只读。双击数据表可预览记录。"), xalign=0, selectable=True)
layout.pack_end(notice, False, False, 0)


def run(sql, callback):
    selected = source.get_active_id()
    for control in (source, refresh, execute):
        control.set_sensitive(False)
    notice.set_text(tr("Running…", "正在执行…"))

    def deliver(data, error):
        for control in (source, refresh, execute):
            control.set_sensitive(True)
        if error:
            notice.set_text(error)
        else:
            callback(data)
        return GLib.SOURCE_REMOVE

    def worker():
        try:
            data = query(selected, sql)
        except ValueError as error:
            GLib.idle_add(deliver, None, str(error))
        except Exception:
            GLib.idle_add(deliver, None, tr("Query failed. Check the connection and SQL.",
                                           "查询失败，请检查连接和 SQL。"))
        else:
            GLib.idle_add(deliver, data, None)

    Thread(target=worker, daemon=True).start()


def show_tables(data):
    for row in tables.get_children():
        row.destroy()
    for record in data["rows"]:
        tables.add(Gtk.Label(label=str(record[0]), xalign=0, margin=6))
    tables.show_all()
    notice.set_text(tr("Tables loaded.", "数据表已加载。"))


def show_results(data):
    for column in results.get_columns():
        results.remove_column(column)
    model = Gtk.ListStore(*([str] * len(data["columns"])))
    for row in data["rows"]:
        model.append([str(value) if value is not None else "NULL" for value in row])
    results.set_model(model)
    for index, name in enumerate(data["columns"]):
        column = Gtk.TreeViewColumn(name, Gtk.CellRendererText(), text=index)
        column.set_resizable(True)
        results.append_column(column)
    notice.set_text((tr("Showing the first 200 rows.", "显示前 200 行。") if data["truncated"] else
                     tr("{} rows returned.", "返回 {} 行。").format(len(data["rows"]))))


def execute_sql(_button):
    buffer = editor.get_buffer()
    run(buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), False), show_results)


def preview(_list, row):
    if not execute.get_sensitive():
        return
    table = row.get_child().get_text().replace("`", "``")
    sql = f"SELECT * FROM `{table}` LIMIT 50"
    editor.get_buffer().set_text(sql)
    run(sql, show_results)


execute.connect("clicked", execute_sql)
refresh.connect("clicked", lambda _: run("SHOW FULL TABLES", show_tables))
tables.connect("row-activated", preview)
window.show_all()
Gtk.main()
