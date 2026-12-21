import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from drift_drive.model import Store
from drift_drive.oauth import import_client, load_client


class PackagingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.checkout = Path(tmp.name) / "local preview"
        self.checkout.mkdir()
        root = Path(__file__).resolve().parents[1]
        for name in ("Makefile", "LICENSE"):
            shutil.copyfile(root / name, self.checkout / name)
        for name in ("bin", "assets", "drift_drive"):
            shutil.copytree(root / name, self.checkout / name, ignore=shutil.ignore_patterns("__pycache__"))
        self.client = self.checkout / "oauth-client.json"
        self.settings = {"client_id": "example.apps.googleusercontent.com", "client_secret": "example-secret"}
        self.client.write_text(json.dumps({
            "installed": {**self.settings, "extra": "discard"},
            "refresh_token": "fixture-only",
        }))

    def stage(self, explicit=False):
        dest = self.checkout / "staging"
        env = os.environ.copy()
        for key in ("OAUTH_CLIENT_FILE", "MAKEFLAGS", "MAKEOVERRIDES", "MFLAGS"):
            env.pop(key, None)
        if explicit:
            env["OAUTH_CLIENT_FILE"] = str(self.client)
        subprocess.run(["make", "install", "PREFIX=/usr", f"DESTDIR={dest}"],
                       cwd=self.checkout, env=env, check=True, capture_output=True, text=True)
        return dest / "usr/share/drift-drive/oauth-client.json"

    def test_personal_registration_stays_in_checkout_by_default(self):
        self.assertFalse(self.stage().exists())
        self.assertEqual(load_client(self.client).identifier, self.settings["client_id"])

    def test_import_is_private_and_independent_of_the_download(self):
        store = Store(self.checkout / "profile", self.checkout / "data", self.checkout / "cache")
        import_client(store, self.client)
        self.client.unlink()
        saved = store.config / "oauth-client.json"
        self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
        self.assertEqual(json.loads(saved.read_text()), {"installed": self.settings})
        self.assertEqual(load_client(saved).identifier, self.settings["client_id"])
        self.assertFalse(store.accounts)
        self.assertFalse(store.tasks)
        self.assertFalse(self.stage().exists())

    def test_invalid_import_preserves_previous_registration(self):
        store = Store(self.checkout / "profile", self.checkout / "data", self.checkout / "cache")
        import_client(store, self.client)
        saved = store.config / "oauth-client.json"
        for value in ('{"web": {}}', '{"type":"service_account"}', 'bad json', ' ' * 65537):
            with self.subTest(value=value[:24]):
                self.client.write_text(value)
                with self.assertRaisesRegex(RuntimeError, "Desktop app"):
                    import_client(store, self.client)
                self.assertEqual(json.loads(saved.read_text()), {"installed": self.settings})

    def test_explicit_build_only_includes_desktop_fields(self):
        staged = self.stage(explicit=True)
        self.assertEqual(json.loads(staged.read_text()), {"installed": self.settings})
        self.assertEqual(load_client(staged), load_client(self.client))
        self.assertNotIn(self.settings["client_secret"], repr(load_client(staged)))

    def test_reused_staging_directory_cannot_leak_a_previous_client(self):
        staged = self.stage(explicit=True)
        with self.assertRaises(subprocess.CalledProcessError) as failure:
            self.stage()
        self.assertIn("previous OAuth registration", failure.exception.stderr)
        self.assertEqual(load_client(staged), load_client(self.client))
