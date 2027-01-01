"""Small GTK status-icon tray and context menu for Cinnamon/X11."""

import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk


class TrayController:
    def __init__(self, enabled: threading.Event, stop: threading.Event) -> None:
        self.enabled = enabled
        self.stop_event = stop
        self.thread: threading.Thread | None = None
        self.icon = None
        self.menu = None
        self.toggle = None

    def start(self) -> None:
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self) -> None:
        self.icon = Gtk.StatusIcon.new_from_file(str(Path(__file__).resolve().parent / "assets" / "app.png"))
        self.icon.set_tooltip_text("Cinnamon Activity")
        self.icon.set_visible(True)
        self.icon.connect("popup-menu", self._popup_menu)
        self.icon.connect("activate", self._show_menu)

        self.menu = Gtk.Menu()
        self.toggle = Gtk.CheckMenuItem(label="Показывать активность")
        self.toggle.set_active(self.enabled.is_set())
        self.toggle.connect("toggled", self._toggle)
        self.menu.append(self.toggle)

        quit_item = Gtk.MenuItem(label="Выход")
        quit_item.connect("activate", self._quit)
        self.menu.append(quit_item)
        self.menu.show_all()
        Gtk.main()

    def _popup_menu(self, _icon, button: int, activate_time: int) -> None:
        if self.menu:
            self.menu.popup(None, None, None, None, button, activate_time)

    def _show_menu(self, _icon) -> None:
        if self.menu:
            self.menu.popup(None, None, None, None, 0, Gtk.get_current_event_time())

    def _toggle(self, item: Gtk.CheckMenuItem) -> None:
        if item.get_active():
            self.enabled.set()
        else:
            self.enabled.clear()

    def _quit(self, _item: Gtk.MenuItem) -> None:
        self.stop_event.set()
        Gtk.main_quit()

    def stop(self) -> None:
        if self.thread and self.thread.is_alive():
            GLib.idle_add(Gtk.main_quit)
            self.thread.join(timeout=3)
