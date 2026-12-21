# Contributing to Drift Drive

## Run from source

On a current Arch or CachyOS system, install the native dependencies. Other distributions need Python 3.10+, PyGObject, GTK 4, libadwaita 1.6+, rclone 1.76+ and FUSE 3.

```bash
sudo pacman -S --needed git make python python-gobject gtk4 libadwaita rclone fuse3
git clone https://github.com/zombi-dev/DriftDrive.git
cd DriftDrive
make test
./bin/drift-drive
```

The test suite uses local files and temporary profiles. No Google account is required to run it. The source launcher shares the native app’s profile by default. For an isolated session, run the following from the checkout.

```bash
profile=$(mktemp -d)
XDG_CONFIG_HOME="$profile/config" XDG_DATA_HOME="$profile/data" \
  XDG_CACHE_HOME="$profile/cache" dbus-run-session -- ./bin/drift-drive
```

The profile remains in `$profile` when the app exits. Use [the setup guide](docs/google-setup.md) for manual testing. Keep OAuth JSON outside the repository. A development-only `oauth-client.json` at the checkout root takes precedence over the imported client. Keep that file absent when testing first launch.

## Dolphin plugins

Install CMake, a C++17 compiler, Qt 6 and KDE Frameworks 6 KIO development files. Arch supplies the build tools through `base-devel`, `cmake` and `kio`.

```bash
cmake -S dolphin -B build/dolphin -DCMAKE_BUILD_TYPE=Release
cmake --build build/dolphin
cmake --install build/dolphin --prefix "$HOME/.local"
```

The default plugin directory is `lib/qt6/plugins` relative to the install prefix. Override it with `-DPLUGIN_DIR=…` if needed. Fully close Dolphin before launching it with `QT_PLUGIN_PATH="$HOME/.local/lib/qt6/plugins" dolphin`.

## Build packages

Public builds must use a clean checkout with `OAUTH_CLIENT_FILE` unset. Never redistribute a package built with a personal registration. Review the output for private files, including any saved account state.

### Arch and CachyOS

The [VCS package](packaging/aur/PKGBUILD) fetches the current GitHub default branch. Install `base-devel` and Git first. Run `makepkg` as a regular user in a clean directory.

```bash
unset OAUTH_CLIENT_FILE
cd packaging/aur
makepkg -s
```

### Standalone Flatpak

Build on x86_64 or aarch64 with Flatpak, Make, curl, Python, `org.gnome.Platform//50` and `org.freedesktop.Sdk//25.08`. The builder downloads and verifies the matching rclone archive and license.

```bash
unset OAUTH_CLIENT_FILE
python3 packaging/flatpak/build_bundle.py
flatpak install --user --bundle "dist/DriftDrive-$(flatpak --default-arch).flatpak"
flatpak run io.github.zombi_dev.DriftDrive
```

## Screenshots

The renderer creates a temporary profile, imports a dummy client and renders the GTK windows with a fictional account. It has no transfer engine. To preview screenshots outside the tracked image folder, use Xvfb with `xauth` and a desktop icon theme.

```bash
GSK_RENDERER=cairo GTK_A11Y=none GSETTINGS_BACKEND=memory PYTHONPATH=. \
  xvfb-run -a -s "-screen 0 1800x1400x24" dbus-run-session -- \
  python3 tools/screenshots.py build/screenshots
```

## Send a change

Keep the change focused. Include a regression test for fixes, run `make test` and describe which desktop and package you tried. Changes to sync behavior should explain what happens to both copies on deletion, conflict and interruption. Use generated files for live tests. Never include credentials, callback links, access tokens or private folder names in a report or pull request.
