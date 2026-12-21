import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from drift_drive.backend import Command, Rclone
from drift_drive.computers import FOLDER, PREFIX, discover, folder_id
from drift_drive.model import Account, FolderTask, Store


class ComputerTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.store = Store(base / 'config', base / 'data', base / 'cache')
        self.account = Account('Desktop')
        self.store.accounts = [self.account]
        self.engine = Rclone(self.store, 'rclone')
        self.engine.query = Mock()
        self.store.write_private(self.store.remote_config(self.account.id),
                                 '[drive]\ntoken = ' + json.dumps({'access_token': 'test'}) + '\n')

    def test_discovery_pages_and_saved_targets(self):
        root = 'desktop-1234'
        pages = [
            {'id': 'my-drive-1234'},
            {'files': [{'id': 'my-drive-1234'}, {'id': 'normal-id', 'parents': ['abc']}],
             'nextPageToken': 'next'},
            {'files': [{'id': root}]},
            {'id': root, 'name': 'Laptop', 'mimeType': FOLDER, 'ownedByMe': True,
             'capabilities': {'canListChildren': True}},
        ]
        with patch('drift_drive.computers.request_json', side_effect=pages) as request:
            self.account.computers = discover(self.engine, self.account, Command())
            self.assertIn('pageToken=next', request.call_args_list[2].args[2])
        self.store.save()
        loaded = Store(self.store.config, self.store.data, self.store.cache)
        self.assertEqual(loaded.accounts[0].computers, {root: 'Laptop'})
        self.assertEqual(self.engine.drive_flags(PREFIX + root), ['--drive-root-folder-id', root])
        self.assertEqual(self.engine.drive_flags(root), ['--drive-team-drive', root])

    def test_links_and_root_protection(self):
        self.assertEqual(folder_id('https://drive.google.com/drive/u/0/folders/desktop-1234?usp=sharing'),
                         'desktop-1234')
        for bad in ['../../unsafe', 'https://wrong.invalid/drive/folders/desktop-1234', 'root']:
            with self.assertRaises(ValueError):
                folder_id(bad)
        with self.assertRaises(ValueError):
            FolderTask(self.account.id, 'mirror', '/tmp/unused', '', 'computer:desktop-1234')
        with self.assertRaises(ValueError):
            self.engine.drive_flags('computer:../escape')
        with patch('drift_drive.computers.request_json', return_value={'id': 'my-drive-1234'}):
            with self.assertRaises(ValueError):
                discover(self.engine, self.account, Command(), 'my-drive-1234')

    def test_folder_id_lookup_and_ambiguity(self):
        item = {'Name': 'Documents', 'ID': 'documents-id', 'IsDir': True}
        self.engine.query.side_effect = [{'IsDir': True}, [item], {'IsDir': True}, [item, item]]
        args = (self.account.id, 'Documents', 'computer:desktop-1234', Command())
        self.assertEqual(self.engine.lookup(*args), item)
        with self.assertRaises(RuntimeError):
            self.engine.lookup(*args)
        for call in self.engine.query.call_args_list:
            self.assertIn('--drive-root-folder-id', call.args[0])

    def test_my_drive_backup_cannot_be_linked_as_a_computer(self):
        root = 'my-drive-1234'
        backup = dict(id='backup-1234', name='CachyOS', mimeType=FOLDER, ownedByMe=True,
                      parents=[root], capabilities={'canListChildren': True, 'canAddChildren': True})
        with patch('drift_drive.computers.request_json', side_effect=[{'id': root}, backup]):
            with self.assertRaisesRegex(ValueError, 'top of Computers'):
                discover(self.engine, self.account, Command(), backup['id'])
        self.assertFalse(self.account.computers)
