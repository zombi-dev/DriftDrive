import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from drift_drive.integration import find, publish
from drift_drive.model import Account, Store


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.store = Store(self.base / 'private', self.base / 'data', self.base / 'cache')
        self.account = Account('Example', 'personal@example.org')
        self.store.accounts.append(self.account)
        self.mount = self.base / 'Example Drive'
        self.pin = self.store.add_pin(self.account, '', 'My documents', True)
        self.pin.ready = True
        self.runtime = SimpleNamespace(store=self.store, operations={}, failures={}, is_flatpak=False,
                                       streams={(self.account.id, ''): SimpleNamespace(folder=self.mount, ready=True)})

    def test_pin_wins_over_stream_and_uses_the_remote_relative_path(self):
        for base in (self.mount / 'My documents', Path(self.pin.local)):
            match, remote = find(self.runtime, base / 'note.txt')
            self.assertEqual(remote, 'My documents/note.txt')
            self.assertEqual(match.kind, 'pin')
            self.assertEqual(match.badge, 'emblem-checked')
        self.assertEqual(find(self.runtime, self.mount / 'file.txt')[0].kind, 'stream')
        for path in (self.mount / '..' / 'outside', self.base / 'Example Drive Other', Path('relative')):
            with self.assertRaises(ValueError):
                find(self.runtime, path)

    def test_owner_only_snapshot_and_status_changes(self):
        with patch.dict(os.environ, XDG_RUNTIME_DIR=str(self.base)):
            target = self.base / 'drift-drive/dolphin.json'
            for phase, icon in [('busy', 'emblem-synchronizing-symbolic'), ('error', 'emblem-error')]:
                self.runtime.operations = {('sync', self.pin.id): object()} if phase == 'busy' else {}
                self.runtime.failures[self.pin.id] = 'never show this in Dolphin'
                publish(self.runtime)
                raw = target.read_text()
                self.assertNotIn(self.account.email, raw)
                self.assertNotIn('never show', raw)
                self.assertEqual(target.stat().st_mode & 0o777, 0o600)
                self.assertEqual(json.loads(raw)['entries'][0]['badge'], icon)
            publish(self.runtime, clear=True)
            self.assertFalse(target.exists())
