import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from drift_drive.backend import Rclone, authorize_link, oauth_config
from drift_drive.model import Account, FolderTask, Store, remote_path


class DriveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.store = Store(self.root / 'config', self.root / 'data', self.root / 'cache')
        self.account = Account(label='Example', email='example@example.org')
        self.cloud = self.root / 'cloud'
        self.cloud.mkdir()
        self.local = self.root / 'local'
        self.local.mkdir()

    def test_config_roundtrip_and_distinct_accounts(self):
        self.store.accounts = [self.account, Account(label='Second')]
        self.store.add_task(FolderTask(self.account.id, 'mirror', str(self.local)))
        self.store.save()
        loaded = Store(self.store.config, self.store.data, self.store.cache)
        self.assertEqual(loaded.accounts, self.store.accounts)
        self.assertEqual(loaded.tasks, self.store.tasks)
        self.assertEqual(self.store.state_file.stat().st_mode & 0o777, 0o600)
        self.assertNotEqual(self.store.remote_config(self.account.id),
                            self.store.remote_config(self.store.accounts[1].id))

    def test_oauth_client_file_and_loopback(self):
        oauth = self.root / 'client.json'
        values = {'client_id': 'demo.apps.googleusercontent.com', 'client_secret': 'demo-secret'}
        oauth.write_text(json.dumps({'installed': values}))
        self.assertIn('scope = drive', oauth_config(oauth, 'drive'))
        self.assertNotIn('scope = drive', oauth_config(oauth, 'googlephotos'))
        oauth.write_text(json.dumps({'web': values}))
        with self.assertRaises(ValueError):
            oauth_config(oauth, 'drive')
        link = 'http://127.0.0.1:53682/auth?state=abc'
        self.assertEqual(authorize_link(f'NOTICE: go to {link}'), link)
        self.assertIsNone(authorize_link('http://127.0.0.1:53682/auth?state=s%40bad extra'))
        self.assertIsNone(authorize_link('https://bad.example/http://127.0.0.1:53682/auth?state=abc'))

    def test_folder_overlap_and_remote_escape(self):
        self.assertEqual(remote_path('Work/Steve’s notes'), 'Work/Steve’s notes')
        for path in ('a/../b', 'a//b', '/a', 'a\n[b]', 'a\\b'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                remote_path(path)
        self.store.accounts = [self.account]
        self.store.add_task(FolderTask(self.account.id, 'mirror', str(self.local)))
        nested = self.local / 'sub'
        nested.mkdir()
        with self.assertRaises(ValueError):
            self.store.add_task(FolderTask(self.account.id, 'backup', str(nested), 'Backups/test'))

    @unittest.skipUnless(shutil.which('rclone'), 'requires rclone')
    def test_mirror_push_pull_and_access_guard(self):
        self.store.accounts = [self.account]
        self.store.write_private(self.store.remote_config(self.account.id),
                                 f'[drive]\ntype = alias\nremote = {self.cloud}\n')
        engine = Rclone(self.store)
        job = self.store.add_task(FolderTask(self.account.id, 'mirror', str(self.local)))
        (self.cloud / 'from-cloud.txt').write_text('there')
        engine.sync(job)
        job.ready = True
        self.assertEqual((self.local / 'from-cloud.txt').read_text(), 'there')
        (self.local / 'from-local.txt').write_text('here')
        (self.cloud / 'new-cloud.txt').write_text('new')
        engine.sync(job)
        self.assertEqual((self.cloud / 'from-local.txt').read_text(), 'here')
        self.assertEqual((self.local / 'new-cloud.txt').read_text(), 'new')
        (self.cloud / job.marker).unlink()
        with self.assertRaises(RuntimeError):
            engine.sync(job)
        self.assertEqual((self.local / 'from-cloud.txt').read_text(), 'there')

    @unittest.skipUnless(shutil.which('rclone'), 'requires rclone')
    def test_backup_and_offline_keep_deleted_source_files(self):
        self.store.accounts = [self.account]
        self.store.write_private(self.store.remote_config(self.account.id),
                                 f'[drive]\ntype = alias\nremote = {self.cloud}\n')
        engine = Rclone(self.store)
        (self.local / 'photo.txt').write_text('backup contents')
        backup = self.store.add_task(FolderTask(self.account.id, 'backup', str(self.local), 'Backups/test'))
        engine.sync(backup)
        (self.local / 'photo.txt').unlink()
        engine.sync(backup)
        self.assertEqual((self.cloud / 'Backups/test/photo.txt').read_text(), 'backup contents')
        offline = self.root / 'offline'
        offline.mkdir()
        pin = self.store.add_task(FolderTask(self.account.id, 'offline', str(offline), 'Backups/test'))
        engine.sync(pin)
        (self.cloud / 'Backups/test/photo.txt').unlink()
        engine.sync(pin)
        self.assertEqual((offline / 'photo.txt').read_text(), 'backup contents')


if __name__ == '__main__':
    unittest.main()
