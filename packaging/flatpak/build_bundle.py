#!/usr/bin/env python3
"""Build the self-distributed Flatpak using the already-installed runtimes."""

import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
APP_ID = "io.github.zombi_dev.DriftDrive"
RCLONE = "1.76.0"
RUNTIME = "org.gnome.Platform//50"
SDK = "org.freedesktop.Sdk//25.08"
RELEASE = {
    "x86_64": ("amd64", "b00f00b3266c3764413afe599d3ec316f6f43b3e0ea8a0bc1d186d2133e46df7"),
    "aarch64": ("arm64", "ee169016675e23a69d77240565133ff7dbc9b33d16fa8f7053d4af39f1eaeb78"),
}
LICENSE_HASH = "8cd2e9e750b90a04b7d82dbbca3930c696ae0309d7c10464f90a44f45754cd04"


def run(*arguments):
    subprocess.run(arguments, cwd=ROOT, check=True)


def download(url, file, fingerprint, limit):
    run("curl", "--fail", "--silent", "--show-error", "--location", "--max-time", "90",
        "--max-filesize", str(limit), "--output", file, url)
    if file.stat().st_size > limit or hashlib.sha256(file.read_bytes()).hexdigest() != fingerprint:
        raise RuntimeError(f"The upstream checksum did not match for {file.name}.")


def main():
    arch = subprocess.check_output(["flatpak", "--default-arch"], text=True).strip()
    if arch not in RELEASE:
        raise SystemExit(f"The self-distributed bundle currently supports x86_64 and aarch64, not {arch}.")
    flavor, checksum = RELEASE[arch]
    for runtime in (RUNTIME, SDK):
        if subprocess.run(["flatpak", "info", runtime], stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode:
            raise SystemExit(f"Install {runtime} to build the bundle.")
    destination = ROOT / "dist" / f"DriftDrive-{arch}.flatpak"
    destination.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".flatpak-", dir=destination.parent) as folder:
        work = Path(folder)
        app = work / "app"
        run("flatpak", "build-init", app, APP_ID, SDK, RUNTIME)
        run("make", "install", "PREFIX=", f"DESTDIR={app / 'files'}")
        version = f"rclone-v{RCLONE}-linux-{flavor}"
        archive = work / f"{version}.zip"
        download(f"https://downloads.rclone.org/v{RCLONE}/{archive.name}", archive, checksum, 45_000_000)
        target = app / "files/bin/rclone"
        with ZipFile(archive) as files:
            target.write_bytes(files.read(f"{version}/rclone"))
        target.chmod(0o755)
        license_path = app / "files/share/licenses/rclone/LICENSE"
        license_path.parent.mkdir(parents=True)
        download(f"https://raw.githubusercontent.com/rclone/rclone/v{RCLONE}/COPYING",
                 license_path, LICENSE_HASH, 10_000)
        run("flatpak", "build-finish", "--command=drift-drive", "--share=network", "--share=ipc",
            "--socket=wayland", "--socket=fallback-x11", "--device=dri",
            "--talk-name=org.kde.StatusNotifierWatcher", "--filesystem=xdg-documents/DriftDrive:create",
            app)
        run("flatpak", "build-export", work / "repo", app, "stable")
        output = work / destination.name
        run("flatpak", "build-bundle", "--runtime-repo=https://flathub.org/repo/flathub.flatpakrepo",
            work / "repo", output, APP_ID, "stable")
        os.replace(output, destination)
    print(destination)


if __name__ == "__main__":
    main()
