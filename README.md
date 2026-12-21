# Drift Drive

Drift Drive is an independent Linux desktop client for Google Drive. It uses GTK and libadwaita for the desktop interface and rclone for caching, transfers and filesystem access.

The private CachyOS preview has connected to Google Drive and Google Photos with a Personal desktop registration. Live checks covered account identity, token renewal, storage usage, shared-drive discovery and read-only streaming. Generated test files passed live two-way sync in My Drive and inside an existing Google Computers folder. A separate Photos test uploaded one generated image and verified it in the album. See the [verification notes](docs/compatibility.md) for the remaining gaps.

## Use a configured build

1. Launch **Drift Drive** and choose **Sign in with Google**. Choose the account that created the Personal registration and review Google's request for Drive access.
2. Once the account shows **Connected**, select **My Drive** and choose **Start streaming** in the native app. Select **Open folder** to browse in your file manager. Streaming loads files on demand. Edits and deletions in this folder affect Drive.
3. To reconnect automatically, turn on **Stream My Drive when Drift Drive starts**. Starting the app at login is a separate preference. Both options are off initially.

## Computers

### Back up this Linux computer to My Drive

Open **Computers → This computer → Add backup**. Choose a local folder, review the Google account and destination, then select **Start backup**. Canceling leaves the folder unscheduled. If sync is paused, the first upload waits until you resume.

The destination is `My Drive / Drift Drive Backups / <hostname> (<short ID>) / <folder>`. The short ID distinguishes installations with the same hostname. Drift Drive remembers the destination and numbers folders with the same name when both are scheduled. This optional backup creates ordinary folders in My Drive. It does not register a new device with Google.

New and changed files upload while Drift Drive runs. Deleting a local file keeps its backup. Cloud changes stay in Drive. Expand a backup under **This computer** or **Folders** to pause, run, remove or open it in Drive after its first successful upload. Removing a backup stops scheduling and keeps both copies.

### Connect an existing Google Drive computer

Open **Computers → Google Drive Computers** and choose **Find computers**. The app searches folder metadata and offers parentless folders owned by the signed-in account, excluding My Drive itself. Confirm the matches against the [Computers view](https://drive.google.com/drive/computers). If a device is missing, copy its top-level folder URL into **Add link**.

Choose **Browse** to stream that device. Expand a device and select **Choose folder** to mirror, back up or pin an existing subfolder. Sync changes can reach the other computer. Unlinking a computer removes its local connection only.

The [Drive API](https://developers.google.com/workspace/drive/api/reference/rest/v3) does not document a method to register a new computer. Creating a folder without a parent places it in [My Drive](https://developers.google.com/workspace/drive/api/reference/rest/v3/files). See the [registration test](docs/compatibility.md#new-computer-registration) for the results on a live account.

## Offline pins and Dolphin

Use **Drive → Pin by path** or right-click a streamed item in Dolphin and choose **Drift Drive → Make available offline**. Pinning stores a persistent copy outside the streaming cache. Check **Folders** for download status. Open that local copy to edit offline. When connected, Drift Drive compares content checksums and syncs updates to existing files. Conflicting changes are kept for review. Deletions and new local files are not sent by pins. Use a mirror when you need those changes to sync. Google-native documents require a browser.

Stop the online stream before selecting **Mount offline** to browse downloaded pins at the same location without network access. The offline mount is read-only. **Unpin** sends the managed local copy to Trash, including unsynced edits. It leaves the remote untouched.

The Arch package includes Qt 6 and KDE Frameworks 6 plugins for Dolphin. The status icons show streaming, queued transfers, available copies, paused transfers and errors. The context menu supports pinning, opening a local copy, immediate sync and Drive links. Sharing changes happen in the browser. The standalone Flatpak uses its own settings and WebDAV. It does not install host Dolphin plugins.

To build the native plugins separately, use CMake with Qt 6 and KF6 KIO development files. Adjust `PLUGIN_DIR` to match the Qt plugin location on your distribution.

```bash
cmake -S dolphin -B build/dolphin -DCMAKE_BUILD_TYPE=Release
cmake --build build/dolphin
cmake --install build/dolphin --prefix "$HOME/.local"
```

For a private plugin installation, start Dolphin with the plugin directory on `QT_PLUGIN_PATH`. A running Dolphin process will need to be reopened.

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
- **Photos backup** requires separate consent under **Folders → Connect Photos**. Sign in with the same account as Drive. Connecting alone schedules no uploads. Choose **Add backup**, select a local folder and enter an album name. Subfolders can create additional albums. Existing filenames are skipped, even when the local content changes. Only app-created media is readable through this connection. Removing the workflow leaves uploaded photos in Google Photos.

Google Docs, Sheets and Slides appear as browser shortcuts while streaming. Shared drives are available to accounts that have access. Drive sharing opens in the browser with its existing permissions.

## Personal preview sign-in

For a single account, use [Google’s Personal onboarding](https://console.cloud.google.com/auth/overview/personal) and select **Desktop app**. Enable the Google Drive API in that same project. Only the creator can sign in. [Google’s audience rules](https://support.google.com/cloud/answer/15544987?hl=en) require a separate project for a future public release.

For development, save the Desktop JSON as `oauth-client.json` at the checkout root with owner-only permissions. The launcher reads it directly. Git ignores it and a default package build leaves it out. Keep any packages built with the Personal client private.

## Release sign-in

The project maintainer registers a Google OAuth Desktop client for Drift Drive and enables the Drive API. Enable the Photos Library API for Photos backup. The app requests public Drive and Photos scopes with Google’s browser consent screens. Google classifies whole-Drive access as restricted and requires verification for public distribution.

The maintainer explicitly sets `OAUTH_CLIENT_FILE` to the absolute path of the Desktop JSON for `make install` or the Flatpak builder. Use a clean staging directory. Only the client ID and client secret are included. Anyone who has the package can read both values. Users of a configured release only sign in and grant access. Keep registrations and account tokens out of source control.

[Google desktop OAuth](https://developers.google.com/identity/protocols/oauth2/native-app) · [Drive scope requirements](https://developers.google.com/workspace/drive/api/guides/api-specific-auth) · [Photos authorization](https://developers.google.com/photos/overview/authorization)

See [installer evidence and known differences](docs/compatibility.md) for the current parity and verification status.
