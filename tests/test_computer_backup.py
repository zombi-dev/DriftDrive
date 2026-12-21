from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from drift_drive.backend import Rclone
from drift_drive.model import Account, FolderTask, Store


class ComputerBackupTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.store = Store(self.base / 'config', self.base / 'data', self.base / 'cache')
        self.account = Account('Personal', computers={'existing-123': 'Desktop'})
        self.store.accounts = [self.account]
        self.local = self.base / 'Documents'
        self.local.mkdir()

    def test_review_is_local_and_distinct_from_google_computers(self):
        with patch('drift_drive.model.socket.gethostname', return_value='Home PC'):
            job = self.store.plan_computer_backup(self.account, self.local)
            second = Account('Work')
            self.store.accounts.append(second)
            self.assertNotEqual(self.store.computer_backup_root(second),
                                self.store.computer_backup_root(self.account))
        self.assertEqual(job.remote, f'Drift Drive Backups/Home-PC ({self.account.id[:8]})/Documents')
        self.assertEqual(job.drive, '')
        self.assertEqual(self.account.computers, {'existing-123': 'Desktop'})
        self.assertEqual(self.store.tasks, [])
        self.assertFalse(self.store.state_file.exists())
        self.assertEqual(list(self.local.iterdir()), [])

    def test_restart_and_same_name_folders_keep_distinct_destinations(self):
        with patch('drift_drive.model.socket.gethostname', return_value='Computer'):
            first = self.store.add_task(self.store.plan_computer_backup(self.account, self.local))
        self.store.save()
        loaded = Store(self.store.config, self.store.data, self.store.cache)
        other = self.base / 'other' / 'Documents'
        other.mkdir(parents=True)
        with patch('drift_drive.model.socket.gethostname', return_value='Renamed'):
            job = loaded.plan_computer_backup(loaded.accounts[0], other)
        self.assertEqual(job.remote, first.remote + ' (2)')
        loaded.add_task(job)
        self.assertEqual(loaded.tasks, [first, job])
        self.assertEqual(loaded.accounts[0].computers, self.account.computers)

    def test_refuse_misdirected_backups_and_overlapping_destinations(self):
        job = self.store.add_task(self.store.plan_computer_backup(self.account, self.local))
        for drive, remote in [('shared-id', job.remote), ('computer:existing-123', job.remote),
                              ('', 'Other/PC/Documents'), ('', ''), ('', 'Drift Drive Backups/PC/..')]:
            with self.subTest(drive=drive, remote=remote), self.assertRaises(ValueError):
                FolderTask(self.account.id, 'computer_backup', str(self.local), remote, drive)
        other = self.base / 'separate'
        other.mkdir()
        with self.assertRaisesRegex(ValueError, 'overlaps'):
            self.store.add_task(FolderTask(self.account.id, 'backup', str(other), job.remote + '/Nested'))
        self.assertEqual(self.store.tasks, [job])

    def test_source_cannot_be_redirected_after_review(self):
        job = self.store.plan_computer_backup(self.account, self.local)
        other = self.base / 'other'
        other.mkdir()
        self.local.rmdir()
        self.local.symlink_to(other, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'folder changed'):
            self.store.add_task(job)
        self.assertFalse(self.store.tasks)

    @unittest.skipUnless(shutil.which('rclone'), 'requires rclone')
    def test_local_copy_updates_files_without_deleting_or_pulling(self):
        cloud = self.base / 'drive'
        cloud.mkdir()
        self.store.write_private(self.store.remote_config(self.account.id),
                                 f'[drive]\ntype = alias\nremote = {cloud}\n')
        job = self.store.add_task(self.store.plan_computer_backup(self.account, self.local))
        (self.local / 'keep.txt').write_text('keep')
        (self.local / 'change.txt').write_text('first')
        (self.local / 'empty').mkdir()
        engine = Rclone(self.store)
        engine.sync(job)
        out = cloud / job.remote
        self.assertTrue((out / 'empty').is_dir())
        self.assertEqual((out / 'change.txt').read_text(), 'first')
        (out / 'remote-only.txt').write_text('remote')
        (self.local / 'keep.txt').unlink()
        (self.local / 'change.txt').write_text('second version')
        engine.sync(job)
        self.assertEqual((out / 'keep.txt').read_text(), 'keep')
        self.assertEqual((out / 'change.txt').read_text(), 'second version')
        self.assertEqual((out / 'remote-only.txt').read_text(), 'remote')
        self.assertFalse((self.local / 'remote-only.txt').exists())
        self.assertFalse((self.local / 'keep.txt').exists())
        self.assertEqual(list(cloud.iterdir()), [cloud / 'Drift Drive Backups'])
