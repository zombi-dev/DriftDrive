"""A user-private, credential-free status snapshot for file managers."""
from dataclasses import dataclass
import json
import os
from pathlib import Path

from .model import remote_path


@dataclass(frozen=True)
class Location:
    path: Path
    account: str
    drive: str
    badge: str
    job: object = None

    @property
    def kind(self):
        return 'stream' if not self.job else 'pin' if self.job.is_pin else 'sync'

    def remote(self, path):
        relative = Path(path).relative_to(self.path)
        base = self.job.remote if self.job else ''
        return remote_path('/'.join(part for part in (base, *relative.parts) if part))


def locations(runtime):
    result = []
    for (account, drive), stream in runtime.streams.items():
        if stream.folder and stream.ready:
            result.append(Location(stream.folder, account, drive, 'emblem-mounted'))
    for job in runtime.store.tasks:
        if job.mode == 'photos':
            continue
        account = next((a for a in runtime.store.accounts if a.id == job.account), None)
        if not account:
            continue
        if ('sync', job.id) in runtime.operations:
            badge = 'emblem-synchronizing-symbolic'
        elif not job.enabled or account.paused:
            badge = 'emblem-pause'
        elif job.id in runtime.failures:
            badge = 'emblem-error'
        else:
            badge = 'emblem-checked' if job.ready else 'emblem-synchronizing-symbolic'
        local = Path(job.local)
        if job.mode == 'file':
            local /= Path(job.remote).name
        result.append(Location(local, job.account, job.drive, badge, job))
        stream = runtime.streams.get((job.account, job.drive))
        if job.is_pin and stream and stream.folder and stream.ready:
            result.append(Location(stream.folder / job.remote, job.account, job.drive, badge, job))
    return sorted(result, key=lambda entry: len(entry.path.parts), reverse=True)


def find(runtime, path):
    requested = Path(path)
    if not requested.is_absolute() or '..' in requested.parts:
        raise ValueError("Select a file inside Drift Drive.")
    for entry in locations(runtime):
        if requested.is_relative_to(entry.path):
            return entry, entry.remote(requested)
    raise ValueError("This item is no longer connected to Drift Drive.")


def publish(runtime, clear=False):
    base = os.environ.get('XDG_RUNTIME_DIR')
    if runtime.is_flatpak or not base or not Path(base).is_absolute():
        return
    path = Path(base) / 'drift-drive/dolphin.json'
    try:
        if clear:
            path.unlink(missing_ok=True)
            return
        entries = [dict(path=str(item.path), badge=item.badge, kind=item.kind)
                   for item in locations(runtime)]
        data = json.dumps({'pid': os.getpid(), 'entries': entries})
        if data != getattr(runtime, 'last_published', None):
            runtime.store.write_private(path, data)
            runtime.last_published = data
    except OSError:
        # A missing desktop runtime directory must never interrupt transfers.
        runtime.last_published = None
