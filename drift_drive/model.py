from dataclasses import asdict, dataclass, field
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from uuid import uuid4

from .computers import ID, root_id


def new_id():
    return uuid4().hex


def validated_id(value):
    if not re.fullmatch(r"[0-9a-f]{32}", value):
        raise ValueError("Invalid local identifier.")
    return value


def remote_path(value):
    if value and (any(part in ("", ".", "..") for part in value.split("/"))
                  or "\\" in value or any(ord(char) < 32 for char in value)):
        raise ValueError("Enter a Drive path such as Work/Notes.")
    return value


def overlaps(first, second):
    return first.is_relative_to(second) or second.is_relative_to(first)


@dataclass
class Account:
    label: str
    email: str = ""
    id: str = field(default_factory=new_id)
    mount: str = ""
    auto_stream: bool = False
    paused: bool = False
    computers: dict[str, str] = field(default_factory=dict)

    def __post_init__(self):
        validated_id(self.id)
        if not isinstance(self.computers, dict) or any(
                not ID.fullmatch(key) or not isinstance(label, str) or not label
                for key, label in self.computers.items()):
            raise ValueError("Invalid computer settings.")


@dataclass
class FolderTask:
    account: str
    mode: str
    local: str
    remote: str = ""
    drive: str = ""
    id: str = field(default_factory=new_id)
    enabled: bool = True
    ready: bool = False
    last_ok: str = ""

    def __post_init__(self):
        validated_id(self.id)
        validated_id(self.account)
        remote_path(self.remote)
        if self.mode not in {"mirror", "backup", "offline", "file", "photos", "pin", "pin_folder"}:
            raise ValueError("Unknown folder workflow.")
        if root_id(self.drive):
            if self.mode in {"mirror", "backup"} and not self.remote:
                raise ValueError("Choose a folder inside the computer to sync.")
        elif self.drive and not re.fullmatch(r"[A-Za-z0-9_-]+", self.drive):
            raise ValueError("Invalid shared drive ID.")
        if (self.is_pin or self.mode in {"backup", "file", "photos"}) and not self.remote:
            raise ValueError("Choose a destination or file path.")

    @property
    def is_pin(self):
        return self.mode in {"pin", "pin_folder"}

    @property
    def marker(self):
        return f".drift-drive-check-{self.id}"


class Store:
    def __init__(self, config=None, data=None, cache=None):
        self.config = Path(config or self.xdg("XDG_CONFIG_HOME", ".config"))
        self.data = Path(data or self.xdg("XDG_DATA_HOME", ".local/share"))
        self.cache = Path(cache or self.xdg("XDG_CACHE_HOME", ".cache"))
        self.state_file = self.config / "state.json"
        self.accounts = []
        self.tasks = []
        self.autostart = False
        self.interval = 120
        self.cache_gib = 10
        if self.state_file.exists():
            self.load()

    @staticmethod
    def xdg(env, fallback):
        location = Path(os.environ.get(env, ""))
        return (location if location.is_absolute() else Path.home() / fallback) / "drift-drive"

    def load(self):
        obj = json.loads(self.state_file.read_text())
        if obj.get("version") != 1:
            raise ValueError("This version of Drift Drive cannot open the saved settings.")
        self.accounts = [Account(**item) for item in obj["accounts"]]
        self.tasks = [FolderTask(**item) for item in obj["tasks"]]
        self.autostart = bool(obj.get("autostart", False))
        self.interval = max(30, int(obj.get("interval", 120)))
        self.cache_gib = max(1, int(obj.get("cache_gib", 10)))
        ids = {account.id for account in self.accounts}
        if (len(ids) != len(self.accounts) or len({task.id for task in self.tasks}) != len(self.tasks)
                or any(task.account not in ids for task in self.tasks)):
            raise ValueError("The saved settings contain invalid account or folder references.")

    @staticmethod
    def write_private(path, content):
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".drift-", delete=False) as file:
            pending = Path(file.name)
            try:
                file.write(content)
                file.flush()
                os.fsync(file.fileno())
                os.replace(pending, path)
            finally:
                pending.unlink(missing_ok=True)

    def save(self):
        obj = dict(version=1, accounts=[asdict(item) for item in self.accounts],
                   tasks=[asdict(item) for item in self.tasks], autostart=self.autostart,
                   interval=self.interval, cache_gib=self.cache_gib)
        self.write_private(self.state_file, json.dumps(obj, indent=2) + "\n")

    def remote_config(self, account_id, photos=False):
        return self.config / "accounts" / validated_id(account_id) / (
            "photos.conf" if photos else "drive.conf")

    def offline_root(self, account_id, drive):
        key = hashlib.sha256(drive.encode()).hexdigest()[:24] if drive else "my-drive"
        return self.data / "offline" / validated_id(account_id) / key

    def add_pin(self, account, drive, remote, folder):
        if account not in self.accounts:
            raise ValueError("Connect the account before pinning a file.")
        path = self.offline_root(account.id, drive) / remote_path(remote)
        task = FolderTask(account.id, "pin_folder" if folder else "pin", str(path), remote, drive)
        if any(job.account == account.id and job.drive == drive and (job.is_pin or job.mode == "mirror")
               and overlaps(Path(job.remote), Path(remote)) for job in self.tasks):
            raise ValueError("A pin or two-way mirror already covers part of this path.")
        self.tasks.append(task)
        return task

    def local_folder(self, value):
        requested = Path(value).expanduser()
        if not requested.is_absolute():
            raise ValueError("Choose an absolute local folder.")
        path = requested.resolve(strict=True)
        if not path.is_dir() or path in (Path("/"), Path.home().resolve()):
            raise ValueError("Choose a specific folder inside your files.")
        if any(overlaps(path, internal.resolve()) for internal in (self.config, self.data, self.cache)):
            raise ValueError("Choose a folder outside Drift Drive’s application data.")
        return path

    def add_task(self, task):
        if task.is_pin:
            raise ValueError("Use the offline pin action to choose a managed location.")
        if not any(account.id == task.account for account in self.accounts):
            raise ValueError("Select a connected Drive account.")
        local = self.local_folder(task.local)
        if any(overlaps(local, Path(other.local)) for other in self.tasks):
            raise ValueError("Choose a folder outside the other sync and backup folders.")
        if any(overlaps(local, Path(account.mount)) for account in self.accounts if account.mount):
            raise ValueError("Choose a folder outside a streaming mount.")
        if task.mode == "mirror":
            if any(local.iterdir()):
                raise ValueError("Start a mirror in an empty folder.")
            if any((other.mode == "mirror" or other.is_pin) and other.account == task.account
                   and other.drive == task.drive and overlaps(Path(other.remote), Path(task.remote))
                   for other in self.tasks):
                raise ValueError("This Drive folder overlaps an existing mirror.")
        task.local = str(local)
        self.tasks.append(task)
        return task
