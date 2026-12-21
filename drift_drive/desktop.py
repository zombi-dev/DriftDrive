import os
from pathlib import Path
import secrets
import shutil
import signal

from gi.repository import Adw, Gio, GLib

from . import APP_ID, VERSION
from . import integration
from .model import Store
from .runtime import Runtime
from .ui import Window

TRAY_INTERFACE = """
<node>
  <interface name="org.kde.StatusNotifierItem">
    <method name="Activate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
    <method name="SecondaryActivate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
    <method name="ContextMenu"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
    <property name="Category" type="s" access="read"/>
    <property name="Id" type="s" access="read"/>
    <property name="Title" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconName" type="s" access="read"/>
    <property name="ItemIsMenu" type="b" access="read"/>
    <property name="Menu" type="o" access="read"/>
  </interface>
</node>
"""


class Tray:
    def __init__(self, connection, activate):
        self.connection = connection
        self.activate = activate
        self.node = Gio.DBusNodeInfo.new_for_xml(TRAY_INTERFACE)
        self.export = connection.register_object("/StatusNotifierItem", self.node.interfaces[0],
                                                 self.method, self.property, None)
        self.watch = Gio.bus_watch_name_on_connection(connection, "org.kde.StatusNotifierWatcher",
                                                      Gio.BusNameWatcherFlags.NONE, self.register, None)

    def register(self, connection, *_):
        connection.call("org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher",
                        "org.kde.StatusNotifierWatcher", "RegisterStatusNotifierItem",
                        GLib.Variant("(s)", (connection.get_unique_name(),)), None,
                        Gio.DBusCallFlags.NONE, 2000, None, None)

    def method(self, _conn, _sender, _path, _iface, _name, _args, invocation):
        self.activate()
        invocation.return_value(None)

    def property(self, _conn, _sender, _path, _iface, name):
        properties = {
            "Category": ("s", "ApplicationStatus"), "Id": ("s", APP_ID),
            "Title": ("s", "Drift Drive"), "Status": ("s", "Active"),
            "IconName": ("s", APP_ID), "ItemIsMenu": ("b", False), "Menu": ("o", "/NO_DBUSMENU"),
        }
        return GLib.Variant(*properties[name])

    def close(self):
        Gio.bus_unwatch_name(self.watch)
        self.connection.unregister_object(self.export)


class Application(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.add_main_option("background", 0, GLib.OptionFlags.NONE, GLib.OptionArg.NONE,
                             "Start without opening the window", None)
        for name, description in (("drive-action", "File manager action"), ("local-path", "Selected item")):
            self.add_main_option(name, 0, GLib.OptionFlags.NONE, GLib.OptionArg.STRING, description, None)
        self.window = None
        self.runtime = None
        self.tray = None
        self.startup_error = ""

    def do_startup(self):
        Adw.Application.do_startup(self)
        try:
            self.store = Store()
            self.runtime = Runtime(self, self.store)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            self.store = None
            self.startup_error = str(exc)
        if self.get_dbus_connection():
            self.tray = Tray(self.get_dbus_connection(), self.activate)
        for name, action in (("preferences", self.preferences), ("about", self.about),
                             ("quit", self.request_quit)):
            item = Gio.SimpleAction.new(name, None)
            item.connect("activate", lambda *_args, callback=action: callback())
            self.add_action(item)
        self.set_accels_for_action("app.quit", ["<Primary>q"])
        for signum in (signal.SIGINT, signal.SIGTERM):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signum, self.on_signal)
        self.hold()
        if self.runtime:
            integration.publish(self.runtime)
            for account in self.store.accounts:
                if account.auto_stream:
                    self.runtime.start_stream(account)
            if self.store.accounts and not self.store.accounts[0].paused:
                self.runtime.refresh_account(self.store.accounts[0])

    def on_signal(self):
        self.request_quit()
        return GLib.SOURCE_CONTINUE

    def do_command_line(self, args):
        options = args.get_options_dict()
        if options.contains("drive-action") and self.runtime:
            self.activate()
            action = options.lookup_value("drive-action", None).unpack()
            value = options.lookup_value("local-path", None)
            if not value:
                return 2
            self.window.file_action(action, value.unpack())
        elif not options.contains("background") or self.startup_error:
            self.activate()
        return 0

    def do_activate(self):
        if self.window is None:
            self.window = Window(self)
        self.window.present()

    def refresh(self):
        if self.runtime:
            integration.publish(self.runtime)
        if self.window:
            self.window.render()

    def toast(self, message):
        if self.window:
            self.window.toast(message)

    def save(self):
        try:
            self.store.save()
        except OSError as exc:
            self.toast(f"Could not save settings. {exc}")
            return False
        integration.publish(self.runtime)
        return True

    def preferences(self):
        if self.runtime:
            self.activate()
            self.window.preferences()

    def about(self):
        self.activate()
        self.window.about()

    def request_quit(self):
        if self.runtime:
            self.runtime.shutdown()
        else:
            self.quit()

    def do_shutdown(self):
        if self.runtime:
            integration.publish(self.runtime, clear=True)
        if self.tray:
            self.tray.close()
        Adw.Application.do_shutdown(self)

    def set_autostart(self, enabled):
        def apply():
            self.store.autostart = enabled
            self.save()
            self.toast("Start at login enabled." if enabled else "Start at login disabled.")

        if self.runtime.is_flatpak:
            self.request_background(enabled, apply)
            return
        base = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")
        path = base / "autostart" / f"{APP_ID}.desktop"
        try:
            if enabled:
                executable = shutil.which("drift-drive")
                if not executable:
                    raise RuntimeError("Install Drift Drive before enabling start at login.")
                if any(char in executable for char in '\n\r%"\\`$'):
                    raise RuntimeError("The application path cannot be used in an autostart entry.")
                self.store.write_private(path, "[Desktop Entry]\nType=Application\nName=Drift Drive\n"
                                              f'Exec="{executable}" --background\nTerminal=false\n')
            else:
                path.unlink(missing_ok=True)
        except (OSError, RuntimeError) as exc:
            self.toast(str(exc))
            return
        apply()

    def request_background(self, enabled, on_success):
        bus = self.get_dbus_connection()
        if not bus:
            self.toast("The background portal is unavailable.")
            return
        token = f"drift{secrets.token_hex(8)}"
        client = bus.get_unique_name().lstrip(":").replace(".", "_")
        request_path = f"/org/freedesktop/portal/desktop/request/{client}/{token}"
        portal = "org.freedesktop.portal.Desktop"

        def response(_bus, _sender, _object, _iface, _signal, parameters):
            bus.signal_unsubscribe(watch)
            code, options = parameters.unpack()
            if code == 0 and options.get("autostart") == enabled:
                on_success()
            else:
                self.toast("Desktop start-at-login permission was declined.")

        watch = bus.signal_subscribe(portal, "org.freedesktop.portal.Request", "Response",
                                     request_path, None, Gio.DBusSignalFlags.NONE, response)
        options = {
            "handle_token": GLib.Variant("s", token),
            "reason": GLib.Variant("s", "Keep scheduled Drive folders up to date"),
            "autostart": GLib.Variant("b", enabled),
            "commandline": GLib.Variant("as", ["drift-drive", "--background"]),
        }

        def done(connection, result):
            try:
                connection.call_finish(result)
            except GLib.Error as exc:
                bus.signal_unsubscribe(watch)
                self.toast(exc.message)

        bus.call(portal, "/org/freedesktop/portal/desktop", "org.freedesktop.portal.Background",
                 "RequestBackground", GLib.Variant("(sa{sv})", ("", options)), None,
                 Gio.DBusCallFlags.NONE, 10000, None, done)
