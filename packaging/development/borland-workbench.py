#!/usr/bin/python3
"""GTK workbench for native Linux C/C++ and Borland compatibility builds."""
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("GtkSource", "4")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, GtkSource
from gi.repository import Pango

sys.path.insert(0, "/usr/local/lib/zenmux")
from borland_ai import CodingAI
from borland_debug import DebugDialog, add_watch_to_menu
from borland_terminal import run_program

FONT_SETTINGS = Path(GLib.get_user_config_dir()) / "agentlinux" / "cpp-font-size"
THEME_SETTINGS = Path(GLib.get_user_config_dir()) / "agentlinux" / "cpp-theme"
LANGUAGE_SETTINGS = Path(GLib.get_user_config_dir()) / "agentlinux" / "cpp-language"


def preferred_language():
    try:
        value = LANGUAGE_SETTINGS.read_text(encoding="utf-8").strip()
        if value in {"zh", "en"}:
            return value
    except OSError:
        pass
    return "zh" if GLib.get_language_names()[0].startswith("zh") else "en"


ui_language = preferred_language()

UPSTREAM = "https://github.com/abedegno/borland-reborn/releases"
C_EXAMPLE = '#include <stdio.h>\n\nint main(void)\n{\n    puts("Hello, AgentLinux!");\n    return 0;\n}\n'


def tr(en, zh):
    return zh if ui_language == "zh" else en


def linux_compiler(source):
    if source.suffix not in {".c", ".C", ".cc", ".cpp", ".cxx", ".c++", ".CPP"}:
        raise ValueError(tr("Save as a C or C++ source file first.", "请先保存为 C 或 C++ 源文件。"))
    executable = shutil.which("gcc" if source.suffix == ".c" else "g++")
    if not executable:
        raise ValueError(tr("GCC/G++ is unavailable. Wait for AgentLinux development setup or install build-essential.",
                            "GCC/G++ 不可用。请等待 AgentLinux 开发环境初始化，或安装 build-essential。"))
    return executable


def compile_command(source, destination):
    return [linux_compiler(source), "-Wall", "-Wextra", "-g", str(source), "-o", str(destination)]


def output_view(editable):
    view = Gtk.TextView(editable=editable, monospace=True, left_margin=10, top_margin=8)
    view.set_wrap_mode(Gtk.WrapMode.NONE if editable else Gtk.WrapMode.WORD_CHAR)
    scroll = Gtk.ScrolledWindow()
    scroll.add(view)
    return view, scroll


PALETTES = {
    "dark": ("#18212d", "#e3ebf5", "#263447", "#bcd0e6", "#2b3b50", "#455a74", "#354d6b", "#111923", "oblivion"),
    "light": ("#f0f4f9", "#15283d", "#e2eaf4", "#314e6c", "#ffffff", "#8a9fb7", "#dbe9f8", "#ffffff", "classic"),
}


def workbench_css():
    rules = []
    for theme, (surface, ink, panel, muted, button, border, hover, editor, _) in PALETTES.items():
        scope = f".cpp-workbench-{theme}"
        rules.append(f"""
{scope} {{ background: {surface}; color: {ink}; }}
{scope} label {{ color: {ink}; text-shadow: none; }}
{scope} .document {{ background: {panel}; padding: 7px 10px; border-radius: 5px; }}
{scope} .document label, {scope} .output-header {{ color: {muted}; }}
{scope} button {{ background: {button}; border: 1px solid {border}; border-radius: 5px;
                  color: {ink}; box-shadow: none; text-shadow: none; padding: 5px 10px; }}
{scope} button:checked, {scope} button:hover {{ background: {hover}; }}
{scope} button:disabled {{ opacity: 0.5; }}
{scope} button.primary {{ background: #235995; border-color: #5289c4; color: #ffffff; }}
{scope} button.primary label {{ color: #ffffff; }}
{scope} .build-output text, {scope} entry {{ background: {editor}; color: {ink}; }}
{scope} .build-output text selection, {scope} entry selection {{ background: #235995; color: #ffffff; }}
{scope} paned > separator {{ background: {border}; }}
{scope} menuitem:hover {{ background: {hover}; }}
""")
    return "".join(rules).encode("utf-8")


def preferred_theme():
    try:
        theme = THEME_SETTINGS.read_text(encoding="utf-8").strip()
        if theme in PALETTES:
            return theme
    except OSError:
        pass
    return "dark"


def preferred_font_size():
    try:
        value = int(FONT_SETTINGS.read_text(encoding="utf-8"))
        if 9 <= value <= 32:
            return value
    except (OSError, ValueError):
        pass
    return 11


BREAKPOINT = "breakpoint"


def breakpoint_icon():
    size = 14
    pixels = bytes(value for y in range(size) for x in range(size)
                   for value in (235, 64, 70, 255 if (x - 6.5)**2 + (y - 6.5)**2 <= 30 else 0))
    return GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(pixels), GdkPixbuf.Colorspace.RGB,
                                         True, 8, size, size, size * 4)


def execution_arrow():
    # Transparent gutter icon with a dark outline and amber fill.
    art = (
        "..............",
        ".......#......",
        ".......##.....",
        ".......#+#....",
        ".#######+##...",
        ".#+++++++++#..",
        ".#++++++++++#.",
        ".#+++++++++#..",
        ".#######+##...",
        ".......#+#....",
        ".......##.....",
        ".......#......",
        "..............",
        "..............",
    )
    colors = {".": (0, 0, 0, 0), "#": (92, 57, 4, 255), "+": (255, 196, 66, 255)}
    pixels = bytes(component for row in art for cell in row for component in colors[cell])
    return GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(pixels), GdkPixbuf.Colorspace.RGB,
                                         True, 8, 14, 14, 56)


def toggle_breakpoint(view, where, event):
    if event.type != Gdk.EventType.BUTTON_PRESS or event.get_button()[1] != 1:
        return
    buffer = view.get_buffer()
    marks = buffer.get_source_marks_at_line(where.get_line(), BREAKPOINT)
    if marks:
        for mark in marks:
            buffer.delete_mark(mark)
    else:
        buffer.create_source_mark(None, BREAKPOINT, where)


def source_editor():
    buffer = GtkSource.Buffer()
    buffer.set_highlight_syntax(True)
    view = GtkSource.View.new_with_buffer(buffer)
    view.set_monospace(True)
    view.set_show_line_numbers(True)
    view.set_show_line_marks(True)
    appearance = GtkSource.MarkAttributes()
    appearance.set_pixbuf(breakpoint_icon())
    view.set_mark_attributes(BREAKPOINT, appearance, 1)
    view.connect("line-mark-activated", toggle_breakpoint)
    view.set_highlight_current_line(True)
    view.set_auto_indent(True)
    view.set_insert_spaces_instead_of_tabs(True)
    view.set_tab_width(4)
    view.set_top_margin(8)
    view.set_left_margin(8)
    scroll = Gtk.ScrolledWindow()
    scroll.add(view)
    return view, scroll


class Workbench:
    css = None

    def __init__(self, text=C_EXAMPLE, source=None, binary=None, bcc=None, modified=False, log=None, breakpoints=(), watches=()):
        self.source = source
        self.binary = binary
        self.bcc = bcc
        self.watch_expressions = list(watches)
        self.process = None
        self.timer = None
        self.window = Gtk.Window(title=tr("C/C++ Workbench", "C/C++ 工作台"), default_width=1030, default_height=710)
        if Workbench.css is None:
            Workbench.css = Gtk.CssProvider()
            Workbench.css.load_from_data(workbench_css())
            Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), Workbench.css,
                                                     Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.window.set_icon_name("agentlinux-borland-workbench")
        self.theme = preferred_theme()
        self.font_size = preferred_font_size()
        self.window.connect("delete-event", lambda *_: self.process is not None or not self.confirm_discard())
        self.quit_handler = self.window.connect("destroy", Gtk.main_quit)
        layout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9, border_width=12)
        self.window.add(layout)
        toolbar = Gtk.Box(spacing=6)
        layout.pack_start(toolbar, False, False, 0)
        self.controls = []
        for group in (
            (("Open…", "打开…", self.open), ("Save", "保存", self.save)),
            (("Build Linux", "编译 Linux", self.build), ("Run Linux", "运行 Linux", self.run),
             ("Debug", "调试", self.debug)),
            (("ZenMux AI", "ZenMux AI", self.ai),),
        ):
            if self.controls:
                toolbar.pack_start(Gtk.Separator(orientation=Gtk.Orientation.VERTICAL), False, False, 3)
            for en, zh, call in group:
                button = Gtk.Button(label=tr(en, zh))
                if call == self.build:
                    button.get_style_context().add_class("primary")
                button.connect("clicked", lambda _, callback=call: self.attempt(callback))
                toolbar.pack_start(button, False, False, 0)
                self.controls.append(button)
        compatibility = Gtk.MenuButton(label="Borland ▾")
        self.menu = menu = Gtk.Menu()
        for en, zh, icon, call in (("Choose BCC…", "选择 BCC…", "document-open", self.choose_bcc),
                                   ("Build DOS OBJ", "编译 DOS OBJ", "system-run", self.build_borland),
                                   ("Borland Reborn releases", "Borland Reborn 发布页", "web-browser", self.upstream)):
            item = Gtk.ImageMenuItem.new_with_label(tr(en, zh))
            item.set_image(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.MENU))
            item.set_always_show_image(True)
            item.connect("activate", lambda _, callback=call: self.attempt(callback))
            menu.append(item)
        menu.show_all()
        compatibility.set_popup(menu)
        toolbar.pack_start(compatibility, False, False, 0)
        self.controls.append(compatibility)
        language_button = Gtk.Button(label=tr("简体中文", "English"))
        language_button.set_tooltip_text(tr("Switch interface to Simplified Chinese", "切换到英文界面"))
        language_button.connect("clicked", lambda _: self.attempt(self.switch_language))
        self.controls.append(language_button)
        toolbar.pack_end(language_button, False, False, 0)
        self.theme_button = Gtk.Button()
        self.theme_button.connect("clicked", lambda _: self.attempt(self.switch_theme))
        self.controls.append(self.theme_button)
        toolbar.pack_end(self.theme_button, False, False, 0)
        size = Gtk.SpinButton.new_with_range(9, 32, 1)
        size.set_value(self.font_size)
        size.set_tooltip_text(tr("Editor and output font size", "编辑器与输出字号"))
        size.get_accessible().set_name(tr("Font size", "字号"))
        size.connect("value-changed", lambda widget: self.attempt(lambda: self.change_font(widget.get_value_as_int())))
        toolbar.pack_end(size, False, False, 0)
        toolbar.pack_end(Gtk.Label(label=tr("Font", "字号")), False, False, 0)
        self.stop = Gtk.Button(label=tr("Stop", "停止"))
        self.stop.connect("clicked", self.cancel)
        toolbar.pack_end(self.stop, False, False, 0)
        self.stop.set_sensitive(False)
        self.location = Gtk.Label(label=tr("Unsaved C example", "未保存的 C 示例"), xalign=0, selectable=True)
        self.location.set_ellipsize(Pango.EllipsizeMode.START)
        document = Gtk.Box(spacing=8)
        document.get_style_context().add_class("document")
        document.pack_start(self.location, True, True, 0)
        self.language = Gtk.Label()
        document.pack_end(self.language, False, False, 0)
        layout.pack_start(document, False, False, 0)
        panes = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL, position=465)
        layout.pack_start(panes, True, True, 0)
        self.editor, source_scroll = source_editor()
        self.execution_mark = None
        self.execution_gutter = GtkSource.GutterRendererPixbuf()
        self.execution_gutter.set_size(18)
        self.execution_gutter.set_alignment(0.5, 0.5)
        blank = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, 1, 1)
        blank.fill(0)
        self.execution_gutter.connect("query-data", self.draw_execution_line, execution_arrow(), blank)
        self.editor.get_gutter(Gtk.TextWindowType.LEFT).insert(self.execution_gutter, 10)
        self.editor.connect_after("populate-popup", add_watch_to_menu, tr("Add to Watch", "添加到监视"),
                            self.watch_from_source)
        self.update_file_display()
        self.editor.get_accessible().set_name(tr("Source editor", "源代码编辑器"))
        self.editor.get_buffer().set_text(text)
        buffer = self.editor.get_buffer()
        buffer.set_modified(modified)
        for line in breakpoints:
            buffer.create_source_mark(None, BREAKPOINT, buffer.get_iter_at_line(line - 1))
        self.editor.get_buffer().connect("changed", self.invalidate)
        panes.pack1(source_scroll, True, False)
        self.console, log_scroll = output_view(False)
        self.console.get_accessible().set_name(tr("Build and run output", "编译和运行输出"))
        self.console.get_style_context().add_class("build-output")
        output = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        heading = Gtk.Label(label=tr("BUILD & RUN OUTPUT", "编译与运行输出"), xalign=0)
        heading.get_style_context().add_class("output-header")
        output.pack_start(heading, False, False, 0)
        output.pack_start(log_scroll, True, True, 0)
        panes.pack2(output, False, False)
        self.message(log or "")
        self.apply_font(self.editor)
        self.apply_font(self.console)
        self.apply_theme()
        self.window.show_all()

    def apply_font(self, widget):
        widget.override_font(Pango.FontDescription(f"Monospace {self.font_size}"))

    def change_font(self, value):
        FONT_SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        GLib.file_set_contents(str(FONT_SETTINGS), str(value).encode("ascii"))
        self.font_size = value
        self.apply_font(self.editor)
        self.apply_font(self.console)

    def style_widget(self, widget):
        context = widget.get_style_context()
        for theme in PALETTES:
            context.remove_class(f"cpp-workbench-{theme}")
        context.add_class(f"cpp-workbench-{self.theme}")

    def apply_theme(self):
        self.style_widget(self.window)
        self.style_widget(self.menu)
        scheme = GtkSource.StyleSchemeManager.get_default().get_scheme(PALETTES[self.theme][-1])
        self.editor.get_buffer().set_style_scheme(scheme)
        self.theme_button.set_label(tr("Light", "浅色") if self.theme == "dark" else tr("Dark", "深色"))
        self.theme_button.set_tooltip_text(tr("Switch editor and interface color theme", "切换编辑器和界面的明暗主题"))

    def switch_theme(self):
        target = "light" if self.theme == "dark" else "dark"
        THEME_SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        GLib.file_set_contents(str(THEME_SETTINGS), target.encode("ascii"))
        self.theme = target
        self.apply_theme()

    def switch_language(self):
        global ui_language
        target = "en" if ui_language == "zh" else "zh"
        LANGUAGE_SETTINGS.parent.mkdir(parents=True, exist_ok=True)
        GLib.file_set_contents(str(LANGUAGE_SETTINGS), target.encode("ascii"))
        buffer = self.editor.get_buffer()
        cursor = buffer.get_iter_at_mark(buffer.get_insert()).get_offset()
        log = self.console.get_buffer()
        previous = self.window
        old_quit_handler = self.quit_handler
        width, height = previous.get_size()
        ui_language = target
        self.__init__(buffer.get_text(*buffer.get_bounds(), True), self.source, self.binary, self.bcc,
                      buffer.get_modified(), log.get_text(*log.get_bounds(), True), self.breakpoint_lines(),
                      self.watch_expressions)
        self.window.resize(width, height)
        buffer = self.editor.get_buffer()
        buffer.place_cursor(buffer.get_iter_at_offset(cursor))
        self.editor.grab_focus()
        previous.disconnect(old_quit_handler)
        previous.destroy()

    def attempt(self, callback):
        try:
            callback()
        except (OSError, ValueError, GLib.Error) as error:
            self.message(str(error))

    def invalidate(self, *_):
        self.binary = None

    def message(self, message):
        self.console.get_buffer().set_text(message)

    def file_dialog(self, title, action, default=None):
        dialog = Gtk.FileChooserDialog(title=title, transient_for=self.window, action=action)
        dialog.add_buttons(tr("Cancel", "取消"), Gtk.ResponseType.CANCEL,
                           tr("Select", "选择"), Gtk.ResponseType.OK)
        if default:
            dialog.set_current_name(default)
            dialog.set_do_overwrite_confirmation(True)
        result = Path(dialog.get_filename()) if dialog.run() == Gtk.ResponseType.OK else None
        dialog.destroy()
        return result

    def confirm_discard(self):
        if not self.editor.get_buffer().get_modified():
            return True
        dialog = Gtk.MessageDialog(transient_for=self.window, modal=True,
                                   message_type=Gtk.MessageType.QUESTION, buttons=Gtk.ButtonsType.OK_CANCEL,
                                   text=tr("Discard unsaved changes?", "放弃未保存的修改？"))
        accepted = dialog.run() == Gtk.ResponseType.OK
        dialog.destroy()
        return accepted

    def open(self):
        if not self.confirm_discard():
            return
        path = self.file_dialog(tr("Open C/C++ source", "打开 C/C++ 源文件"), Gtk.FileChooserAction.OPEN)
        if path:
            buffer = self.editor.get_buffer()
            text = path.read_text(encoding="utf-8")
            buffer.remove_source_marks(*buffer.get_bounds(), BREAKPOINT)
            buffer.set_text(text)
            buffer.set_modified(False)
            self.source = path
            self.update_file_display()

    def save(self):
        path = self.source or self.file_dialog(tr("Save source", "保存源文件"), Gtk.FileChooserAction.SAVE, "hello.c")
        if path:
            buffer = self.editor.get_buffer()
            path.write_text(buffer.get_text(*buffer.get_bounds(), True), encoding="utf-8")
            buffer.set_modified(False)
            self.source = path
            self.update_file_display()
        return path

    def update_file_display(self):
        language = "cpp" if self.source and self.source.suffix.lower() in {".cc", ".cpp", ".cxx", ".c++"} else "c"
        if self.source and self.source.suffix == ".C":
            language = "cpp"
        definition = GtkSource.LanguageManager.get_default().get_language(language)
        self.editor.get_buffer().set_language(definition)
        self.language.set_text(definition.get_name() + "  ·  UTF-8")
        if self.source:
            self.location.set_text(str(self.source))
            self.location.set_tooltip_text(str(self.source))

    def choose_bcc(self):
        path = self.file_dialog(tr("Select an executable Borland Reborn bcc", "选择可执行的 Borland Reborn bcc"),
                                Gtk.FileChooserAction.OPEN)
        if path:
            if not path.is_file() or not GLib.file_test(str(path), GLib.FileTest.IS_EXECUTABLE):
                raise ValueError(tr("Select the extracted, executable Linux bcc file.", "请选择解压后的可执行 Linux bcc 文件。"))
            self.bcc = path

    def register_watch(self, expression):
        if (expression and len(expression) <= 256 and "\n" not in expression
                and expression not in self.watch_expressions and len(self.watch_expressions) < 12):
            self.watch_expressions.append(expression)
            return True
        return False

    def watch_from_source(self, expression):
        if self.register_watch(expression):
            self.message(tr("Added to the next debug session: {}", "已添加到下一次调试：{}").format(expression))

    def breakpoint_lines(self):
        buffer = self.editor.get_buffer()
        return [line + 1 for line in range(buffer.get_line_count())
                if buffer.get_source_marks_at_line(line, BREAKPOINT)]

    def draw_execution_line(self, renderer, start, _end, _state, arrow, blank):
        buffer = self.editor.get_buffer()
        active = self.execution_mark is not None and buffer.get_iter_at_mark(self.execution_mark).get_line() == start.get_line()
        renderer.set_pixbuf(arrow if active else blank)

    def show_execution_line(self, line=None):
        buffer = self.editor.get_buffer()
        if self.execution_mark is not None:
            buffer.delete_mark(self.execution_mark)
            self.execution_mark = None
        if line is not None and 1 <= line <= buffer.get_line_count():
            where = buffer.get_iter_at_line(line - 1)
            self.execution_mark = buffer.create_mark(None, where, True)
            self.editor.scroll_to_mark(self.execution_mark, 0.12, False, 0, 0)
        self.execution_gutter.queue_draw()

    def debug(self):
        if not self.binary:
            raise ValueError(tr("Build the current source for Linux first.", "请先编译当前源文件的 Linux 版本。"))
        DebugDialog(self, tr, output_view)

    def ai(self):
        CodingAI(self, tr, output_view)

    def upstream(self):
        Gtk.show_uri_on_window(self.window, UPSTREAM, Gtk.get_current_event_time())

    def build(self):
        source = self.save()
        if not source:
            return
        self.binary = None
        root = source.parent / ".agentlinux-build"
        root.mkdir(exist_ok=True)
        staging = TemporaryDirectory(dir=root)
        candidate = Path(staging.name) / "program"
        destination = root / (source.name + ".linux")

        def finish(ok):
            try:
                if ok:
                    candidate.replace(destination)
                    self.binary = destination
                    return str(destination)
            finally:
                staging.cleanup()

        try:
            self.start(compile_command(source, candidate), source.parent, finish)
        except (OSError, ValueError, GLib.Error):
            staging.cleanup()
            raise

    def run(self):
        if not self.binary:
            raise ValueError(tr("Build the current source for Linux first.", "请先编译当前源文件的 Linux 版本。"))
        run_program(self, tr)

    def build_borland(self):
        if self.bcc is None:
            raise ValueError(tr("Choose an extracted Linux bcc executable first.", "请先选择已解压的 Linux bcc 可执行文件。"))
        source = self.save()
        if source:
            self.start([str(self.bcc), "-c", source.name], source.parent)

    def cancel(self, *_):
        if self.process:
            self.process.force_exit()
        return GLib.SOURCE_REMOVE

    def start(self, argv, directory, finish=lambda _: None):
        launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_MERGE)
        launcher.set_cwd(str(directory))
        self.process = launcher.spawnv(argv)
        self.timer = GLib.timeout_add_seconds(60, self.expire)
        self.editor.set_editable(False)
        for control in self.controls:
            control.set_sensitive(False)
        self.stop.set_sensitive(True)
        self.message(tr("Running…", "正在执行…"))
        self.process.communicate_async(None, None, self.completed, finish)

    def expire(self):
        self.timer = None
        return self.cancel()

    def completed(self, process, result, finish):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = None
        self.process = None
        try:
            _, output, _ = process.communicate_finish(result)
            text = output.get_data().decode("utf-8", errors="replace") if output else ""
            ok = process.get_successful()
            summary = tr("Completed", "执行成功") if ok else tr("Failed or stopped", "执行失败或已停止")
            artifact = finish(ok)
            self.message("\n".join(part for part in (text.rstrip(), summary, artifact) if part))
        except (OSError, GLib.Error) as error:
            finish(False)
            self.message(str(error))
        finally:
            self.editor.set_editable(True)
            for control in self.controls:
                control.set_sensitive(True)
            self.stop.set_sensitive(False)


if __name__ == "__main__":
    Workbench()
    Gtk.main()
