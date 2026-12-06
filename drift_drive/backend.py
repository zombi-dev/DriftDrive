import base64
from collections import deque
from datetime import datetime, timezone
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import socket
import subprocess
import tempfile
from threading import Lock, Thread
from urllib.parse import urlencode

from .model import overlaps, remote_path


MIN_RCLONE = (1, 76)
OAUTH_LINK = re.compile(r"(?:^|\s)(http://127\.0\.0\.1:53682/auth\?state=[A-Za-z0-9_-]+)\s*$")
DAV_PORT = re.compile(r"https?://127\.0\.0\.1:(\d+)")
LIMITED_EXTENSIONS = ("jpg,jpeg,png,webp,gif,heic,heif,tif,tiff,avif,dng,mp4,mov,m4v,avi,"
                      "mkv,webm,mts,m2ts,3gp,mpg,mpeg")


def authorize_link(line):
    match = OAUTH_LINK.search(line)
    return match.group(1) if match else None


def oauth_config(path, service):
    if service not in {"drive", "googlephotos"}:
        raise ValueError("Unknown Google service.")
    with Path(path).open("rb") as file:
        contents = file.read(65537)
    if len(contents) > 65536:
        raise ValueError("Choose the Google Desktop app credentials JSON.")
    try:
        installed = json.loads(contents)["installed"]
        client_id, client_secret = installed["client_id"], installed["client_secret"]
        if not re.fullmatch(r"[A-Za-z0-9_.-]+\.apps\.googleusercontent\.com", client_id):
            raise ValueError
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", client_secret):
            raise ValueError
    except (KeyError, ValueError, TypeError) as exc:
        raise ValueError("Choose a valid Google OAuth client JSON for a Desktop app.") from exc
    scope = "scope = drive\n" if service == "drive" else ""
    return (f"[{service}]\ntype = {service}\nclient_id = {client_id}\n"
            f"client_secret = {client_secret}\n{scope}")


def drive_url(email="", file_id=""):
    path = f"https://drive.google.com/open?id={file_id}" if file_id else "https://drive.google.com/drive/"
    if not email:
        return path
    return path + ("&" if file_id else "?") + urlencode({"authuser": email})


class Cancelled(RuntimeError):
    pass


class Command:
    """Track the current child so Stop can interrupt only this operation."""

    def __init__(self):
        self.lock = Lock()
        self.process = None
        self.cancelled = False

    def start(self, argv, env, **kwargs):
        with self.lock:
            if self.cancelled:
                raise Cancelled("Stopped.")
            self.process = subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL,
                                            text=True, errors="replace", **kwargs)
            return self.process

    def stop(self):
        with self.lock:
            self.cancelled = True
            if self.process and self.process.poll() is None:
                self.process.send_signal(signal.SIGINT)


class Rclone:
    def __init__(self, store, executable=None):
        self.store = store
        self.executable = executable or shutil.which("rclone")
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("RCLONE_")}
        self.env["LC_ALL"] = "C.UTF-8"

    def check(self):
        if not self.executable:
            raise RuntimeError("Install rclone 1.76 or later to connect a Drive.")
        result = subprocess.run([self.executable, "version"], env=self.env, capture_output=True,
                                text=True, timeout=10, check=True)
        match = re.search(r"rclone v(\d+)\.(\d+)", result.stdout)
        if not match or tuple(map(int, match.groups())) < MIN_RCLONE:
            raise RuntimeError("Drift Drive needs rclone 1.76 or later.")

    def argv(self, account_id, *arguments, photos=False, config=None):
        if not self.executable:
            raise RuntimeError("Install rclone 1.76 or later.")
        return [self.executable, "--config", str(config or self.store.remote_config(account_id, photos)),
                *arguments]

    def query(self, argv, command=None, limit=90):
        command = command or Command()
        process = command.start(argv, self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            output, errors = process.communicate(timeout=limit)
        except subprocess.TimeoutExpired as exc:
            process.kill()
            process.communicate()
            raise RuntimeError("The request timed out.") from exc
        if command.cancelled:
            raise Cancelled("Stopped.")
        if process.returncode:
            raise RuntimeError(next(iter(reversed(errors.splitlines())), "rclone failed.")[:420])
        return json.loads(output) if output.strip() else None

    def authenticate(self, account_id, credentials, command, browser, service="drive"):
        self.check()
        photos = service == "googlephotos"
        path = self.store.remote_config(account_id, photos)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=path.parent, prefix=".signin-") as directory:
            pending = Path(directory) / path.name
            self.store.write_private(pending, oauth_config(credentials, service))
            argv = self.argv(account_id, "config", "update", service, "config_auth_no_browser=true",
                             "--non-interactive", photos=photos, config=pending)
            step = self.query(argv, command)
            for _ in range(6):
                if not step["State"]:
                    break
                if step.get("Error"):
                    raise RuntimeError("Google sign-in failed. Check the API and OAuth client settings.")
                name = step.get("Option", {}).get("Name")
                if name == "config_is_local":
                    process = command.start(
                        argv + ["--continue", "--state", step["State"], "--result", "true"],
                        self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                    try:
                        for line in process.stderr:
                            link = authorize_link(line)
                            if link:
                                browser(link)
                        output, _ = process.communicate()
                    finally:
                        if process.poll() is None:
                            process.kill()
                            process.wait()
                    if command.cancelled:
                        raise Cancelled("Sign-in stopped.")
                    if process.returncode:
                        raise RuntimeError("Google sign-in failed. Check the browser and try again.")
                    step = json.loads(output)
                elif name == "config_change_team_drive":
                    step = self.query(argv + ["--continue", "--state", step["State"], "--result", "false"],
                                      command)
                else:
                    raise RuntimeError("The installed rclone returned an unexpected sign-in step.")
            else:
                raise RuntimeError("Google sign-in did not finish.")
            if step.get("Error") or not re.search(r"(?m)^token\s*=\s*\{", pending.read_text()):
                raise RuntimeError("Google sign-in did not return a usable token.")
            user = ({} if photos else self.query(
                self.argv(account_id, "config", "userinfo", "drive:", "--json", config=pending), command))
            pending.chmod(0o600)
            os.replace(pending, path)
            return user

    def details(self, account_id, command):
        drives = self.query(self.argv(account_id, "backend", "drives", "drive:"), command) or []
        quota = self.query(self.argv(account_id, "about", "drive:", "--json"), command) or {}
        return drives, quota

    def lookup(self, account_id, path, drive, command):
        return self.query(self.argv(account_id, "lsjson", f"drive:{remote_path(path)}", "--stat",
                                    *self.drive_flags(drive), "--drive-export-formats", "link.desktop"),
                          command)

    @staticmethod
    def drive_flags(drive):
        if drive == "shared-with-me":
            return ["--drive-shared-with-me"]
        return ["--drive-team-drive", drive] if drive else []

    def transfer(self, argv, command, log):
        process = command.start(argv, self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        tail = deque(maxlen=5)
        with process.stdout:
            for line in process.stdout:
                if line.strip():
                    message = line.strip()[:700]
                    tail.append(message)
                    log(message)
        result = process.wait()
        if command.cancelled:
            raise Cancelled("Stopped.")
        if result:
            relevant = [line for line in tail if "ERROR" in line or "NOTICE" in line]
            raise RuntimeError("\n".join(relevant or tail) or f"rclone exited with status {result}.")

    def sync(self, job, command=None, log=lambda line: None):
        command = command or Command()
        local = self.store.local_folder(job.local)
        if local != Path(job.local):
            raise ValueError("The saved folder now points somewhere else. Add it again to continue.")
        photos = job.mode == "photos"
        remote = f"googlephotos:album/{job.remote}" if photos else f"drive:{job.remote}"
        common = ["--log-level", "INFO", "--stats", "5s", "--stats-one-line",
                  "--contimeout", "15s", "--timeout", "90s"]
        if not photos:
            common += ["--drive-use-trash", "--drive-skip-gdocs", *self.drive_flags(job.drive)]
        if job.mode == "mirror":
            self.mirror(job, local, remote, common, command, log)
            return
        if job.mode == "file":
            argv = ["copyto", remote, str(local / Path(job.remote).name), "--ignore-existing"]
        elif job.mode == "offline":
            argv = ["copy", remote, str(local), "--ignore-existing", "--exclude", ".drift-drive-check-*",
                    "--create-empty-src-dirs"]
        elif photos:
            argv = ["copy", str(local), remote, "--ignore-existing", "--ignore-case",
                    "--include", "**.{" + LIMITED_EXTENSIONS + "}"]
        else:
            argv = ["copy", str(local), remote, "--create-empty-src-dirs"]
        self.transfer(self.argv(job.account, *argv, *common, photos=photos), command, log)

    def mirror(self, job, local, remote, common, command, log):
        marker = local / job.marker
        if job.ready:
            if not marker.is_file() or marker.is_symlink() or marker.read_text() != job.id:
                raise RuntimeError("The local mirror check file is missing or changed.")
        else:
            if not marker.exists():
                if any(local.iterdir()):
                    raise RuntimeError("Choose an empty folder for the first mirror run.")
                self.store.write_private(marker, job.id)
            elif marker.is_symlink() or marker.read_text() != job.id:
                raise RuntimeError("The local mirror check file has changed.")
            self.transfer(self.argv(job.account, "copyto", str(marker),
                                    remote.rstrip("/") + ("/" if job.remote else "") + job.marker,
                                    "--ignore-existing", *common), command, log)
        work = self.store.data / "sync" / job.id
        work.mkdir(mode=0o700, parents=True, exist_ok=True)
        revision = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
        history = self.store.data / "history" / job.id / revision
        argv = ["bisync", str(local), remote, "--workdir", str(work),
                "--check-access", "--check-filename", job.marker, "--max-delete", "20",
                "--conflict-resolve", "none", "--conflict-loser", "num", "--resilient", "--recover",
                "--create-empty-src-dirs", "--backup-dir1", str(history)]
        if not job.ready:
            argv += ["--resync-mode", "path2"]
        self.transfer(self.argv(job.account, *argv, *common), command, log)

    def stream(self, account, drive, folder, webdav=False):
        if not webdav:
            folder = self.store.local_folder(folder)
            if os.path.ismount(folder) or any(folder.iterdir()):
                raise ValueError("Choose an empty folder for the streaming drive.")
            if any(overlaps(folder, Path(task.local)) for task in self.store.tasks):
                raise ValueError("Choose a folder outside your sync and backup folders.")
        return Stream(self, account, drive, folder, webdav)


class UnixHTTP(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost", timeout=2)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(self.timeout)
        self.sock.connect(str(self.path))


class Stream:
    def __init__(self, engine, account, drive, folder, webdav):
        self.engine = engine
        self.folder = Path(folder) if folder else None
        self.webdav = webdav
        self.port = None
        self.password = secrets.token_urlsafe(24) if webdav else ""
        self.lines = deque(maxlen=80)
        self.temp = tempfile.TemporaryDirectory(prefix="drift-")
        self.socket_path = Path(self.temp.name) / "rc.sock"
        self.stopping = False
        self.command = Command()
        cache = engine.store.cache / "streams" / account.id / (drive or "my-drive")
        cache.mkdir(mode=0o700, parents=True, exist_ok=True)
        options = ["--cache-dir", str(cache), "--vfs-cache-mode", "full", "--vfs-write-back", "2s",
                   "--vfs-cache-max-size", f"{engine.store.cache_gib}G", "--vfs-cache-max-age", "168h",
                   "--dir-cache-time", "5m", "--poll-interval", "30s", "--log-level", "INFO",
                   "--rc", "--rc-addr", f"unix://{self.socket_path}", "--rc-no-auth", "--umask", "077",
                   "--drive-export-formats", "link.desktop", "--drive-use-trash",
                   *engine.drive_flags(drive)]
        if drive == "shared-with-me":
            options += ["--read-only"]
        if webdav:
            auth = Path(self.temp.name) / "htpasswd"
            digest = base64.b64encode(hashlib.sha1(self.password.encode()).digest()).decode()
            engine.store.write_private(auth, f"drift:{{SHA}}{digest}\n")
            action = ["serve", "webdav", "drive:", "--addr", "127.0.0.1:0", "--htpasswd", str(auth)]
        else:
            action = ["mount", "drive:", str(self.folder)]
        try:
            self.process = self.command.start(engine.argv(account.id, *action, *options),
                                              engine.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        except BaseException:
            self.temp.cleanup()
            raise
        self.reader = Thread(target=self.read_log, daemon=True)
        self.reader.start()

    def read_log(self):
        with self.process.stdout:
            for line in self.process.stdout:
                if self.webdav and "WebDav Server started" in line:
                    if match := DAV_PORT.search(line):
                        self.port = int(match.group(1))
                if line.strip():
                    self.lines.append(line.strip()[:700])

    @property
    def ready(self):
        if self.process.poll() is not None or self.stopping:
            return False
        return bool(self.port) if self.webdav else os.path.ismount(self.folder)

    @property
    def uri(self):
        if not self.ready:
            return ""
        return f"dav://127.0.0.1:{self.port}/" if self.webdav else self.folder.as_uri()

    def stats(self):
        conn = UnixHTTP(self.socket_path)
        try:
            conn.request("POST", "/vfs/stats", body="{}", headers={"Content-Type": "application/json"})
            response = conn.getresponse()
            if response.status != 200:
                raise RuntimeError("Could not read the streaming cache status.")
            return json.load(response)
        finally:
            conn.close()

    def stop(self):
        if self.process.poll() is None:
            if self.ready:
                stats = self.stats()
                disk = stats.get("diskCache", {})
                if disk.get("uploadsQueued") or disk.get("uploadsInProgress"):
                    raise RuntimeError("Wait for the streaming uploads to finish before stopping.")
            self.stopping = True
            self.command.stop()

    def reap(self):
        self.reader.join(timeout=1)
        self.temp.cleanup()
