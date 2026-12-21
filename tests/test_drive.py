import base64
import hashlib
import json
import shutil
import tempfile
from threading import Thread
from time import monotonic, sleep
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

from drift_drive.backend import Command, Rclone
from drift_drive.model import Account, FolderTask, Store, remote_path
from drift_drive.oauth import DRIVE_SCOPE, authorize, load_client
from drift_drive.runtime import Runtime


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

    def credentials(self):
        path = self.root / 'client.json'
        values = {'client_id': 'demo.apps.googleusercontent.com', 'client_secret': 'demo-secret'}
        path.write_text(json.dumps({'installed': values}))
        return path

    def test_oauth_client_file_and_loopback(self):
        path = self.credentials()
        client = load_client(path)
        known = {}
        observations = []

        def browser(uri):
            parsed = urlsplit(uri)
            known.update({key: values[0] for key, values in parse_qs(parsed.query).items()})
            observations.append((parsed.scheme, parsed.hostname))

            def callback():
                wrong = known['redirect_uri'] + '?' + urlencode({'state': 'bad', 'code': 'wrong'})
                try:
                    urlopen(wrong, timeout=3).close()
                except HTTPError as error:
                    observations.append(error.code)
                    error.close()
                url = known['redirect_uri'] + '?' + urlencode({'state': known['state'], 'code': 'good'})
                with urlopen(url, timeout=3) as reply:
                    observations.append(reply.status)

            thread = Thread(target=callback)
            thread.start()
            self.addCleanup(thread.join, 4)

        with patch('drift_drive.oauth.exchange', return_value={'access_token': 'fixture'}) as exchange:
            self.assertEqual(authorize(client, (DRIVE_SCOPE,), browser, lambda: False, wait=4),
                             {'access_token': 'fixture'})
        _, redirect, code, verifier = exchange.call_args.args
        expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
        self.assertEqual(known['code_challenge_method'], 'S256')
        self.assertEqual(known['code_challenge'], expected)
        self.assertNotIn(client.secret, json.dumps(known))
        self.assertEqual(urlsplit(redirect).hostname, '127.0.0.1')
        self.assertEqual(code, 'good')
        self.assertEqual(observations, [('https', 'accounts.google.com'), 400, 200])
        path.write_text(json.dumps({'web': {}}))
        with self.assertRaises(RuntimeError):
            load_client(path)

    @unittest.skipUnless(shutil.which('rclone'), 'requires rclone')
    def test_app_credentials_create_private_account_config(self):
        engine = Rclone(self.store)
        credentials = self.credentials()
        fixture_token = {'access_token': 'local-test-token', 'refresh_token': 'local-test-refresh',
                         'token_type': 'Bearer', 'expiry': '2099-01-01T00:00:00Z'}
        profile = {'emailAddress': self.account.email, 'displayName': 'Example'}
        with patch('drift_drive.backend.authorize', return_value=fixture_token), \
                patch('drift_drive.backend.account_profile', return_value=profile):
            result = engine.authenticate(self.account, credentials, Command(), lambda _: None)
        self.assertEqual(result, profile)
        path = self.store.remote_config(self.account.id)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertIn('token = ' + json.dumps(fixture_token), path.read_text())
        with patch('drift_drive.backend.authorize', return_value=fixture_token), \
                patch('drift_drive.backend.account_profile', return_value={'emailAddress': 'other@example.org'}):
            with self.assertRaises(RuntimeError):
                engine.authenticate(self.account, credentials, Command(), lambda _: None)

    def test_sign_in_rejects_missing_and_duplicate_accounts_before_saving(self):
        self.store.accounts = [self.account]
        engine = Rclone(self.store)
        credentials = self.credentials()
        candidate = Account(label='Google Drive')
        for profile in ({}, {'emailAddress': self.account.email.upper()}):
            with self.subTest(profile=profile), patch.object(engine, 'check'), \
                    patch('drift_drive.backend.authorize', return_value={}), \
                    patch('drift_drive.backend.account_profile', return_value=profile):
                with self.assertRaises(RuntimeError):
                    engine.authenticate(candidate, credentials, Command(), lambda _: None)
                self.assertFalse(self.store.remote_config(candidate.id).exists())

    def test_saved_login_requires_a_successful_drive_check(self):
        self.store.accounts = [self.account]
        with patch('drift_drive.runtime.GLib.timeout_add'):
            runtime = Runtime(Mock(window=None), self.store)
        self.addCleanup(runtime.pool.shutdown)
        def status():
            return runtime.account_status(self.account)

        self.assertEqual(status(), 'Connection not checked')

        def finish(result, error):
            with patch.object(runtime, 'background') as background:
                runtime.refresh_account(self.account)
            key, _, callback = background.call_args.args
            runtime.operations[key] = Command()
            self.assertEqual(status(), 'Checking Drive…')
            del runtime.operations[key]
            callback(result, error)

        details = ([{'id': 'test', 'name': 'Team'}], {'used': 12})
        finish(details, None)
        self.assertEqual(status(), 'Connected')
        finish(None, RuntimeError('offline'))
        self.assertEqual(status(), 'Drive check failed')
        self.assertEqual(runtime.details[self.account.id], details)
        finish(details, None)
        self.assertEqual(status(), 'Connected')
        self.account.paused = True
        self.assertEqual(status(), 'Sync paused')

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
    def test_drive_backend_accepts_desktop_shortcuts_offline(self):
        # An alias remote skips Google's export-format validation. Initialise
        # the real backend with a known root and no network access instead.
        self.store.write_private(self.store.remote_config(self.account.id),
                                 '[drive]\ntype = drive\nroot_folder_id = root\n'
                                 'client_id = fixture.apps.googleusercontent.com\n'
                                 'client_secret = fixture\n'
                                 'token = {"access_token":"fixture","token_type":"Bearer",'
                                 '"expiry":"2099-01-01T00:00:00Z"}\n')
        engine = Rclone(self.store)
        engine.env.update(HTTPS_PROXY='http://127.0.0.1:1', NO_PROXY='')
        with patch.object(engine, 'query') as query:
            engine.lookup(self.account.id, '', '', Command())
        args = query.call_args.args[0]
        options = args[args.index('--stat') + 1:]
        self.assertEqual(options[options.index('--drive-export-formats') + 1], 'desktop')
        result = engine.query(engine.argv(self.account.id, 'rc', '--loopback',
                                          'operations/fsinfo', 'fs=drive:', *options), limit=5)
        self.assertTrue(result['Features']['About'])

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

    @unittest.skipUnless(shutil.which('rclone'), 'requires rclone')
    def test_webdav_requires_password_and_uploads_changes(self):
        self.store.accounts = [self.account]
        self.store.write_private(self.store.remote_config(self.account.id),
                                 f'[drive]\ntype = alias\nremote = {self.cloud}\n')
        (self.cloud / 'existing.txt').write_text('streamed')
        stream = Rclone(self.store).stream(self.account, '', None, webdav=True)
        try:
            args = stream.process.args
            self.assertEqual(args[args.index('--drive-export-formats') + 1], 'desktop')
            deadline = monotonic() + 5
            while not stream.ready and stream.process.poll() is None and monotonic() < deadline:
                sleep(0.05)
            self.assertTrue(stream.ready, list(stream.lines))
            url = f'http://127.0.0.1:{stream.port}'
            with self.assertRaises(HTTPError) as failure:
                urlopen(f'{url}/existing.txt', timeout=3)
            self.assertEqual(failure.exception.code, 401)
            failure.exception.close()
            auth = base64.b64encode(f'drift:{stream.password}'.encode()).decode()
            headers = {'Authorization': f'Basic {auth}'}
            with urlopen(Request(f'{url}/existing.txt', headers=headers), timeout=3) as data:
                self.assertEqual(data.read(), b'streamed')
            upload = Request(f'{url}/new.txt', b'edited locally', headers=headers, method='PUT')
            with urlopen(upload, timeout=3) as response:
                self.assertEqual(response.status, 201)
            result = self.cloud / 'new.txt'
            deadline = monotonic() + 8
            # rclone can publish a file just before it clears the upload queue.
            while monotonic() < deadline:
                disk = stream.stats()['diskCache']
                if result.exists() and not (disk['uploadsQueued'] or disk['uploadsInProgress']):
                    break
                sleep(0.05)
            self.assertEqual(result.read_text(), 'edited locally')
            stream.stop()
            self.assertIn(stream.process.wait(timeout=8), (0, 130))
        finally:
            if stream.process.poll() is None:
                stream.command.stop()
                stream.process.wait(timeout=8)
            stream.reap()


if __name__ == '__main__':
    unittest.main()
