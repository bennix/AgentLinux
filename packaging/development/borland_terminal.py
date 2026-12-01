"""The interactive terminal shared by Run and Debug."""
import os
import signal

import gi

gi.require_version("Vte", "2.91")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango, Vte


def terminal_panel(app, title):
    terminal = Vte.Terminal()
    terminal.set_font(Pango.FontDescription(f"Monospace {app.font_size}"))
    terminal.set_scrollback_lines(4000)
    terminal.set_size(60, 6)
    terminal.get_accessible().set_name(title)
    foreground, background = ("#e3ebf5", "#111923") if app.theme == "dark" else ("#15283d", "#ffffff")
    color = Gdk.RGBA()
    color.parse(foreground)
    terminal.set_color_foreground(color)
    color.parse(background)
    terminal.set_color_background(color)
    terminal.connect("key-press-event", terminal_shortcut)
    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    scroll.add(terminal)
    return terminal, scroll


def terminal_shortcut(terminal, event):
    modifiers = Gtk.accelerator_get_default_mod_mask()
    if event.state & modifiers == Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SHIFT_MASK:
        key = Gdk.keyval_to_lower(event.keyval)
        if key == Gdk.KEY_c:
            terminal.copy_clipboard_format(Vte.Format.TEXT)
            return True
        if key == Gdk.KEY_v:
            terminal.paste_clipboard()
            return True
    return False


def terminal_text(terminal):
    stream = Gio.MemoryOutputStream.new_resizable()
    terminal.write_contents_sync(stream, Vte.WriteFlags.DEFAULT, None)
    stream.close(None)
    return stream.steal_as_bytes().get_data().decode("utf-8", errors="replace")


def run_program(app, tr):
    title = tr("Program terminal", "程序终端")
    window = Gtk.Dialog(title=title, transient_for=app.window, modal=True)
    app.style_widget(window)
    window.set_default_size(720, 390)
    close = window.add_button(tr("Stop and close", "停止并关闭"), Gtk.ResponseType.CLOSE)
    box = window.get_content_area()
    box.set_spacing(6)
    box.set_border_width(10)
    terminal, scroll = terminal_panel(app, title)
    box.pack_start(scroll, True, True, 0)
    status = Gtk.Label(label=tr("Starting…", "正在启动…"), xalign=0)
    box.pack_start(status, False, False, 0)
    cancellable = Gio.Cancellable()
    pid = None

    def finished(_terminal, wait_status):
        nonlocal pid
        pid = None
        terminal.set_input_enabled(False)
        result = os.waitstatus_to_exitcode(wait_status)
        status.set_text(tr("Program exited ({})", "程序已退出（{}）").format(result))
        close.set_label(tr("Close", "关闭"))

    def spawned(_terminal, child, error, _data):
        nonlocal pid
        if error:
            if not cancellable.is_cancelled():
                status.set_text(str(error))
                close.set_label(tr("Close", "关闭"))
            return
        if cancellable.is_cancelled():
            terminate(child)
            return
        pid = child
        status.set_text(tr("Running. Type in the terminal to send input.", "程序运行中。请直接在终端输入。"))
        terminal.grab_focus()

    terminal.connect("child-exited", finished)
    window.show_all()
    terminal.spawn_async(Vte.PtyFlags.DEFAULT, str(app.source.parent), [str(app.binary)],
                         None, GLib.SpawnFlags.DEFAULT, None, None, 10000, cancellable, spawned, None)
    window.run()
    cancellable.cancel()
    if pid is not None:
        terminate(pid)
    app.message(terminal_text(terminal).rstrip())
    window.destroy()


def terminate(pid):
    try:
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
