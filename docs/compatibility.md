# Installer evidence and compatibility

The Windows and macOS downloads were both identified as Google Drive 134.0.1.0. The investigation ran entirely on CachyOS and used static inspection. No original installer or installed client was executed. The Linux app was implemented independently against documented Google services and Linux desktop interfaces.

## Windows installer

- [GoogleDriveSetup.exe](https://dl.google.com/drive-file-stream/GoogleDriveSetup.exe) was 280,797,848 bytes. SHA-256 `2e723b70b0f6693fb4c9b5e63dc1f484e4874f5a8cbdd2c28c5c392517f95f8e`.
- The PE declares version 134.0.1.0. REA identified seven embedded RCDATA resources. Archive inventory found separate client payloads alongside an updater, an uninstaller, a WebView2 bootstrapper, and platform filesystem driver files. [REA](https://github.com/morluto/rea) evidence `ev_d8eb1febf2d70712bf7a603aceeadc243c04c2d33725034ce231bdf5250da70a`.
- The extracted x86-64 `GoogleDriveFS.exe` imports `dokancc32452.dll`, `WebView2Loader.dll` and Windows shell functions including `Shell_NotifyIconW`. The Dokan library exports mount, unmount and I/O dispatch functions. The separately shipped `drivefsext.dll` imports Windows shell and COM functions. REA evidence `ev_cb65cd2511911d044aa6ec4d4352275f68766a98b12908d11b62da4dddffb570`, `ev_08f262ffdbe989cdd40c1eac52232589565ee102cf7d500dbe64f982a431b6c2`, and `ev_3481483b0c77ba12181efa4083c03f70cb70e32e73d0aed339b959a743d80b54`. These are static declarations. The call paths, integration semantics and runtime behavior remain unobserved.

## macOS installer

- [GoogleDrive.dmg](https://dl.google.com/drive-file-stream/GoogleDrive.dmg) was 139,128,902 bytes. SHA-256 `81133901d4dc794c5f736e862af69a89a34b5d79feab975e0b13fbd09fc1dcc0`. REA retained the DMG root observation in `ev_78087bb256ec0d38290bf958ab2657aa47d2c20c97efabf7a7311427c28f0396`. The REA DMG member adapter and plist inspector require macOS.
- Independent read-only APFS and XAR extraction on Linux located Intel and ARM64 packages, an updater, and a shortcuts package. The Intel package declares 134.0.1.0 and macOS 13 as its minimum. Decoding the Intel payload exposed the main app and its Finder and File Provider extensions. Python’s plist parser read extension point identifiers `com.apple.FinderSync` and `com.apple.fileprovider-nonui`.
- The File Provider plist SHA-256 is `fb913ccb2b331bfaf59ef25db1e655d9d9b20662b0bd073746305f1b76bb9206` and the Finder Sync plist SHA-256 is `0add5241dc20260c4993c21a44c3031ac29f778be9016149a73b86fa11ffa483`. These declarations establish that the integrations ship in the package. [Google’s macOS File Provider help](https://support.google.com/drive/answer/12178485) describes how the original uses File Provider.

## Functionality comparison

| Google Drive for desktop workflow | Drift Drive preview |
| --- | --- |
| Sign in through Google, use several accounts and reconnect | Personal browser sign-in, loopback callback, PKCE, account profile and token refresh verified with one account. A public registration and multi-account testing remain open. |
| Stream file contents on demand | Native FUSE listed live My Drive root metadata in a CachyOS desktop session. Loopback WebDAV returned live root properties after authentication. File content and cached writes were tested on local fixtures only. |
| Mirror My Drive for offline editing | Scheduled two-way sync of My Drive or a chosen Drive folder. Local fixtures cover bidirectional changes and the missing-marker guard. |
| Mark streamed items available offline | Separate offline copies and mirror folders. Persistent pinning inside the streamed filesystem, unified placeholder state, and automatically refreshed file pins remain open. |
| Sync computer folders | Scheduled Drive backups under My Drive and configurable two-way folders. Registration in Google’s first-party **Computers** view remains unestablished. |
| Back up photos and videos | Scoped uploads to app-created Google Photos albums. Requires registration and live testing. Google restricts the Library API to app-created content. |
| Browse Shared drives and Shared with me | The shared-drive discovery query succeeded. Access to items inside a Workspace shared drive and the read-only Shared with me view still need live testing. |
| Open Google Docs, Sheets and Slides | Streaming exposes desktop shortcut files that open the browser. Mirrors skip native Google document types. |
| Share files and folders | Existing Drive URLs and browser-based access management. Native file-manager sharing actions remain open. |
| Tray, preferences, transfer status and launch at login | A Linux tray item, activity log and a startup setting. Full desktop and portal compatibility remains unverified. |
| Explorer and Finder overlays, Office presence and Outlook integration | Platform-specific integrations have no corresponding implementation in the preview. |

Workflow sources [Google Drive for desktop](https://support.google.com/drive/answer/10838124), [advanced Drive for desktop](https://support.google.com/drive/answer/16631477), [rclone Mount](https://rclone.org/commands/rclone_mount/), [rclone Bisync](https://rclone.org/bisync/), [rclone Google Drive](https://rclone.org/drive/), and [Google Photos API changes](https://developers.google.com/photos/support/updates).

## Verification notes

- A Personal Google client was used for the native preview. A temporary copy of the local account configuration with an expired access token obtained a fresh token and returned the same account profile. The original configuration stayed unchanged.
- The native desktop session and a private mount namespace both passed a read-only FUSE test. A restricted shell with `NoNewPrivs` set could not use the FUSE mount helper. Launch from the desktop or use the WebDAV option when a shell blocks mounting.
- The live tests used metadata requests. They did not open personal documents or write to Drive. The WebDAV test verified both anonymous rejection and authenticated access. The standalone Flatpak has a separate account store and needs its own sign-in.
- The private builds include the app registration. User access and refresh tokens stay in the local account directory. Keep private builds out of public downloads.

## Distribution

- **GitHub** has local Git history and a CI definition for the native build. The preview remains local at the owner’s request.
- **Arch and CachyOS** have a local `makepkg` build and an AUR recipe. Public AUR submission needs an upstream repository and an AUR-maintainer account with write access. [AUR submission guidelines](https://wiki.archlinux.org/title/AUR_submission_guidelines)
- **Flatpak** has a local standalone bundle. Flathub requires a human-authored submission manifest, disclosure of AI-generated material, and a human-submitted pull request. [Flathub requirements](https://docs.flathub.org/docs/for-app-authors/requirements#generative-ai-policy)
