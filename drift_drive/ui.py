from datetime import datetime
import os
from pathlib import Path
import re
from urllib.parse import urlencode

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from . import APP_ID, VERSION
from . import integration
from .backend import Cancelled, drive_url
from .computers import COMPUTERS_URL, PREFIX, discover, root_id
from .model import Account, BACKUP_FOLDER, FolderTask, device_name, overlaps
from .oauth import import_client
from .pins import pin_path

CLIENT_SETTINGS = Path(__file__).resolve().parents[1] / "oauth-client.json"
SETUP_GUIDE = "https://github.com/zombi-dev/DriftDrive/blob/main/docs/google-setup.md"
TYPES = {
    "mirror": "Two-way mirror",
    "backup": "Drive backup",
    "computer_backup": "This computer backup",
    "offline": "Offline folder copy",
    "file": "Offline file copy",
    "photos": "Photos backup",
    "pin": "Pinned file",
    "pin_folder": "Pinned folder",
}

CSS = """
  .workspace { padding: 22px 30px 30px; }
  .account-side { padding: 16px 12px; }
  .account-button { padding: 10px 12px; border-radius: 8px; }
  .account-current { background: alpha(@accent_color, 0.15); }
  .connection {
    color: #f0f9f8;
    background-color: #143836;
    border-radius: 15px;
    padding: 20px 23px;
  }
  .connection .dim-label { color: #bee3db; opacity: 1; }
  .connection .pill {
    color: #d9fbe8;
    background: #205753;
    border-radius: 999px;
    padding: 5px 12px;
  }
  .connection .title-1 { font-weight: 750; }
  .stream-copy { padding: 8px; }
  .status-error { color: @error_color; }
"""


def box(vertical=True, spacing=0, **kwargs):
    orientation = Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL
    return Gtk.Box(orientation=orientation, spacing=spacing, **kwargs)


def label(text="", style=None, **kwargs):
    widget = Gtk.Label(label=text, xalign=0, **kwargs)
    if style:
        widget.add_css_class(style)
    return widget


def button(text, action, style=None):
    widget = Gtk.Button(label=text, valign=Gtk.Align.CENTER)
    widget.connect("clicked", lambda *_: action())
    if style:
        widget.add_css_class(style)
    return widget


def icon_button(icon, tooltip, action):
    widget = Gtk.Button(icon_name=icon, tooltip_text=tooltip, valign=Gtk.Align.CENTER)
    widget.connect("clicked", lambda *_: action())
    return widget


def scroll(child):
    return Gtk.ScrolledWindow(child=child, hscrollbar_policy=Gtk.PolicyType.NEVER,
                              vscrollbar_policy=Gtk.PolicyType.AUTOMATIC, vexpand=True)


def section(title, description=""):
    group = Adw.PreferencesGroup(title=title)
    if description:
        group.set_description(description)
    return group


def row(title, subtitle="", *widgets):
    item = Adw.ActionRow(title=title, subtitle=subtitle, use_markup=False)
    item.set_title_lines(2)
    item.set_subtitle_lines(3)
    for widget in widgets:
        item.add_suffix(widget)
    return item


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Drift Drive", default_width=930, default_height=690)
        self.app = app
        self.store = app.store
        self.runtime = app.runtime
        self.account_id = ""
        self.target = {}
        self.tab = "drive"
        self.activity_view = None
        self.connect("close-request", self.close_window)

        theme = Gtk.IconTheme.get_for_display(self.get_display())
        theme.add_search_path(str(Path(__file__).resolve().parent.parent / "assets" / "icons"))
        provider = Gtk.CssProvider()
        provider.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(self.get_display(), provider,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        self.sidebar = box(spacing=10)
        self.sidebar.add_css_class("account-side")
        self.content = box()
        self.content_scroll = scroll(self.content)
        split = Adw.OverlaySplitView(sidebar=scroll(self.sidebar), content=self.content_scroll)
        split.set_sidebar_width_fraction(0.25)
        split.set_min_sidebar_width(218)
        split.set_max_sidebar_width(280)
        self.split = split
        breakpoint = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 690sp"))
        breakpoint.add_setter(split, "collapsed", True)
        breakpoint.add_setter(split, "show-sidebar", False)
        self.add_breakpoint(breakpoint)

        top = Adw.HeaderBar()
        top.set_title_widget(Adw.WindowTitle(title="Drift Drive"))
        top.pack_start(icon_button("sidebar-show-symbolic", "Toggle accounts", self.toggle_sidebar))
        menu = Gio.Menu()
        menu.append("Preferences", "app.preferences")
        menu.append("About Drift Drive", "app.about")
        menu.append("Quit", "app.quit")
        top.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu,
                                     tooltip_text="Application menu"))
        toolbar = Adw.ToolbarView(content=split)
        toolbar.add_top_bar(top)
        self.toasts = Adw.ToastOverlay(child=toolbar)
        self.set_content(self.toasts)
        self.render()

    def toggle_sidebar(self):
        self.split.set_show_sidebar(not self.split.get_show_sidebar())

    def close_window(self, *_):
        if self.runtime and (self.runtime.streams or self.runtime.operations or self.store.tasks
                             or self.store.autostart):
            self.set_visible(False)
            return True
        self.app.quit()
        return True

    def toast(self, message):
        self.toasts.add_toast(Adw.Toast(title=str(message).replace("\n", "  ")[:280]))

    def active(self):
        return next((account for account in self.store.accounts if account.id == self.account_id), None)

    def choose_account(self, account):
        self.account_id = account.id
        self.render()
        if self.split.get_collapsed():
            self.split.set_show_sidebar(False)
        if account.id not in self.runtime.details and not account.paused:
            self.runtime.refresh_account(account)

    def render(self):
        if self.app.startup_error:
            self.content.append(Adw.StatusPage(title="Settings could not be opened",
                                               description=self.app.startup_error,
                                               icon_name="dialog-error-symbolic"))
            return
        for container in (self.sidebar, self.content):
            while child := container.get_first_child():
                container.remove(child)
        self.activity_view = None
        title = label("Accounts", "heading")
        title.set_margin_start(8)
        self.sidebar.append(title)
        if not self.active() and self.store.accounts:
            self.account_id = self.store.accounts[0].id
        for account in self.store.accounts:
            label_box = box(spacing=2, hexpand=True)
            label_box.append(label(account.label, "heading", ellipsize=3))
            if account.email and account.email != account.label:
                label_box.append(label(account.email, "dim-label", ellipsize=3))
            card = box(False, 9)
            card.append(Gtk.Image(icon_name="avatar-default-symbolic"))
            card.append(label_box)
            connect = Gtk.Button(child=card, tooltip_text=account.email or account.label)
            connect.add_css_class("account-button")
            connect.add_css_class("flat")
            if account.id == self.account_id:
                connect.add_css_class("account-current")
            connect.connect("clicked", lambda _, item=account: self.choose_account(item))
            self.sidebar.append(connect)
        configured = self.client_path().is_file()
        if configured:
            self.sidebar.append(button("Sign in with Google", self.sign_in))
        else:
            self.sidebar.append(button("Import JSON", self.choose_client))

        account = self.active()
        if not account:
            empty = Adw.StatusPage(icon_name=APP_ID)
            empty.set_vexpand(True)
            actions = box(spacing=8, halign=Gtk.Align.CENTER)
            if configured:
                empty.set_title("Connect your Google Drive")
                empty.set_description("Stream files on demand, mirror folders for offline work, "
                                      "or back up folders from this computer.")
                actions.append(button("Sign in with Google", self.sign_in, "suggested-action"))
                if not CLIENT_SETTINGS.is_file():
                    actions.append(button("Replace OAuth JSON", self.choose_client, "flat"))
            else:
                empty.set_title("Set up Google Drive")
                empty.set_description("Create a Desktop app OAuth client in Google Cloud. "
                                      "Import its JSON file once, then sign in with Google.")
                actions.append(button("Import JSON", self.choose_client, "suggested-action"))
                actions.append(Gtk.LinkButton(uri=SETUP_GUIDE, label="Open setup guide"))
            empty.set_child(actions)
            self.content.append(empty)
            return
        workspace = box(spacing=16, hexpand=True, vexpand=True)
        workspace.add_css_class("workspace")
        banner = box(spacing=8)
        banner.add_css_class("connection")
        banner.append(label("Google Drive", "dim-label"))
        banner.append(label(account.label, "title-1", wrap=True))
        if account.email and account.email != account.label:
            banner.append(label(account.email, "dim-label", wrap=True))
        pill = label(self.runtime.account_status(account), "pill", halign=Gtk.Align.START)
        banner.append(pill)
        workspace.append(banner)
        stack = Gtk.Stack(hhomogeneous=False, vhomogeneous=False)
        for name, tab_title, page in (
            ("drive", "Drive", self.drive_page(account)),
            ("computers", "Computers", self.computers_page(account)),
            ("folders", "Folders", self.folders_page(account)),
            ("activity", "Activity", self.activity_page()),
        ):
            stack.add_titled(page, name, tab_title)
        stack.set_visible_child_name(self.tab)
        stack.connect("notify::visible-child-name", self.select_tab)
        workspace.append(Gtk.StackSwitcher(stack=stack, halign=Gtk.Align.START))
        workspace.append(stack)
        self.content.append(workspace)
        self.update_activity()

    def select_tab(self, stack, _):
        self.tab = stack.get_visible_child_name()

    def targets(self, account, shared=True):
        drives, _ = self.runtime.details.get(account.id, ([], {}))
        options = [("", "My Drive")]
        if shared:
            options.append(("shared-with-me", "Shared with me (read-only)"))
        options += [(item["id"], item["name"]) for item in drives
                    if isinstance(item.get("id"), str) and isinstance(item.get("name"), str)]
        options += [(PREFIX + key, f"Computers / {name}") for key, name in account.computers.items()]
        return options

    def computers_page(self, account):
        panel = box(spacing=14)
        local = section("This computer", "Optional one-way backups to My Drive. "
                        "This does not register a device in Google Drive’s Computers list.")
        destination = self.store.computer_backup_root(account)
        local.add(row("Back up to My Drive", f"My Drive / {destination.replace('/', ' / ')}",
                      button("Add backup", lambda: self.choose_file(
                          "Choose a folder to back up", lambda path: self.review_computer_backup(account, path),
                          folder=True), "suggested-action")))
        for job in self.store.tasks:
            if job.account == account.id and job.mode == "computer_backup":
                local.add(self.workflow_row(account, job))
        panel.append(local)

        group = section("Google Drive Computers", "Link computers already listed in Google Drive. "
                        "Select an existing folder on a linked computer to sync changes.")
        busy = ("computers", account.id) in self.runtime.operations
        address = COMPUTERS_URL + "?" + urlencode({"authuser": account.email})
        group.add(row("Registered devices", "Check the devices connected to this account.",
                      button("Open in Drive", lambda: self.open_uri(address))))
        if busy:
            group.add(row("Looking for computer folders…", "Checking Drive folder metadata only."))
        else:
            group.add(row("Link an existing computer", "Find computers or paste a computer’s Drive link.",
                          button("Find computers", lambda: self.discover_computers(account)),
                          button("Add link", lambda: self.computer_link(account))))
        panel.append(group)

        def select(drive):
            self.target[account.id] = drive
            self.tab = "drive"
            self.render()

        def forget(key):
            drive = PREFIX + key
            if ((account.id, drive) in self.runtime.streams or self.runtime.account_busy(account)
                    or any(task.account == account.id and task.drive == drive for task in self.store.tasks)):
                self.toast("Stop transfers and remove workflows for this computer first.")
                return
            name = account.computers.pop(key)
            if not self.app.save():
                account.computers[key] = name
            if self.target.get(account.id) == drive:
                self.target.pop(account.id, None)
            self.render()

        linked = section("Linked computers")
        for key, name in account.computers.items():
            drive = PREFIX + key
            item = Adw.ExpanderRow(title=name, subtitle="Computers / " + name, use_markup=False)
            item.add_suffix(button("Browse", lambda d=drive: select(d), "suggested-action"))
            item.add_row(row("Sync a folder", "Select an existing folder on this computer.",
                             button("Choose folder", lambda d=drive: self.computer_folder(account, d))))
            item.add_row(row("Manage connection", "Unlink keeps the files in Google Drive.",
                             button("Open on web", lambda k=key: self.open_uri(drive_url(account.email, k))),
                             button("Unlink", lambda k=key: forget(k))))
            linked.add(item)
        if account.computers:
            panel.append(linked)
        return panel

    def review_computer_backup(self, account, path):
        try:
            job = self.store.plan_computer_backup(account, path)
        except (OSError, ValueError) as exc:
            self.toast(str(exc))
            return
        details = section("This computer")
        for title, value in (("Google account", account.email or account.label),
                             ("Local folder", job.local),
                             ("Destination", "My Drive / " + job.remote.replace("/", " / "))):
            detail = row(title, value)
            detail.set_subtitle_lines(0)
            details.add(detail)

        def start():
            try:
                if any(stream.folder and overlaps(Path(job.local), Path(stream.folder))
                       for stream in self.runtime.streams.values()):
                    raise ValueError("Choose a folder outside a streaming mount.")
                self.store.add_task(job)
            except (OSError, ValueError) as exc:
                self.toast(str(exc))
                return
            self.schedule_job(job)

        timing = ("Uploads will start when you resume syncing." if account.paused
                  else "Uploads will start now.")
        self.confirm("Back up to My Drive?",
                     f"{timing} Drift Drive backs up new and changed files while it runs. "
                     "Deleting a local file keeps the copy in Drive. "
                     "This backup stays separate from Google Drive Computers.",
                     "Add backup" if account.paused else "Start backup", start, extra=details)

    def computer_link(self, account):
        field = Gtk.Entry(placeholder_text="https://drive.google.com/drive/folders/…")
        self.confirm("Link an existing computer", "Paste the computer’s link from Drive.", "Check link",
                     lambda: self.discover_computers(account, field.get_text()), extra=field)

    def computer_folder(self, account, drive):
        def finished(names, error):
            if error or not names:
                self.toast(str(error) if error else "This computer has no available folders.")
                return
            group = section("Computer folders")
            folder = Adw.ComboRow(title="Folder", use_markup=False, model=Gtk.StringList.new(names))
            modes = ["mirror", "backup", "pin_folder"]
            mode = Adw.ComboRow(title="Action", model=Gtk.StringList.new([TYPES[m] for m in modes]))
            group.add(folder)
            group.add(mode)

            def selected():
                path = names[folder.get_selected()]
                choice = modes[mode.get_selected()]
                if choice == "pin_folder":
                    self.ask_pin(account, drive, path)
                else:
                    self.add_job(account, choice, drive, path)

            self.confirm("Choose a folder", "Changes may reach other devices syncing with this computer.",
                         "Continue", selected, extra=group)

        if self.runtime.background(("computers", account.id),
                lambda cmd: self.runtime.engine.computer_folders(account.id, drive, cmd), finished):
            self.toast("Loading computer folders…")

    def discover_computers(self, account, link=None):
        def finished(results, error):
            if error:
                self.toast(str(error))
                return
            choices = {key: Gtk.CheckButton(label=name, active=link is not None)
                       for key, name in results.items() if key not in account.computers}
            if not choices:
                self.toast("No additional computer folders found.")
                return
            content = box(spacing=8)
            for option in choices.values():
                content.append(option)

            def save():
                if account not in self.store.accounts:
                    return
                old = account.computers.copy()
                account.computers.update({k: results[k] for k, opt in choices.items() if opt.get_active()})
                if not self.app.save():
                    account.computers = old
                self.render()

            self.confirm("Link existing computers", "Only select folders shown in Drive’s Computers view. "
                         "Other parentless folders can also appear here.", "Link", save, extra=content)

        self.runtime.background(("computers", account.id),
                                lambda cmd: discover(self.runtime.engine, account, cmd, link), finished)

    def drive_page(self, account):
        panel = box(spacing=17)
        group = section("File access")
        options = self.targets(account)
        drive = self.target.get(account.id, "")
        if drive not in dict(options):
            drive = ""
        selected = next(index for index, (key, _) in enumerate(options) if key == drive)
        choose = Adw.ComboRow(title="Drive location", use_markup=False,
                              model=Gtk.StringList.new([name for _, name in options]), selected=selected)

        def changed(widget, _):
            if widget.get_selected() < len(options):
                self.target[account.id] = options[widget.get_selected()][0]
                self.render()

        choose.connect("notify::selected", changed)
        group.add(choose)
        key = (account.id, drive)
        stream = self.runtime.streams.get(key)
        connecting = ("mount", key) in self.runtime.operations
        if stream and stream.ready:
            if stream.offline:
                group.add(row("Offline view", "Only downloaded pins are shown. Open a pin under Folders to edit it."))
            if stream.webdav:
                group.add(row("WebDAV is streaming", stream.uri,
                              button("Connection details", lambda: self.webdav(stream)),
                              button("Stop", lambda: self.runtime.stop_stream(key))))
            else:
                group.add(row("Streaming folder", str(stream.folder),
                              button("Open folder", lambda: self.open_uri(stream.uri), "suggested-action"),
                              button("Stop", lambda: self.runtime.stop_stream(key))))
        elif stream or connecting:
            group.add(row("Starting stream…" if not stream or not stream.stopping else "Stopping…"))
        else:
            actions = [button("Start streaming" if not self.runtime.is_flatpak else "Start WebDAV",
                              lambda: self.runtime.start_stream(account, drive), "suggested-action")]
            if not self.runtime.is_flatpak:
                actions.append(button("Use WebDAV",
                                      lambda: self.runtime.start_stream(account, drive, use_webdav=True)))
            group.add(row("Stream on demand",
                          "Files appear in your file manager as you open them.", *actions))
        if not drive and not self.runtime.is_flatpak and stream is None and not connecting:
            group.add(row("Mount folder", str(self.runtime.default_mount(account, "")),
                          button("Change", lambda: self.set_mount(account))))
        pinned = [j for j in self.store.tasks if j.account == account.id and j.drive == drive and j.is_pin]
        pin_actions = [button("Pin by path", lambda: self.ask_pin(account, drive))]
        if not stream and not connecting and any(job.ready for job in pinned):
            pin_actions.append(button("Mount offline", lambda: self.runtime.start_stream(
                account, drive, offline=True)))
        group.add(row("Available offline", f"{len(pinned)} pinned. Manage local copies in Folders.", *pin_actions))
        panel.append(group)

        account_group = section("Account")
        _, quota = self.runtime.details.get(account.id, ([], {}))
        used = GLib.format_size(quota["used"]) if isinstance(quota.get("used"), int) else ""
        total = GLib.format_size(quota["total"]) if isinstance(quota.get("total"), int) else ""
        storage = f"{used} used of {total}" if used and total else (f"{used} used" if used else "")
        failed = account.id in self.runtime.failed_checks
        if failed:
            storage = "Couldn’t refresh Drive. See Activity for details or sign in again."
        account_group.add(row("Open in Google Drive", storage,
                              button("Retry" if failed else "Refresh", lambda: self.runtime.refresh_account(account)),
                              button("Open website", lambda: self.open_uri(drive_url(account.email)))))
        account_group.add(row("Find a file or folder", "Copy its Drive link or open sharing in your browser.",
                              button("Find by path", lambda: self.find_path(account, drive))))
        automatic = Adw.SwitchRow(title="Stream My Drive when Drift Drive starts",
                                  active=account.auto_stream)
        automatic.connect("notify::active",
                          lambda w, _: self.set_account(account, "auto_stream", w.get_active()))
        account_group.add(automatic)
        account_group.add(row("Remove this connection", "Local files and Drive data stay in place.",
                              button("Sign in again", lambda: self.sign_in(account)),
                              button("Disconnect", lambda: self.disconnect(account), "destructive-action")))
        panel.append(account_group)
        return panel

    def ask_pin(self, account, drive, name=""):
        field = Gtk.Entry(placeholder_text="Path from the selected drive", text=name)
        self.confirm("Make available offline", "Download this file or folder. Edits to existing "
                     "offline files sync when connected. Conflicting edits are kept for review. "
                     "Google Docs, Sheets and Slides require a browser.", "Pin",
                     lambda: self.pin(account, drive, field.get_text()), extra=field)

    def pin(self, account, drive, name):
        if not name:
            self.toast("Choose a file or folder inside the drive.")
            return

        def checked(info, error):
            if error:
                self.toast(str(error))
                return
            try:
                job = self.store.add_pin(account, drive, name, info["IsDir"])
            except ValueError as exc:
                self.toast(str(exc))
                return
            if not self.app.save():
                self.store.tasks.remove(job)
                return
            self.runtime.sync_job(job)
            self.toast("Pin added. Check Folders for download status.")
            self.render()

        if not self.runtime.background(("lookup", account.id),
                lambda cmd: self.runtime.engine.lookup(account.id, name, drive, cmd), checked):
            self.toast("Wait for the current lookup to finish.")

    def folders_page(self, account):
        panel = box(spacing=16)
        controls = box(False, 8)
        controls.append(button("Add folder workflow", lambda: self.add_job(account), "suggested-action"))
        controls.append(button("Resume syncing" if account.paused else "Pause syncing",
                               lambda: self.pause_account(account)))
        panel.append(controls)
        photos = section("Google Photos")
        if self.store.remote_config(account.id, photos=True).is_file():
            photos.add(row("Photo and video backup", "Uploads go to albums created by Drift Drive.",
                           button("Add backup", lambda: self.add_job(account, initial="photos")),
                           button("Reconnect", lambda: self.sign_in(account, photos=True))))
        else:
            photos.add(row("Photo and video backup", "Connect the same Google account, then choose a folder.",
                           button("Connect Photos", lambda: self.sign_in(account, photos=True))))
        panel.append(photos)
        group = section("Scheduled folders")
        jobs = [job for job in self.store.tasks if job.account == account.id]
        if not jobs:
            group.set_description("Add a two-way mirror, a local backup, or a copy for offline access.")
        for job in jobs:
            group.add(self.workflow_row(account, job))
        panel.append(group)
        return panel

    def workflow_row(self, account, job):
        running = ("sync", job.id) in self.runtime.operations
        tag = "Running…" if running else "Paused" if not job.enabled or account.paused else "Scheduled"
        if job.id in self.runtime.failures and not running and job.enabled and not account.paused:
            tag = "Needs attention"
        if job.last_ok and tag == "Scheduled":
            tag = "Last synced " + datetime.fromisoformat(job.last_ok).astimezone().strftime("%H:%M %d %b")
        destination = "My Drive" if job.mode == "computer_backup" else job.remote or "My Drive"
        subtitle = f"{TYPES[job.mode]}  •  {destination}\n{tag}"
        item = Adw.ExpanderRow(title=Path(job.local).name, subtitle=subtitle, use_markup=False)
        item.add_row(row("Offline copy" if job.is_pin else "Local folder", job.local,
                         icon_button("folder-open-symbolic", "Open offline copy" if job.is_pin else "Open folder",
                                     lambda current=job: self.open_uri(Path(current.local).as_uri()))))
        if job.mode == "computer_backup":
            link = button("Open in Drive", lambda: self.open_computer_backup(account, job))
            link.set_sensitive(job.ready)
            item.add_row(row("My Drive", job.remote.replace("/", " / "), link))
        if job.id in self.runtime.failures:
            item.add_row(row("Latest error", self.runtime.failures[job.id]))
        item.add_row(row("Workflow controls", "",
                         button("Pause" if job.enabled else "Resume", lambda current=job: self.toggle_job(current)),
                         button("Stop" if running else "Run now", lambda current=job: self.run_job(current)),
                         button("Unpin" if job.is_pin else "Remove", lambda current=job: self.remove_job(current))))
        return item

    def open_computer_backup(self, account, job):
        def found(info, error):
            if error:
                self.toast(str(error))
                return
            if not info or not info.get("IsDir") or not info.get("ID"):
                self.toast("The backup folder is unavailable.")
                return
            self.open_uri(drive_url(account.email, info["ID"]))

        if not self.runtime.background(("lookup", account.id),
                lambda cmd: self.runtime.engine.lookup(account.id, job.remote, "", cmd), found):
            self.toast("Wait for the current lookup to finish.")

    def activity_page(self):
        self.activity_view = Gtk.TextView(editable=False, cursor_visible=False, monospace=True,
                                          wrap_mode=Gtk.WrapMode.WORD_CHAR, top_margin=12, bottom_margin=12,
                                          left_margin=12, right_margin=12, height_request=280)
        frame = Gtk.Frame(child=scroll(self.activity_view))
        return frame

    def update_activity(self):
        if self.activity_view:
            lines = self.runtime.events.get(self.account_id, [])
            content = "\n".join(f"{stamp}  {message}" for stamp, message in reversed(lines))
            self.activity_view.get_buffer().set_text(content or "Transfers and streaming events appear here.")

    def open_uri(self, uri):
        if not uri:
            return

        def finished(_, result):
            try:
                Gio.AppInfo.launch_default_for_uri_finish(result)
            except GLib.Error:
                self.toast("No app could open this location. You can copy the address and open it manually.")

        Gio.AppInfo.launch_default_for_uri_async(uri, None, None, finished)

    def copy(self, text, value):
        Gdk.Display.get_default().get_clipboard().set(value)
        self.toast(text)

    def confirm(self, heading, body, action, callback, destructive=False, extra=None):
        dialog = Adw.AlertDialog(heading=heading, body=body)
        if extra:
            dialog.set_extra_child(extra)
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("confirm", action)
        appearance = Adw.ResponseAppearance.DESTRUCTIVE if destructive else Adw.ResponseAppearance.SUGGESTED
        dialog.set_response_appearance("confirm", appearance)
        dialog.set_close_response("cancel")
        dialog.set_default_response("confirm")
        dialog.connect("response", lambda _, response: callback() if response == "confirm" else None)
        dialog.present(self)

    def choose_file(self, title, callback, folder=False):
        picker = Gtk.FileDialog(title=title, modal=True)

        def selected(dialog, result):
            try:
                file = dialog.select_folder_finish(result) if folder else dialog.open_finish(result)
                if file.get_path():
                    callback(file.get_path())
                else:
                    self.toast("Choose a local file or folder.")
            except GLib.Error as exc:
                if not exc.matches(Gtk.dialog_error_quark(), Gtk.DialogError.DISMISSED):
                    self.toast(exc.message)

        if folder:
            picker.select_folder(self, None, selected)
        else:
            picker.open(self, None, selected)

    def client_path(self):
        if CLIENT_SETTINGS.is_file():
            return CLIENT_SETTINGS
        return self.store.config / "oauth-client.json"

    def choose_client(self, then=None):
        def picked(path):
            try:
                import_client(self.store, path)
            except (OSError, RuntimeError) as exc:
                self.toast(str(exc))
                return
            self.render()
            self.toast("Desktop OAuth client saved for future sign-ins.")
            if then:
                then()

        self.choose_file("Import Desktop app OAuth JSON", picked)

    def sign_in(self, account=None, photos=False, then=None):
        if any(key[0] == "signin" for key in self.runtime.operations):
            self.toast("Finish the current Google sign-in first.")
            return
        if account and not photos and self.runtime.account_busy(account):
            self.toast("Stop this account’s streams and transfers before signing in again.")
            return
        settings = self.client_path()
        if not settings.is_file():
            self.choose_client(lambda: self.sign_in(account, photos, then))
            return
        item = account or Account(label="Google Drive")
        signin = ("signin", item.id)
        waiting = Adw.AlertDialog(heading="Waiting for Google",
                                  body="Complete the sign-in window in your browser.")
        launch = Gtk.LinkButton(label="Open sign-in in browser", visible=False)
        waiting.set_extra_child(launch)
        waiting.add_response("cancel", "Cancel sign-in")
        waiting.set_close_response("cancel")

        def cancel(*_):
            if command := self.runtime.operations.get(signin):
                command.stop()

        def browser(uri):
            def show():
                launch.set_uri(uri)
                launch.set_visible(True)
                self.open_uri(uri)
                return GLib.SOURCE_REMOVE
            GLib.idle_add(show)

        def finished(user, error):
            waiting.close()
            if error:
                if not isinstance(error, Cancelled):
                    self.toast(str(error))
                    self.runtime.emit(item.id, str(error))
                return
            if not photos and account is None:
                item.email = next((user.get(key) for key in ("email", "emailAddress", "Email") if user.get(key)), "")
                item.label = next((user.get(key) for key in ("name", "displayName", "Name") if user.get(key)),
                                  item.email or "Google Drive")
                self.store.accounts.append(item)
                self.account_id = item.id
                if not self.app.save():
                    self.store.accounts.remove(item)
                    self.store.remote_config(item.id).unlink(missing_ok=True)
                    return
                self.runtime.refresh_account(item)
            elif not photos:
                self.runtime.refresh_account(item)
            self.toast("Google Photos connected." if photos else "Drive connected.")
            if then:
                then()

        waiting.connect("response", cancel)
        self.runtime.background(signin,
                                lambda cmd: self.runtime.engine.authenticate(
                                    item, settings, cmd, browser, photos),
                                finished)
        waiting.present(self)

    def add_job(self, account, initial="mirror", selected_drive=None, initial_path=""):
        content = box(spacing=13)
        group = section("What should Drift Drive do?")
        modes = ["mirror", "backup", "offline", "file", "photos"]
        kind = Adw.ComboRow(title="Workflow", model=Gtk.StringList.new([TYPES[m] for m in modes]),
                            selected=modes.index(initial))
        group.add(kind)
        options = self.targets(account, shared=False)
        target = Adw.ComboRow(title="Drive location", use_markup=False,
                              model=Gtk.StringList.new([name for _, name in options]))
        preferred = self.target.get(account.id, "") if selected_drive is None else selected_drive
        target.set_selected(next((i for i, (key, _) in enumerate(options) if key == preferred), 0))
        group.add(target)
        content.append(group)
        remote = Gtk.Entry(placeholder_text="Folder path in Drive", text=initial_path)
        content.append(remote)
        local = Gtk.Entry(placeholder_text="Local folder", editable=False, hexpand=True)
        location = box(False, 6)
        location.append(local)
        location.append(button("Choose folder", lambda: self.choose_file(
            "Choose a local folder", local.set_text, folder=True)))
        content.append(location)
        hint = label("", "dim-label", wrap=True, max_width_chars=60)
        content.append(hint)

        def update(*_):
            mode = modes[kind.get_selected()]
            notes = {
                "mirror": "Use an empty folder. Edits and deletions propagate both ways.",
                "backup": "Upload new and changed files. Deleting a local file keeps its cloud copy.",
                "offline": "Download files that are missing locally. Use a mirror for updates in both directions.",
                "file": "Download this file if it is missing locally.",
                "photos": "Upload new photos and videos. Subfolders create separate albums. "
                          "Existing filenames are skipped. Removing local media keeps the Google Photos copy.",
            }
            hint.set_text(notes[mode])
            target.set_visible(mode != "photos")
            computer = root_id(options[target.get_selected()][0])
            if computer and mode in ("mirror", "backup"):
                hint.set_text(notes[mode] + " Use a path inside an existing computer folder.")
                remote.set_placeholder_text("Existing folder in Computers")
                return
            remote.set_placeholder_text({
                "mirror": "Drive folder (leave blank for the root)",
                "backup": "Destination in Drive (blank uses Drift Drive Backups)",
                "offline": "Drive folder (leave blank for the root)",
                "file": "File path in Drive",
                "photos": "New or app-created album name",
            }[mode])

        kind.connect("notify::selected", update)
        target.connect("notify::selected", update)
        update()

        def save():
            mode = modes[kind.get_selected()]
            cloud_path = remote.get_text().strip()
            local_path = local.get_text()
            if mode == "backup" and not cloud_path:
                if root_id(options[target.get_selected()][0]):
                    self.toast("Choose a folder on the computer for the backup.")
                    return
                cloud_path = f"{BACKUP_FOLDER}/{device_name()}/{Path(local_path).name}"
            if mode == "photos":
                if not cloud_path or "/" in cloud_path or not local_path:
                    self.toast("Choose a folder and enter an album name without slashes.")
                    return
                if not self.store.remote_config(account.id, photos=True).exists():
                    self.sign_in(account, photos=True, then=save)
                    return
            try:
                job = FolderTask(account.id, mode, local_path, cloud_path,
                                 "" if mode == "photos" else options[target.get_selected()][0])
                self.store.add_task(job)
            except (OSError, ValueError) as exc:
                self.toast(str(exc))
                self.add_job(account, initial=mode)
                return
            self.schedule_job(job)

        self.confirm("Add a folder workflow", "", "Add workflow", save, extra=content)

    def schedule_job(self, job):
        if not self.app.save():
            self.store.tasks.remove(job)
            return
        self.runtime.sync_job(job)
        self.render()

    def run_job(self, job):
        command = self.runtime.operations.get(("sync", job.id))
        if command:
            command.stop()
        elif not self.runtime.sync_job(job):
            self.toast("Resume syncing to run this workflow.")

    def toggle_job(self, job):
        job.enabled = not job.enabled
        if not job.enabled and (command := self.runtime.operations.get(("sync", job.id))):
            command.stop()
        self.runtime.next_run.pop(job.id, None)
        if not self.app.save():
            # Never start an unsaved transfer or undo a user's request to pause.
            job.enabled = False
        self.render()

    def remove_job(self, job):
        if ("sync", job.id) in self.runtime.operations:
            self.toast("Stop this workflow before removing it.")
            return

        def remove():
            if ("sync", job.id) in self.runtime.operations:
                self.toast("Wait for the transfer to finish.")
                return
            if job.is_pin:
                try:
                    path = pin_path(self.store, job)
                    if path.exists():
                        Gio.File.new_for_path(str(path)).trash(None)
                except (OSError, ValueError, GLib.Error) as exc:
                    self.toast(str(exc))
                    return
            self.store.tasks.remove(job)
            self.runtime.next_run.pop(job.id, None)
            self.runtime.failures.pop(job.id, None)
            self.app.save()
            self.render()

        if job.is_pin:
            self.confirm("Remove offline pin?", "The local copy, including any pending edits, moves to Trash. "
                         "Google Drive files are unchanged.", "Unpin", remove, destructive=True)
            return
        self.confirm("Remove this workflow?", "Files and recovery copies stay where they are.",
                     "Remove workflow", remove, destructive=True)

    def pause_account(self, account):
        account.paused = not account.paused
        for job in self.store.tasks:
            if job.account != account.id:
                continue
            if account.paused and (command := self.runtime.operations.get(("sync", job.id))):
                command.stop()
            self.runtime.next_run.pop(job.id, None)
        self.app.save()
        if not account.paused:
            self.runtime.refresh_account(account)
        self.render()

    def set_account(self, account, field, value):
        setattr(account, field, value)
        self.app.save()

    def set_mount(self, account):
        def set_path(path):
            try:
                selected = self.store.local_folder(path)
                if os.path.ismount(selected) or any(selected.iterdir()):
                    raise ValueError("Select an empty directory for the streaming drive.")
            except (OSError, ValueError) as exc:
                self.toast(str(exc))
                return
            self.set_account(account, "mount", str(selected))
            self.render()

        self.choose_file("Choose an empty mount folder", set_path, folder=True)

    def disconnect(self, account):
        def remove():
            try:
                self.runtime.disconnect(account)
            except (OSError, RuntimeError) as exc:
                self.toast(str(exc))
            self.render()

        self.confirm("Disconnect this account?", "This removes the saved sign-in and its scheduled workflows.",
                     "Disconnect", remove, destructive=True)

    def webdav(self, stream):
        uri = stream.uri
        details = box(spacing=8)
        for title, value, selectable in (("Address", uri, True), ("Username", "drift", True)):
            details.append(label(title, "heading"))
            details.append(label(value, selectable=selectable))
        details.append(button("Copy password", lambda: self.copy("Session password copied.", stream.password)))
        details.append(button("Copy address", lambda: self.copy("Address copied.", uri)))
        desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").casefold()
        file_manager_uri = uri.replace("dav://", "webdav://", 1) if "kde" in desktop else uri
        self.confirm("Connect your file manager", "Use the address, username and session password below.",
                     "Open file manager", lambda: self.open_uri(file_manager_uri), extra=details)

    def find_path(self, account, drive):
        path = Gtk.Entry(placeholder_text="For example Work/Budget.xlsx")

        def found(item, error):
            if error:
                self.toast(str(error))
                return
            file_id = item.get("OrigID") or item.get("ID", "")
            if not re.fullmatch(r"[A-Za-z0-9_-]+", file_id):
                self.toast("Drive did not return a shareable link for that item.")
                return
            url = drive_url(account.email, file_id)
            self.confirm(item.get("Name") or "Drive item", "Manage access in your browser.",
                         "Open in Drive", lambda: self.open_uri(url),
                         extra=button("Copy link", lambda: self.copy("Drive link copied.", url)))

        self.confirm("Find a Drive item", "Enter the path from the selected Drive location.", "Find",
                     lambda: self.runtime.background(("lookup", account.id),
                                                     lambda cmd: self.runtime.engine.lookup(
                                                         account.id, path.get_text(), drive, cmd), found),
                     extra=path)

    def file_action(self, verb, path):
        try:
            location, remote = integration.find(self.runtime, path)
            account = next(a for a in self.store.accounts if a.id == location.account)
        except (ValueError, StopIteration):
            self.toast("Choose an item in a connected Drift Drive folder.")
            return
        self.choose_account(account)
        drive, job = location.drive, location.job
        if verb == "pin" and remote and location.kind == "stream":
            self.ask_pin(account, drive, remote)
        elif verb == "unpin" and location.kind == "pin" and Path(path) == location.path:
            self.remove_job(job)
        elif verb == "offline" and location.kind == "pin":
            local = pin_path(self.store, job) / Path(path).relative_to(location.path)
            if local.exists():
                self.open_uri(local.as_uri())
            else:
                self.toast("The offline copy is still downloading.")
        elif verb == "sync" and job:
            if not self.runtime.sync_job(job):
                self.toast("A transfer is running or sync is paused.")
        elif verb in ("open", "share", "copy"):
            def done(item, error):
                if error:
                    self.toast(str(error))
                    return
                key = item.get("OrigID") or item.get("ID") or ""
                if not re.fullmatch(r"[\w-]+", key):
                    self.toast("This item has no shareable Drive link yet.")
                    return
                if verb == "copy":
                    self.copy("Copied Drive link.", drive_url(file_id=key))
                else:
                    self.open_uri(drive_url(account.email, key))

            if not remote:
                done({"ID": root_id(drive) or drive or "root"}, None)
            elif not self.runtime.background(("lookup", account.id),
                     lambda cmd: self.runtime.engine.lookup(account.id, remote, drive, cmd), done):
                self.toast("Wait for the current lookup to finish.")

    def preferences(self):
        content = box(spacing=10)
        start = Gtk.CheckButton(label="Start Drift Drive when I log in", active=self.store.autostart)
        content.append(start)
        interval = Adw.SpinRow.new_with_range(30, 3600, 30)
        interval.set_title("Sync interval in seconds")
        interval.set_value(self.store.interval)
        cache = Adw.SpinRow.new_with_range(1, 250, 1)
        cache.set_title("Streaming cache in GiB per drive")
        cache.set_value(self.store.cache_gib)
        group = section("Transfers")
        group.add(interval)
        group.add(cache)
        content.append(group)
        if not CLIENT_SETTINGS.is_file():
            client = section("Google sign-in")
            client.add(row("Desktop OAuth client", "Changes apply to future sign-ins.",
                           button("Import JSON", self.choose_client),
                           Gtk.LinkButton(uri=SETUP_GUIDE, label="Setup guide")))
            content.append(client)

        def save():
            self.store.interval = int(interval.get_value())
            self.store.cache_gib = int(cache.get_value())
            self.app.save()
            if start.get_active() != self.store.autostart:
                self.app.set_autostart(start.get_active())

        self.confirm("Preferences", "", "Save", save, extra=content)

    def about(self):
        about = Adw.AboutDialog(application_name="Drift Drive", application_icon=APP_ID,
                                developer_name="Drift Drive contributors", version=VERSION,
                                website="https://github.com/zombi-dev/DriftDrive",
                                comments="An independent Linux desktop client for Google Drive.")
        about.present(self)
