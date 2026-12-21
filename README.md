# Drift Drive

Drift Drive is an independent Linux desktop client for Google Drive. It uses GTK and libadwaita for the desktop interface and rclone for caching, transfers and filesystem access.

The private CachyOS preview has connected to Google Drive with a Personal desktop registration. Live checks covered account identity, token renewal, storage usage, shared-drive discovery and read-only streaming. Uploads and two-way sync have been tested with local fixtures. See the [verification notes](docs/compatibility.md) for the remaining gaps.

## Use a configured build

1. Launch **Drift Drive** and choose **Sign in with Google**. Choose the account that created the Personal registration and review Google's request for Drive access.
2. Once the account shows **Connected**, select **My Drive** and choose **Start streaming** in the native app. Select **Open folder** to browse in your file manager. Streaming loads files on demand. Edits and deletions in this folder affect Drive.
3. To reconnect automatically, turn on **Stream My Drive when Drift Drive starts**. Starting the app at login is a separate preference. Both options are off initially.

## Run the preview on CachyOS or Arch

The native build needs Python, PyGObject, GTK 4, libadwaita 1.6 or later, rclone 1.76 or later, and FUSE 3.

```bash
make test
./bin/drift-drive
```

The [AUR packaging files](packaging/aur/) use the Git checkout as their source. The local package can be built against a mirror of the local repository while the upstream URL is awaiting publication. A default source package omits the Personal registration. Use a private installation for the owner-only preview. A system-wide package makes its embedded registration readable by other users on that computer.

## Build the standalone Flatpak

The builder uses Flatpak, Make, curl, Python, the GNOME 50 runtime, and the Freedesktop 25.08 SDK. It downloads a checksum-pinned rclone release for the selected machine architecture. It supports native builds on x86_64 and aarch64.

```bash
python3 packaging/flatpak/build_bundle.py
flatpak install --user --bundle dist/DriftDrive-x86_64.flatpak
flatpak run io.github.zombi_dev.DriftDrive
```

On aarch64, the generated file is `DriftDrive-aarch64.flatpak`. The runtime must also be available on the system.

Native builds present streaming drives as FUSE folders. The Flatpak and the native WebDAV option stream to a local-only authenticated endpoint. In **Connection details**, copy the session password and use the displayed address and the username `drift` in a WebDAV-capable file manager. Passwords rotate when a stream restarts.

## How folders work

- **Two-way mirror** starts in an empty local folder. Changes and deletions propagate in both directions. In a conflict, both versions are retained. Drift Drive checks that both sides still have the mirror’s marker, limits bulk deletions, and keeps replaced local files in its data directory.
- **Drive backup** uploads new and changed files. Files deleted locally stay in Drive. The default destination is a folder under `My Drive/Drift Drive Backups`.
- **Offline copy** stores a copy of a selected file or folder in a normal local directory. A two-way mirror handles offline edits that need to sync back.
- **Photos backup** schedules uploads of supported media to an app-created Google Photos album after separate consent.

Google Docs, Sheets and Slides appear as browser shortcuts while streaming. Shared drives are available to accounts that have access. Drive sharing opens in the browser with its existing permissions.

## Personal preview sign-in

For a single account, use [Google’s Personal onboarding](https://console.cloud.google.com/auth/overview/personal) and select **Desktop app**. Enable the Google Drive API in that same project. Only the creator can sign in. [Google’s audience rules](https://support.google.com/cloud/answer/15544987?hl=en) require a separate project for a future public release.

For development, save the Desktop JSON as `oauth-client.json` at the checkout root with owner-only permissions. The launcher reads it directly. Git ignores it and a default package build leaves it out. Keep any packages built with the Personal client private.

## Release sign-in

The project maintainer registers a Google OAuth Desktop client for Drift Drive and enables the Drive API. Enable the Photos Library API for Photos backup. The app requests public Drive and Photos scopes with Google’s browser consent screens. Google classifies whole-Drive access as restricted and requires verification for public distribution.

The maintainer explicitly sets `OAUTH_CLIENT_FILE` to the absolute path of the Desktop JSON for `make install` or the Flatpak builder. Use a clean staging directory. Only the client ID and client secret are included. Anyone who has the package can read both values. Users of a configured release only sign in and grant access. Keep registrations and account tokens out of source control.

[Google desktop OAuth](https://developers.google.com/identity/protocols/oauth2/native-app) · [Drive scope requirements](https://developers.google.com/workspace/drive/api/guides/api-specific-auth) · [Photos authorization](https://developers.google.com/photos/overview/authorization)

See [installer evidence and known differences](docs/compatibility.md) for the current parity and verification status.
