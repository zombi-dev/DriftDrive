# Set up Google sign-in

[Drift Drive](../README.md) · [Download the preview](https://github.com/zombi-dev/DriftDrive/releases) · [User guide](user-guide.md)

The preview comes without Google credentials. To connect **your own account**, create a **Personal** Google Cloud project, download one **Desktop app** JSON file, then import it in Drift Drive. You only need to do this once per installation. If you already have a Desktop app JSON for your account, [check the APIs](#2-enable-the-apis) and use that file.

> [!IMPORTANT]
> Keep the JSON file private. Never paste its contents, your sign-in URL or a token into a GitHub issue. Drift Drive never asks you for your Google password.

## 1. Get the Desktop app JSON

1. Open [Google’s Personal setup page](https://console.cloud.google.com/auth/overview/personal) in a browser. Check the profile picture in the top right. Use the account whose Drive you want to connect.
2. Select a Personal project or choose **Create a new project**. If this is your first Personal project, Google may create `personal-mode-app` when you continue. Remember the project name.
3. Choose **Desktop app** for **Application type**. Leave the optional AI agent box unchecked. You can use **Drift Drive** if Google asks for a client name.
4. Review Google’s terms and continue if you agree.
5. In **OAuth client created**, select **Download JSON** before closing the dialog. Save the file somewhere private, outside any synced folders. Leave the filename as downloaded.

Only the account that creates the Personal app can use it. There is no test-user list to maintain. Google requires a separate project if you later want an External or Internal audience. See [Google’s Personal mode instructions](https://support.google.com/cloud/answer/15544987?hl=en).

## 2. Enable the APIs

Open each link below. **Check the selected project at the top of the console each time.** If the button says **Manage**, the API is already enabled.

| Google Cloud page | What to do |
| --- | --- |
| [Google Drive API](https://console.cloud.google.com/apis/library/drive.googleapis.com) | Select **Enable**. Drift Drive uses this for Drive sign-in and file access. |
| [Photos Library API](https://console.cloud.google.com/apis/library/photoslibrary.googleapis.com) | Optional. Enable this only if you want to back up photos or videos. |

## 3. Import the file and connect

<p align="center"><img src="images/setup.png" width="720" alt="Drift Drive first launch with Import JSON and Open setup guide buttons"></p>

1. Open **Drift Drive → Import JSON**. Choose the file from step 1. It usually starts with `client_secret_` and ends in `.json`.
2. Select **Sign in with Google**. In your browser, choose the same Google account and review the requested access. Approve only if you’re comfortable with the [permissions below](#what-youre-granting).
3. When the browser asks you to return to Drift Drive, close that tab. Look for **Connected** and your email in the app. No folders upload automatically on a new installation.
4. On **Drive**, select **My Drive**. In the native app choose **Start streaming → Open folder**. In Flatpak choose **Start WebDAV → Connection details** and [connect your file manager](user-guide.md#stream-with-webdav).

For optional photo backup, open **Folders → Connect Photos**, approve the separate request with the same account, then select **Add backup** when you’re ready. Review the folder and album before starting. Removing the backup later leaves uploaded media in Photos.

## What you’re granting

- **Drive** uses [full Drive access](https://developers.google.com/workspace/drive/api/guides/api-specific-auth) to browse existing folders, download files and send your edits back to Google. This includes the ability to create, change and delete files. Start with a test folder before enabling a two-way mirror.
- **Photos** requests [upload access and read access to app-created media](https://developers.google.com/photos/overview/authorization). Drift Drive checks your verified email to match your Drive account.
- **Browser sign-in** uses [Google’s desktop OAuth flow](https://developers.google.com/identity/protocols/oauth2/native-app) with PKCE. A temporary listener on `127.0.0.1` receives Google’s response on this computer. You do not need to add a redirect URL, create an API key, or open a router port.

### Where the files go

The importer saves the client ID and client secret in `oauth-client.json` with owner-only permissions. The separate `accounts/` directory holds sign-in tokens. These are local files in plain text. Protect both the directory and your original download.

| Installation | Default configuration directory |
| --- | --- |
| Native | `~/.config/drift-drive/` or `$XDG_CONFIG_HOME/drift-drive/` |
| Flatpak | `~/.var/app/io.github.zombi_dev.DriftDrive/config/drift-drive/` |

Native and Flatpak installations have separate settings. In the public preview you can change the JSON under **Preferences → Google sign-in → Import JSON**. This applies to future sign-ins. Use **Sign in again** and **Reconnect** for existing Drive and Photos connections.

To disconnect, stop streaming and wait for transfers to finish, then select **Drive → Disconnect**. This removes the account’s saved sign-in and scheduled workflows. Local files, remote files and the imported OAuth client remain. To revoke the authorization at Google, review [your Google Account connections](https://myaccount.google.com/connections). If you no longer use the client, close the app and remove its `oauth-client.json` and downloaded copy.

## Troubleshooting

| What you see | What to check |
| --- | --- |
| The app asks for a Desktop client or Google reports `redirect_uri_mismatch` | Create a **Desktop app** client. Web apps, service accounts and API keys cannot be imported. |
| You closed the download dialog or lost the JSON | Create another **Desktop app** client in the same project under [Google Auth Platform → Clients](https://console.cloud.google.com/auth/clients). Download the new JSON immediately. |
| `client_user_mismatch` | Choose the account that created the Personal app. Another project owner cannot sign in as the creator. |
| An API is disabled or Google returns HTTP 403 | Check the project selector in step 2. Wait for any recent changes to apply, then retry. A managed account may also have administrator restrictions. |
| Sign-in times out | Start again. Use the default browser on the same machine within five minutes and allow it to reach `127.0.0.1`. Never share the callback URL. |
| Drive works but Photos fails | Enable **Photos Library API** in the same project, then reconnect with the Drive account and grant the requested Photos permissions. |
| The file picker cannot see your JSON | Choose a local file in the graphical desktop session. Flatpak uses your desktop’s file chooser portal. Check that it is running. |

Still stuck? [Report a problem](https://github.com/zombi-dev/DriftDrive/issues/new/choose) with your app version, Linux distribution and the error text. Remove personal identifiers and credentials before posting.
