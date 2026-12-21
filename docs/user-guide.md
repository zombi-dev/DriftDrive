# Using Drift Drive

[Download the preview](https://github.com/zombi-dev/DriftDrive/releases) · [Google sign-in](google-setup.md) · [Compatibility](compatibility.md)

## Open My Drive

1. [Import your Desktop app JSON and sign in](google-setup.md) the first time you open the app.
2. Once the account shows **Connected**, select **My Drive**. In the native app, choose **Start streaming → Open folder**. Streaming loads files on demand. Edits and deletions in this folder affect Drive.
3. To reconnect automatically, turn on **Stream My Drive when Drift Drive starts**. Starting the app at login is a separate preference. Both options are off initially.

## Stream with WebDAV

In Flatpak, select **Start WebDAV**. The native app offers **Use WebDAV** if FUSE is unavailable. Open **Connection details** and choose **Copy password → Open file manager**. If prompted, connect with the username `drift` and the session password. Each new stream uses a new password. Keep the app running while you use the connection.

## How folders work

Open **Folders → Add folder workflow** to choose the local folder and its destination. Begin with a small test folder. Check **Activity** for errors. Keep an independent backup before you enable mirroring.

- **Two-way mirror** starts in an empty local folder. Changes and deletions propagate in both directions. In a conflict, both versions are retained. Drift Drive checks that both sides still have the mirror’s marker, limits bulk deletions, and keeps replaced local files in its data directory.
- **Drive backup** uploads new and changed files. Files deleted locally stay in Drive. The default destination is a folder under `My Drive/Drift Drive Backups`.
- **Offline copy** stores a copy of a selected file or folder in a normal local directory. A two-way mirror handles offline edits that need to sync back.
- **Photos backup** requires separate consent under **Folders → Connect Photos**. Sign in with the same account as Drive. Connecting alone schedules no uploads. Choose **Add backup**, select a local folder and enter an album name. Subfolders can create additional albums. Existing filenames are skipped, even when the local content changes. Only app-created media is readable through this connection. Removing the workflow leaves uploaded photos in Google Photos.

Google Docs, Sheets and Slides appear as browser shortcuts while streaming. Shared drives are available to accounts that have access. Drive sharing opens in the browser with its existing permissions.

## Computers

### Back up this Linux computer to My Drive

Open **Computers → This computer → Add backup**. Choose a local folder, review the Google account and destination, then select **Start backup**. Canceling leaves the folder unscheduled. If sync is paused, the first upload waits until you resume.

The destination is `My Drive / Drift Drive Backups / <hostname> (<short ID>) / <folder>`. The short ID distinguishes installations with the same hostname. Drift Drive remembers the destination and numbers folders with the same name when both are scheduled. This optional backup creates ordinary folders in My Drive. It does not register a new device with Google.

New and changed files upload while Drift Drive runs. Deleting a local file keeps its backup. Cloud changes stay in Drive. Expand a backup under **This computer** or **Folders** to pause, run, remove or open it in Drive after its first successful upload. Removing a backup stops scheduling and keeps both copies.

### Connect an existing Google Drive computer

Open **Computers → Google Drive Computers** and choose **Find computers**. The app searches folder metadata and offers parentless folders owned by the signed-in account, excluding My Drive itself. Confirm the matches against the [Computers view](https://drive.google.com/drive/computers). If a device is missing, copy its top-level folder URL into **Add link**.

Choose **Browse** to stream that device. Expand a device and select **Choose folder** to mirror, back up or pin an existing subfolder. Sync changes can reach the other computer. Unlinking a computer removes its local connection only.

The [Drive API](https://developers.google.com/workspace/drive/api/reference/rest/v3) does not document a method to register a new computer. Creating a folder without a parent places it in [My Drive](https://developers.google.com/workspace/drive/api/reference/rest/v3/files). See the [registration test](compatibility.md#new-computer-registration) for the results on a live account.

## Offline pins and Dolphin

Use **Drive → Pin by path** or right-click a streamed item in Dolphin and choose **Drift Drive → Make available offline**. Pinning stores a persistent copy outside the streaming cache. Check **Folders** for download status. Open that local copy to edit offline. When connected, Drift Drive compares content checksums and syncs updates to existing files. Conflicting changes are kept for review. Deletions and new local files are not sent by pins. Use a mirror when you need those changes to sync. Google-native documents require a browser.

Stop the online stream before selecting **Mount offline** to browse downloaded pins at the same location without network access. The offline mount is read-only. **Unpin** sends the managed local copy to Trash, including unsynced edits. It leaves the remote untouched.

The Arch package includes two plugins for Dolphin built with Qt 6 and KDE Frameworks 6. Reopen Dolphin after installation. The status icons show streaming, queued transfers, available copies, paused transfers and errors. The context menu supports pinning, opening a local copy, immediate sync and Drive links. Sharing changes happen in the browser. The standalone Flatpak uses its own settings and WebDAV. It does not install host Dolphin plugins.

For plugin build instructions, see [Contributing](../CONTRIBUTING.md#dolphin-plugins).
