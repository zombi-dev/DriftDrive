from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import os
from pathlib import Path
import time

from gi.repository import GLib

from .backend import Cancelled, Command, Rclone
from .computers import root_id


class Runtime:
    def __init__(self, app, store):
        self.app = app
        self.store = store
        self.engine = Rclone(store)
        self.pool = ThreadPoolExecutor(max_workers=6, thread_name_prefix="drift")
        self.operations = {}
        self.streams = {}
        self.stream_states = {}
        self.details = {}
        self.failed_checks = set()
        self.next_run = {}
        self.failures = {}
        self.events = defaultdict(lambda: deque(maxlen=150))
        self.closing = False
        self.is_flatpak = Path("/.flatpak-info").is_file()
        self.timer = GLib.timeout_add(750, self.tick)

    def emit(self, account_id, message):
        self.events[account_id].append((datetime.now().strftime("%H:%M:%S"), message))
        if self.app.window:
            self.app.window.update_activity()

    def background(self, key, work, finished):
        if key in self.operations or self.closing:
            return False
        command = Command()
        self.operations[key] = command

        def deliver(future):
            self.operations.pop(key, None)
            try:
                result = future.result()
            except Exception as exc:
                finished(None, exc)
            else:
                finished(result, None)
            self.app.refresh()
            return GLib.SOURCE_REMOVE

        future = self.pool.submit(work, command)
        future.add_done_callback(lambda done: GLib.idle_add(deliver, done))
        self.app.refresh()
        return True

    def refresh_account(self, account):
        def finished(data, error):
            if error:
                self.failed_checks.add(account.id)
                self.emit(account.id, f"Drive information unavailable. {error}")
            else:
                self.failed_checks.discard(account.id)
                drives, quota = data
                self.details[account.id] = (drives, quota)

        return self.background(("details", account.id),
                               lambda cmd: self.engine.details(account.id, cmd), finished)

    def account_status(self, account):
        if ("signin", account.id) in self.operations:
            return "Signing in…"
        if account.paused:
            return "Sync paused"
        if ("details", account.id) in self.operations:
            return "Checking Drive…"
        if account.id in self.failed_checks:
            return "Drive check failed"
        if account.id not in self.details:
            return "Connection not checked"
        streams = sum(stream.ready for key, stream in self.streams.items() if key[0] == account.id)
        if streams:
            return f"{streams} streaming"
        jobs = sum(job.account == account.id and job.enabled for job in self.store.tasks)
        return f"{jobs} scheduled" if jobs else "Connected"

    def sync_job(self, job):
        if ("sync", job.id) in self.operations:
            return False
        account = next((item for item in self.store.accounts if item.id == job.account), None)
        if not account or account.paused or not job.enabled or ("signin", account.id) in self.operations:
            return False
        if any(("sync", other.id) in self.operations
               for other in self.store.tasks if other.account == job.account):
            self.next_run[job.id] = time.monotonic()
            return False

        def finished(_, error):
            self.next_run[job.id] = time.monotonic() + self.store.interval
            if isinstance(error, Cancelled):
                self.emit(job.account, f"Stopped {Path(job.local).name}.")
            elif error:
                self.failures[job.id] = str(error)
                self.emit(job.account, f"{Path(job.local).name}: {error}")
            else:
                self.failures.pop(job.id, None)
                job.last_ok = datetime.now().astimezone().isoformat(timespec="seconds")
                job.ready = True
                self.app.save()

        return self.background(("sync", job.id),
                               lambda cmd: self.engine.sync(
                                   job, cmd, lambda line: GLib.idle_add(self.emit, job.account, line)),
                               finished)

    def default_mount(self, account, drive):
        if not drive and account.mount:
            return Path(account.mount)
        label = "".join(letter if letter.isalnum() or letter in "-_." else "-"
                        for letter in (account.email or account.label))
        leaf = "My Drive" if not drive else f"Drive-{drive[:24]}"
        base = Path.home() / "Drift Drive" / f"{label[:55]}-{account.id[:8]}"
        if folder := root_id(drive):
            name = account.computers.get(folder, "Computer").replace("/", "-").strip(". ")
            return base / "Computers" / f"{name[:48]}-{folder[-8:]}"
        return base / leaf

    def start_stream(self, account, drive="", use_webdav=False, offline=False):
        webdav = self.is_flatpak or use_webdav
        key = (account.id, drive)
        if key in self.streams:
            return
        folder = None if webdav else self.default_mount(account, drive)

        def start(_):
            if folder and (not account.mount or drive):
                folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            return self.engine.stream(account, drive, folder, webdav, offline)

        def finished(stream, error):
            if error:
                self.emit(account.id, f"Could not start streaming. {error}")
                self.app.toast(str(error))
            else:
                self.streams[key] = stream
                if self.closing:
                    stream.stop()

        self.background(("mount", key), start, finished)

    def stop_stream(self, key):
        stream = self.streams[key]

        def finished(_, error):
            if error:
                self.app.toast(str(error))

        self.background(("unmount", key), lambda _: stream.stop(), finished)

    def tick(self):
        changed = False
        for key, stream in list(self.streams.items()):
            if stream.process.poll() is not None:
                stream.reap()
                del self.streams[key]
                self.stream_states.pop(key, None)
                if not stream.stopping:
                    notice = next((line for line in reversed(stream.lines) if "error" in line.lower()),
                                  "The streaming process exited.")
                    self.emit(key[0], notice)
                    self.app.toast(notice)
                changed = True
                continue
            ready = stream.ready
            if self.stream_states.get(key) != ready:
                changed = True
                self.stream_states[key] = ready
                if ready:
                    self.emit(key[0], "Streaming started.")
        if changed:
            self.app.refresh()
        if self.closing:
            if not self.operations and not self.streams:
                self.pool.shutdown(wait=False)
                self.app.quit()
                return GLib.SOURCE_REMOVE
            return GLib.SOURCE_CONTINUE
        now = time.monotonic()
        for job in sorted(self.store.tasks, key=lambda item: self.next_run.get(item.id, 0)):
            if self.next_run.get(job.id, 0) <= now:
                self.sync_job(job)
        return GLib.SOURCE_CONTINUE

    def disconnect(self, account):
        if self.account_busy(account):
            raise RuntimeError("Stop this account’s streams and transfers before disconnecting.")
        old_accounts, old_tasks = self.store.accounts, self.store.tasks
        self.store.accounts = [item for item in old_accounts if item != account]
        self.store.tasks = [item for item in old_tasks if item.account != account.id]
        try:
            self.store.save()
        except OSError:
            self.store.accounts, self.store.tasks = old_accounts, old_tasks
            raise
        self.failed_checks.discard(account.id)
        self.details.pop(account.id, None)
        for photos in (False, True):
            self.store.remote_config(account.id, photos).unlink(missing_ok=True)

    def account_busy(self, account):
        return (any(key[0] == account.id for key in self.streams)
                or any(("sync", job.id) in self.operations for job in self.store.tasks
                       if job.account == account.id)
                or any(key[1] == account.id or (isinstance(key[1], tuple) and key[1][0] == account.id)
                       for key in self.operations))

    def shutdown(self):
        if self.closing:
            return
        try:
            for stream in self.streams.values():
                stream.stop()
        except (OSError, RuntimeError) as exc:
            self.app.toast(str(exc))
            return
        self.closing = True
        for command in self.operations.values():
            command.stop()
        self.app.toast("Finishing current operations…")
