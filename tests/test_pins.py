import base64
from pathlib import Path
import shutil
import tempfile
from time import monotonic, sleep
import unittest
from urllib.request import Request, urlopen

from drift_drive.backend import Rclone
from drift_drive.model import Account, Store


@unittest.skipUnless(shutil.which('rclone'), 'requires rclone')
class PinTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.cloud = self.root / 'cloud'
        (self.cloud / 'Work').mkdir(parents=True)
        self.original = self.cloud / 'Work/note.txt'
        self.original.write_text('first revision')
        self.store = Store(self.root / 'cfg', self.root / 'data', self.root / 'cache')
        self.account = Account(label='Personal')
        self.store.accounts.append(self.account)
        self.store.write_private(self.store.remote_config(self.account.id),
                                 f'[drive]\ntype = alias\nremote = {self.cloud}\n')
        self.engine = Rclone(self.store)

    def test_pin_survives_restart_refreshes_and_protects_conflicts(self):
        pin = self.store.add_pin(self.account, '', 'Work/note.txt', False)
        self.engine.sync(pin)
        self.store.save()
        saved = Store(self.store.config, self.store.data, self.store.cache)
        self.assertEqual(saved.tasks, [pin])
        local = Path(saved.tasks[0].local)
        self.assertEqual(local.read_text(), 'first revision')
        self.original.write_text('new cloud data')
        Rclone(saved).sync(pin)
        self.assertEqual(local.read_text(), 'new cloud data')
        local.write_text('made offline')
        self.engine.sync(pin)
        self.assertEqual(self.original.read_text(), 'made offline')
        self.original.write_text('cloud conflict')
        local.write_text('local conflict')
        with self.assertRaisesRegex(RuntimeError, 'need review'):
            self.engine.sync(pin)
        self.assertEqual(self.original.read_text(), 'cloud conflict')
        self.assertEqual(local.read_text(), 'local conflict')

    def test_pinned_folder_streams_without_remote_or_credentials(self):
        pin = self.store.add_pin(self.account, '', 'Work', True)
        self.engine.sync(pin)
        self.store.remote_config(self.account.id).unlink()
        self.cloud.rename(self.root / 'unavailable')
        stream = self.engine.stream(self.account, '', None, webdav=True, offline=True)
        try:
            deadline = monotonic() + 5
            while not stream.ready and monotonic() < deadline:
                sleep(.05)
            self.assertTrue(stream.ready, list(stream.lines))
            password = base64.b64encode(f'drift:{stream.password}'.encode()).decode()
            req = Request(f'http://127.0.0.1:{stream.port}/Work/note.txt',
                          headers={'Authorization': 'Basic ' + password})
            with urlopen(req, timeout=4) as reply:
                self.assertEqual(reply.read(), b'first revision')
            stream.stop()
        finally:
            stream.command.stop()
            stream.process.wait(timeout=8)
            stream.reap()

    def test_overlap_and_symlinks_are_rejected(self):
        pin = self.store.add_pin(self.account, '', 'Work', True)
        with self.assertRaises(ValueError):
            self.store.add_pin(self.account, '', 'Work/note.txt', False)
        path = Path(pin.local)
        path.parent.mkdir(parents=True)
        path.symlink_to(self.cloud)
        with self.assertRaises(ValueError):
            self.engine.sync(pin)
