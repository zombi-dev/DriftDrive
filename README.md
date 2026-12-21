<p align="center">
  <img src="docs/images/banner.svg" width="100%" alt="Drift Drive — Google Drive for Linux">
</p>

<p align="center">
  <a href="https://github.com/zombi-dev/DriftDrive/releases/tag/v0.3.1"><strong>Download preview</strong></a> &nbsp; · &nbsp;
  <a href="docs/google-setup.md"><strong>Set up Google credentials</strong></a> &nbsp; · &nbsp;
  <a href="docs/user-guide.md">User guide</a> &nbsp; · &nbsp;
  <a href="https://github.com/zombi-dev/DriftDrive/issues/new/choose">Report an issue</a>
</p>

<p align="center">
  <a href="https://github.com/zombi-dev/DriftDrive/actions/workflows/ci.yml"><img alt="Linux build and test status" src="https://github.com/zombi-dev/DriftDrive/actions/workflows/ci.yml/badge.svg?branch=main"></a>
  <a href="https://github.com/zombi-dev/DriftDrive/releases"><img alt="Preview 0.3.1" src="https://img.shields.io/badge/preview-0.3.1-23685d"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-417d68"></a>
</p>

**Drift Drive** brings Google Drive into your Linux file manager. Stream a large drive without downloading it all, keep a project available offline, or back up your camera folder to Google Photos. The desktop app uses GTK 4 and libadwaita, with [rclone](https://rclone.org/) handling transfers.

> [!IMPORTANT]
> **First launch requires your own Google Desktop OAuth JSON.** Follow the [step-by-step setup guide](docs/google-setup.md) to create a Personal client, enable Drive and import the file. The public packages contain no shared Google credentials.

<p align="center">
  <a href="docs/images/drive.png"><img src="docs/images/drive.png" width="760" alt="Drift Drive streaming My Drive into a Linux folder with one offline pin and storage usage"></a>
</p>

## Get started

Download **one** package from [the 0.3.1 preview](https://github.com/zombi-dev/DriftDrive/releases/tag/v0.3.1). Both downloads are for **x86_64**. The native package is the best fit for CachyOS and Arch with KDE.

| Download | File manager integration |
| --- | --- |
| [CachyOS / Arch package](https://github.com/zombi-dev/DriftDrive/releases/download/v0.3.1/DriftDrive-0.3.1-x86_64.pkg.tar.zst) | FUSE mount, optional WebDAV, Dolphin overlays and right-click actions |
| [Standalone Flatpak](https://github.com/zombi-dev/DriftDrive/releases/download/v0.3.1/DriftDrive-x86_64.flatpak) | Password-protected local WebDAV on Linux distributions with Flatpak |

<details>
<summary><strong>Verify your download</strong></summary>

Save <a href="https://github.com/zombi-dev/DriftDrive/releases/download/v0.3.1/SHA256SUMS">SHA256SUMS</a> beside your download. Run the following command in that directory. Check that the package you downloaded shows <code>OK</code>.

```bash
sha256sum --ignore-missing -c SHA256SUMS
```

</details>

**CachyOS and Arch** · Run these commands in the download directory.

```bash
sudo pacman -U ./DriftDrive-0.3.1-x86_64.pkg.tar.zst
drift-drive
```

**Flatpak** · Install the bundle for your user. Allow Flatpak to install the GNOME 50 runtime if needed.

```bash
flatpak install --user --bundle ./DriftDrive-x86_64.flatpak
flatpak run io.github.zombi_dev.DriftDrive
```

Next, [create your Google credentials](docs/google-setup.md), choose **Import JSON**, then **Sign in with Google**. Select **My Drive → Start streaming** or [connect over WebDAV](docs/user-guide.md#stream-with-webdav). Signing in alone starts no backups.

## What you can do

| Workflow | How it works |
| :--- | :--- |
| **Stream** | Browse My Drive, shared drives and a read-only Shared with me view. Open Google Docs, Sheets and Slides in the browser. |
| **Pin** | Keep selected files and folders outside the cache. Edit existing files offline and sync changes when you reconnect. |
| **Mirror** | Sync a folder in both directions on a schedule. Conflicting edits are kept for review. **Deletions sync too.** |
| **Back up** | Send new and changed files to My Drive. Deleting a local file leaves the backup in place. |
| **Connect Photos** | Upload photos and videos to app-created albums after separate consent. |
| **Use Dolphin** | See sync status, pin files, copy Drive links and open sharing controls from the native context menu. |

| [![Computers tab in dark mode](docs/images/computers.png)](docs/images/computers.png) | [![Folders tab showing a pin, a mirror and backups](docs/images/folders.png)](docs/images/folders.png) |
| :---: | :---: |
| **Computers** · Back up this PC or link an existing one | **Folders** · Manage pins, mirrors and Photos backups |

*Screenshots show the Linux app with sample data. Select a screenshot to enlarge it.*

### How Computers works

Under **Computers**, link an [existing Google Drive computer](https://drive.google.com/drive/computers) and choose a folder inside it to stream, mirror or pin. Changes may sync to that device.

**This computer → Add backup** creates a one-way backup under **My Drive → Drift Drive Backups**. Drift Drive cannot register a new Linux device in Google’s official Computers list. [See what we tested](docs/compatibility.md#new-computer-registration).

## Before syncing important files

Start with a small test folder and keep an independent backup. Changes in a live mount affect Drive. Photos backups skip existing filenames, and offline pins sync edits to existing files only. [Choose the right workflow](docs/user-guide.md#how-folders-work) or check the [tested features and limitations](docs/compatibility.md#functionality-comparison).

This independent preview is distributed through GitHub. The [Arch recipe](packaging/aur/) and [Flatpak builder](packaging/flatpak/) are available for local builds. Drift Drive is currently unlisted on AUR and Flathub.

## Contribute

See [build instructions, tests and screenshot capture](CONTRIBUTING.md). Please remove account details, OAuth files and private paths from [bug reports](https://github.com/zombi-dev/DriftDrive/issues/new/choose).

Released under the [MIT license](LICENSE). Drift Drive is an independent project and has no affiliation with Google.
