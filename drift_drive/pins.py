"""Durable per-drive pins. Streaming cache eviction never touches these files."""

import hashlib
import json
from pathlib import Path
import tempfile

from .model import remote_path


def checked_path(root, path):
    try:
        relative = path.relative_to(root)
    except ValueError as exc:
        raise ValueError("The offline path left its managed folder.") from exc
    if '..' in relative.parts or path.resolve() != root.resolve() / relative:
        raise ValueError("Offline files cannot use symbolic links.")
    return path


def pin_path(store, job):
    path = store.offline_root(job.account, job.drive) / remote_path(job.remote)
    if not job.is_pin or path != Path(job.local) or not job.remote:
        raise ValueError("Incorrect offline path.")
    return checked_path(store.data, path)


def digest(path):
    if not path.exists():
        return None
    if not path.is_file() or path.is_symlink():
        raise ValueError("A pinned file was replaced by a different type of item.")
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'md5').hexdigest()


def sync_pin(engine, job, command, log):
    from .backend import Cancelled

    store = engine.store
    path = pin_path(store, job)
    folder = job.mode == 'pin_folder'
    index = store.data / 'pin-state' / (job.id + '.json')
    before = json.loads(index.read_text()) if index.exists() else {}
    after = before.copy()
    flags = [*engine.drive_flags(job.drive), '--drive-skip-gdocs', '--drive-skip-shortcuts']
    source = 'drive:' + job.remote

    def metadata(remote, many=False):
        options = ['--recursive', '--files-only'] if many else ['--stat']
        return engine.query(engine.argv(job.account, 'lsjson', remote, *options,
                                        '--hash-type', 'MD5', *flags), command, limit=300)

    def transfer(src, dst):
        engine.transfer(engine.argv(job.account, 'copyto', src, dst, '--checksum', '--drive-use-trash',
                                    '--retries', '2', *flags), command, log)

    rows = metadata(source, many=folder)
    if not folder:
        rows = [rows]
    items = {}
    for entry in rows:
        key = remote_path(entry['Path']) if folder else job.remote
        if not key or any(part.startswith('.drift-drive-check-') for part in Path(key).parts):
            continue
        if key in items:
            raise RuntimeError("Duplicate Drive names cannot be pinned safely.")
        value = entry.get('Hashes', {}).get('md5')
        if entry.get('IsDir') or not value:
            raise RuntimeError("Only downloadable Drive files with a content checksum can be pinned.")
        items[key] = value
    if not folder and not items:
        raise RuntimeError("This file cannot be pinned.")
    if folder:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)

    conflicts = 0
    try:
        for key, cloud in items.items():
            if command.cancelled:
                raise Cancelled("Pin refresh stopped.")
            local = checked_path(store.data, path / key if folder else path)
            remote = source + '/' + key if folder else source
            local_hash = digest(local)
            previous = before.get(key)
            if local_hash == cloud:
                after[key] = cloud
            elif local_hash is None or local_hash == previous:
                local.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
                with tempfile.TemporaryDirectory(dir=local.parent, prefix='.drift-download-') as tmp:
                    pending = Path(tmp) / 'payload'
                    transfer(remote, str(pending))
                    if digest(pending) != cloud or digest(local) != local_hash:
                        raise RuntimeError("File changed during download. Retrying next refresh.")
                    pending.replace(local)
                after[key] = cloud
            elif previous == cloud and job.drive != 'shared-with-me':
                # Recheck before sending an offline edit. Never upload local-only
                # files, deletions or a version that conflicts with a remote edit.
                if metadata(remote).get('Hashes', {}).get('md5') != cloud:
                    conflicts += 1
                    continue
                transfer(str(local), remote)
                if metadata(remote).get('Hashes', {}).get('md5') != local_hash:
                    raise RuntimeError("Drive has not confirmed the uploaded edit yet.")
                after[key] = local_hash
            else:
                conflicts += 1
    finally:
        if after != before or not index.exists():
            store.write_private(index, json.dumps(after))
    if conflicts:
        raise RuntimeError(f"{conflicts} offline edits need review. Both versions were kept.")
    if before.keys() - items.keys():
        raise RuntimeError("Files are missing from Drive. Offline copies have been kept.")
