"""Graphical GDB session for native Linux executables."""
import ast
import json
import os
import pty
import re
import selectors
import shutil
import subprocess
from pathlib import Path
from threading import Thread
from time import monotonic

from gi.repository import GLib, Gtk

from borland_terminal import terminal_panel, Vte

MI_STRING = r'"(?:\\.|[^"\\])*"'


def decode(value):
    try:
        return ast.literal_eval(value)
    except (SyntaxError, ValueError):
        return value


def source_line(stop, source):
    line = re.search(r'(?:^|[,{])line="(\d+)"', stop)
    path = re.search(r'(?:^|[,{])fullname=(' + MI_STRING + ')', stop)
    if not line or not path:
        return None
    name = decode(path[1])
    if path[1].isascii():
        try:
            name = os.fsdecode(ast.literal_eval("b" + path[1]))
        except (SyntaxError, ValueError):
            pass
    if isinstance(name, str) and Path(name).resolve() == source.resolve():
        return int(line[1])
    return None


def add_watch_to_menu(view, menu, label, add):
    selection = view.get_buffer().get_selection_bounds()
    if not selection:
        return
    expression = view.get_buffer().get_text(*selection, True).strip()
    if not expression or "\n" in expression or len(expression) > 256:
        return
    item = Gtk.MenuItem(label=label)
    item.connect("activate", lambda _: add(expression))
    menu.prepend(item)
    item.show()


class Debugger:
    def __init__(self, executable, directory, tty="/dev/null"):
        gdb = shutil.which("gdb")
        if not gdb:
            raise ValueError("找不到 GDB / GDB is not installed")
        self.process = subprocess.Popen(
            [gdb, "--nx", "--quiet", "--interpreter=mi2", "--args", str(executable)],
            cwd=directory, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, start_new_session=True,
            env={**os.environ, "DEBUGINFOD_URLS": "", "LC_ALL": "C.UTF-8"},
        )
        self.reader = selectors.DefaultSelector()
        self.reader.register(self.process.stdout, selectors.EVENT_READ)
        self.pending = b""
        self.token = 0
        self.tty = tty

    def read(self, deadline):
        while b"\n" not in self.pending:
            remaining = None if deadline is None else max(0, deadline - monotonic())
            if not self.reader.select(remaining):
                raise TimeoutError("GDB 命令超时 / GDB command timed out")
            data = os.read(self.process.stdout.fileno(), 65536)
            if not data:
                raise EOFError("GDB 已退出 / GDB exited")
            self.pending += data
        line, self.pending = self.pending.split(b"\n", 1)
        return line.decode("utf-8", errors="replace").strip()

    def command(self, command, running=False):
        self.token += 1
        prefix = str(self.token)
        self.process.stdin.write(f"{prefix}{command}\n".encode())
        self.process.stdin.flush()
        deadline = None if running else monotonic() + 5
        console = []
        while True:
            line = self.read(deadline)
            if line.startswith("~"):
                console.append(decode(line[1:]))
            elif line.startswith(prefix + "^error"):
                match = re.search(r"msg=(" + MI_STRING + ")", line)
                raise ValueError(decode(match[1]) if match else line)
            elif running and line.startswith("*stopped,"):
                return line, "".join(console)
            elif not running and line.startswith(prefix + "^"):
                return line, "".join(console)

    def setup(self, source=None, lines=(), watches=()):
        self.command("-gdb-set pagination off")
        self.command("-gdb-set confirm off")
        self.command("-gdb-set auto-load off")
        self.command("-gdb-set may-call-functions off")
        self.command("-gdb-set mi-async on")
        self.command("-inferior-tty-set " + json.dumps(self.tty))
        if lines:
            for line in lines:
                self.add_breakpoint(source, line)
        else:
            self.command("-break-insert main")
        return self.resume("-exec-run", watches)

    def add_breakpoint(self, source, line):
        self.command("-break-insert " + json.dumps(f"{source}:{line}", ensure_ascii=False))

    def resume(self, command, watches):
        stop, _ = self.command(command, running=True)
        if 'reason="exited' in stop:
            return stop, "", []
        return stop, *self.inspect(watches)

    def inspect(self, watches):
        _, args = self.command('-interpreter-exec console "info args"')
        _, locals_text = self.command('-interpreter-exec console "info locals"')
        result = []
        for expression in watches:
            try:
                reply, _ = self.command("-data-evaluate-expression " + json.dumps(expression, ensure_ascii=False))
                match = re.search(r"value=(" + MI_STRING + ")", reply)
                result.append((expression, decode(match[1]) if match else reply))
            except ValueError as error:
                result.append((expression, str(error)))
        return args + locals_text, result

    def interrupt(self):
        os.write(self.process.stdin.fileno(), b"-exec-interrupt --all\n")

    def close(self):
        try:
            if self.process.poll() is None:
                self.process.stdin.write(b"-gdb-exit\n")
                self.process.stdin.flush()
                try:
                    self.process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait()
        except BrokenPipeError:
            self.process.wait(timeout=1)
        finally:
            self.reader.close()
            self.process.stdin.close()
            self.process.stdout.close()


class DebugDialog:
    def __init__(self, app, tr, output_view):
        self.tr = tr
        self.app = app
        self.running = False
        self.closing = False
        self.pending = False
        self.stop = ""
        self.watches = app.watch_expressions
        self.dialog = Gtk.Dialog(title=tr("Linux debugger", "Linux 调试器"), transient_for=app.window, modal=True)
        app.style_widget(self.dialog)
        self.dialog.set_default_size(780, 630)
        self.dialog.add_button(tr("End session", "结束调试"), Gtk.ResponseType.CLOSE)
        box = self.dialog.get_content_area()
        box.set_spacing(8)
        box.set_border_width(12)
        bar = Gtk.Box(spacing=6)
        box.pack_start(bar, False, False, 0)
        self.controls = []
        for label, command in ((tr("Continue", "继续"), "-exec-continue"),
                               (tr("Step over", "单步跳过"), "-exec-next"),
                               (tr("Step into", "单步进入"), "-exec-step"),
                               (tr("Step out", "跳出函数"), "-exec-finish")):
            self.add_button(bar, label, lambda _, c=command: self.resume(c))
        self.pause = Gtk.Button(label=tr("Pause", "暂停"))
        self.pause.set_sensitive(False)
        self.pause.connect("clicked", self.pause_program)
        bar.add(self.pause)
        line = Gtk.SpinButton.new_with_range(1, app.editor.get_buffer().get_line_count(), 1)
        cursor = app.editor.get_buffer().get_iter_at_mark(app.editor.get_buffer().get_insert())
        line.set_value(cursor.get_line() + 1)
        line.get_accessible().set_name(tr("Breakpoint source line", "断点源码行号"))
        bar.add(line)
        self.add_button(bar, tr("Add breakpoint", "添加断点"), lambda _: self.breakpoint(line.get_value_as_int()))
        self.status = Gtk.Label(xalign=0, wrap=True)
        box.pack_start(self.status, False, False, 0)
        panes = Gtk.Notebook()
        split = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL, position=220)
        box.pack_start(split, True, True, 0)
        split.pack1(panes, True, False)
        self.terminal, terminal_scroll = terminal_panel(app, tr("Program terminal", "程序终端"))
        terminal_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        terminal_box.pack_start(Gtk.Label(label=tr("Program terminal", "程序终端"), xalign=0), False, False, 0)
        terminal_box.pack_start(terminal_scroll, True, True, 0)
        split.pack2(terminal_box, False, False)
        self.locals, scroll = output_view(False)
        self.locals.get_style_context().add_class("build-output")
        app.apply_font(self.locals)
        self.locals.connect_after("populate-popup", add_watch_to_menu, tr("Add to Watch", "添加到监视"),
                            self.watch_selection)
        panes.append_page(scroll, Gtk.Label(label=tr("Arguments & locals", "参数与局部变量")))
        watch_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin=8)
        panes.append_page(watch_box, Gtk.Label(label=tr("Watch expressions", "观察表达式")))
        watch_bar = Gtk.Box(spacing=6)
        watch_box.pack_start(watch_bar, False, False, 0)
        self.expression = Gtk.Entry(placeholder_text=tr("Variable or expression", "变量名或表达式"))
        watch_bar.pack_start(self.expression, True, True, 0)
        self.add_button(watch_bar, tr("Watch", "添加观察"), self.add_watch)
        self.add_button(watch_bar, tr("Remove", "移除"), self.remove_watch)
        self.rows = Gtk.ListStore(str, str)
        self.grid = Gtk.TreeView(model=self.rows)
        self.grid.get_style_context().add_class("build-output")
        app.apply_font(self.grid)
        for index, title in enumerate((tr("Expression", "表达式"), tr("Value", "值"))):
            self.grid.append_column(Gtk.TreeViewColumn(title, Gtk.CellRendererText(), text=index))
        watch_scroll = Gtk.ScrolledWindow()
        watch_scroll.add(self.grid)
        watch_box.pack_start(watch_scroll, True, True, 0)
        master, slave = pty.openpty()
        try:
            try:
                self.terminal.set_pty(Vte.Pty.new_foreign_sync(master, None))
            except GLib.Error:
                os.close(master)
                raise
            self.session = Debugger(app.binary, app.source.parent, os.ttyname(slave))
            try:
                self.dialog.show_all()
                lines = app.breakpoint_lines()
                watches = self.watches.copy()
                self.dispatch(lambda: self.session.setup(app.source, lines, watches), moves=True)
                while True:
                    self.dialog.run()
                    if not self.pending:
                        break
                    self.closing = True
                    self.dialog.set_response_sensitive(Gtk.ResponseType.CLOSE, False)
                    self.pause_program()
            finally:
                self.session.close()
        finally:
            os.close(slave)
            app.show_execution_line()
            self.dialog.destroy()

    def pause_program(self, *_):
        if self.running:
            try:
                self.session.interrupt()
            except OSError:
                pass

    def add_button(self, box, title, handler):
        button = Gtk.Button(label=title)
        button.connect("clicked", handler)
        box.add(button)
        self.controls.append(button)

    def resume(self, command):
        watches = self.watches.copy()
        self.dispatch(lambda: self.session.resume(command, watches), moves=True)

    def refresh(self):
        watches = self.watches.copy()
        self.dispatch(lambda: (self.stop, *self.session.inspect(watches)))

    def breakpoint(self, line):
        def job():
            self.session.add_breakpoint(self.app.source, line)
            return self.stop, *self.session.inspect(self.watches.copy())
        self.dispatch(job)

    def add_watch(self, _):
        expression = self.expression.get_text().strip()
        if self.watch_selection(expression):
            self.expression.set_text("")

    def watch_selection(self, expression):
        if self.pending or not self.stop or 'reason="exited' in self.stop:
            return False
        if self.app.register_watch(expression):
            self.refresh()
            return True
        return False

    def remove_watch(self, _):
        model, row = self.grid.get_selection().get_selected()
        if row is not None:
            self.watches.remove(model[row][0])
            self.refresh()

    def dispatch(self, job, moves=False):
        self.running = moves
        self.pause.set_sensitive(moves)
        if moves:
            self.app.show_execution_line()
            self.terminal.set_input_enabled(True)
            self.terminal.grab_focus()
        self.pending = True
        self.status.set_text(self.tr("Waiting for GDB…", "等待 GDB…"))
        for button in self.controls:
            button.set_sensitive(False)
        self.dialog.set_response_sensitive(Gtk.ResponseType.CLOSE, moves)

        def worker():
            try:
                data = job()
            except (OSError, ValueError, EOFError) as error:
                GLib.idle_add(self.complete, None, str(error))
            else:
                GLib.idle_add(self.complete, data, "")

        Thread(target=worker, daemon=True).start()

    def complete(self, data, error):
        self.pending = False
        self.running = False
        self.pause.set_sensitive(False)
        self.terminal.set_input_enabled(False)
        ready = False
        if data:
            self.stop, locals_text, values = data
            self.locals.get_buffer().set_text(locals_text)
            self.rows.clear()
            for row in values:
                self.rows.append(row)
            ready = 'reason="exited' not in self.stop
            self.app.show_execution_line(source_line(self.stop, self.app.source) if ready else None)
            match = re.search(r'line="(\d+)"', self.stop)
            if ready and match:
                self.status.set_text(self.tr("Paused at line {}", "已暂停在第 {} 行").format(match[1]))
            else:
                self.status.set_text(self.tr("Program stopped" if ready else "Program exited",
                                             "程序已暂停" if ready else "程序已退出"))
        else:
            self.status.set_text(error)
            ready = bool(self.stop) and 'reason="exited' not in self.stop and self.session.process.poll() is None
        for button in self.controls:
            button.set_sensitive(ready)
        self.dialog.set_response_sensitive(Gtk.ResponseType.CLOSE, True)
        if self.closing:
            self.dialog.response(Gtk.ResponseType.CLOSE)
        return GLib.SOURCE_REMOVE
