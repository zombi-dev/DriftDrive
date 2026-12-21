"""Render the real GTK screens with local fixtures and no transfer engine."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import gi

gi.require_version("Adw", "1")
gi.require_version("Gtk", "4.0")
gi.require_version("Gsk", "4.0")
from gi.repository import Adw, Gio, GLib, Gtk

from drift_drive import ui
from drift_drive.model import Account, FolderTask, Store
from drift_drive.runtime import Runtime


def capture(window, path, width, height, dark=False):
    scheme = Adw.ColorScheme.FORCE_DARK if dark else Adw.ColorScheme.FORCE_LIGHT
    Adw.StyleManager.get_default().set_color_scheme(scheme)
    window.set_default_size(width, height)
    window.present()
    window.set_focus(None)
    loop = GLib.MainLoop()
    GLib.timeout_add(350, loop.quit)
    loop.run()
    snapshot = Gtk.Snapshot()
    snapshot.scale(1.5, 1.5)
    Gtk.WidgetPaintable.new(window).snapshot(snapshot, window.get_width(), window.get_height())
    texture = window.get_renderer().render_texture(snapshot.to_node(), None)
    if not texture.save_to_png(str(path)):
        raise RuntimeError(f"Unable to save {path}")


def render(root, output):
    Adw.init()
    Gtk.Settings.get_default().set_property("gtk-enable-animations", False)
    app = Adw.Application(application_id="org.example.DriftScreens", flags=Gio.ApplicationFlags.NON_UNIQUE)
    app.register()
    app.store = Store(root / "config", root / "data", root / "cache")
    app.startup_error = ""
    ui.CLIENT_SETTINGS = root / "no-bundled-client.json"
    runtime = app.runtime = SimpleNamespace(details={}, operations={}, streams={}, failures={},
                                            failed_checks=set(), events={}, is_flatpak=False)
    runtime.account_status = lambda a: Runtime.account_status(runtime, a)
    window = ui.Window(app)
    capture(window, output / "setup.png", 900, 555)
    fixture = root / "sample.json"
    fixture.write_text(json.dumps({"installed": {"client_id": "example.apps.googleusercontent.com",
                                                  "client_secret": "fixture"}}))
    window.choose_file = lambda title, callback: callback(fixture)
    window.choose_client()
    assert window.client_path().is_file()
    assert window.sidebar.get_last_child().get_label() == "Sign in with Google"
    window.destroy()

    account = Account("Mira Chen", "mira@example.org", id="a4c6820e" + "0" * 24, auto_stream=True,
                      computers={"sample-laptop": "Travel laptop"})
    app.store.accounts.append(account)
    photo_config = app.store.remote_config(account.id, photos=True)
    photo_config.parent.mkdir(parents=True)
    photo_config.touch()
    runtime.details[account.id] = ([], {"used": 8_420_000_000, "total": 15_000_000_000})
    mount = Path("/home/mira/Google Drive")
    runtime.streams[(account.id, "")] = SimpleNamespace(ready=True, offline=False, webdav=False,
                                                         uri=mount.as_uri(), folder=mount)
    for mode, local, remote in [
        ("pin_folder", "Field notes", "Research/Field notes"),
        ("mirror", "Portfolio", "Studio/Portfolio"),
        ("photos", "Camera", "Coastal walks"),
        ("computer_backup", "Sketches", "Drift Drive Backups/studio (a4c6820e)/Sketches"),
    ]:
        app.store.tasks.append(FolderTask(account.id, mode, f"/home/mira/{local}", remote,
                                          ready=True, last_ok="2026-09-12T15:24:00"))
    window = ui.Window(app)
    for page, height in (("drive", 815), ("computers", 855), ("folders", 855)):
        window.tab = page
        window.render()
        capture(window, output / f"{page}.png", 1000, height, dark=page == "computers")
    window.destroy()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    target = parser.parse_args().output
    target.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as folder:
        render(Path(folder), target)
