from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from drift_drive.backend import Rclone, Command
from drift_drive.model import Store, Account, FolderTask
from drift_drive.oauth import PHOTOS_SCOPES, Client, exchange


class PhotosTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = Store(self.root / 'cfg', self.root / 'data', self.root / 'cache')
        self.account = Account('Example', 'test@example.org')
        self.store.accounts = [self.account]
        self.engine = Rclone(self.store, 'rclone')
        self.photos = self.store.remote_config(self.account.id, photos=True)

    def test_photos_rejects_partial_grants(self):
        response = dict(access_token='fake', refresh_token='unused', expires_in=3600,
                        scope=PHOTOS_SCOPES[0])
        with patch('drift_drive.oauth.request_json', return_value=response):
            with self.assertRaisesRegex(RuntimeError, 'permissions'):
                exchange(Client('example', 'demo'), 'local', 'code', 'proof', scopes=PHOTOS_SCOPES)

    def test_photos_must_match_drive_and_leave_drive_credentials_alone(self):
        drive = self.store.remote_config(self.account.id)
        self.store.write_private(drive, 'unmodified')
        user = dict(email_verified=True, email='wrong@example.org')
        with patch('drift_drive.backend.load_client', return_value=Client('id', 'test')), \
                patch.object(self.engine, 'check'), \
                patch('drift_drive.backend.authorize', return_value={'access_token': 'test'}) as auth, \
                patch('drift_drive.backend.account_profile', return_value=user):
            with self.assertRaisesRegex(RuntimeError, 'same Google'):
                self.engine.authenticate(self.account, None, Command(), None, photos=True)
            self.assertFalse(self.photos.exists())
            user['email'] = self.account.email
            self.engine.authenticate(self.account, None, Command(), None, photos=True)
            self.assertEqual(auth.call_args.args[1], PHOTOS_SCOPES)
        self.assertEqual(drive.read_text(), 'unmodified')
        self.assertIn('type = googlephotos', self.photos.read_text())
        self.assertEqual(self.photos.stat().st_mode & 0o777, 0o600)

    @unittest.skipUnless(shutil.which('rclone'), 'requires rclone')
    def test_photos_filter_media_and_keep_existing_uploads(self):
        source = self.root / 'camera'
        source.mkdir()
        (source / 'trip').mkdir()
        (source / 'image.JPG').write_bytes(b'original')
        (source / 'trip/video.mp4').write_bytes(b'video')
        (source / 'private.txt').write_text('do not upload')
        target = self.root / 'photos'
        target.mkdir()
        self.store.write_private(self.photos, f'[googlephotos]\ntype = alias\nremote = {target}\n')
        job = self.store.add_task(FolderTask(self.account.id, 'photos', str(source), 'Test'))
        self.engine.sync(job)
        out = target / 'album/Test'
        self.assertEqual((out / 'image.JPG').read_bytes(), b'original')
        self.assertEqual((out / 'trip/video.mp4').read_bytes(), b'video')
        self.assertFalse((out / 'private.txt').exists())

        (source / 'image.JPG').unlink()
        (source / 'trip/video.mp4').write_bytes(b'changed locally')
        (source / 'new.png').write_bytes(b'new')
        self.engine.sync(job)
        self.assertCountEqual([file.relative_to(out).as_posix() for file in out.rglob('*') if file.is_file()],
                              ['image.JPG', 'trip/video.mp4', 'new.png'])
        self.assertEqual((out / 'image.JPG').read_bytes(), b'original')
        self.assertEqual((out / 'trip/video.mp4').read_bytes(), b'video')
        self.assertEqual((out / 'new.png').read_bytes(), b'new')
