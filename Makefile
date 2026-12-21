PREFIX ?= /usr/local
APP_ID = io.github.zombi_dev.DriftDrive
PYTHON ?= python3
# A source checkout can use a Personal client without distributing it.
OAUTH_CLIENT_FILE ?=
CLIENT_DEST = $(DESTDIR)$(PREFIX)/share/drift-drive/oauth-client.json

.PHONY: test install
test:
	$(PYTHON) -m unittest discover -s tests -v

install:
ifeq ($(strip $(OAUTH_CLIENT_FILE)),)
ifneq ($(strip $(DESTDIR)),)
	@test ! -e "$(CLIENT_DEST)" || { echo "Staging directory contains a previous OAuth registration. Use a clean DESTDIR." >&2; exit 1; }
endif
endif
	install -Dm755 bin/drift-drive "$(DESTDIR)$(PREFIX)/bin/drift-drive"
	install -d "$(DESTDIR)$(PREFIX)/share/drift-drive/drift_drive"
	install -m644 drift_drive/*.py "$(DESTDIR)$(PREFIX)/share/drift-drive/drift_drive/"
ifneq ($(strip $(OAUTH_CLIENT_FILE)),)
	$(PYTHON) -c 'from drift_drive.oauth import stage_client; import sys; stage_client(*sys.argv[1:])' "$(OAUTH_CLIENT_FILE)" "$(CLIENT_DEST)"
endif
	install -Dm644 assets/$(APP_ID).desktop "$(DESTDIR)$(PREFIX)/share/applications/$(APP_ID).desktop"
	install -Dm644 assets/$(APP_ID).metainfo.xml "$(DESTDIR)$(PREFIX)/share/metainfo/$(APP_ID).metainfo.xml"
	install -Dm644 assets/icons/hicolor/scalable/apps/$(APP_ID).svg "$(DESTDIR)$(PREFIX)/share/icons/hicolor/scalable/apps/$(APP_ID).svg"
	install -Dm644 LICENSE "$(DESTDIR)$(PREFIX)/share/licenses/drift-drive/LICENSE"
