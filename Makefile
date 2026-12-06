PREFIX ?= /usr/local
APP_ID = io.github.zombi_dev.DriftDrive
PYTHON ?= python3
OAUTH_CLIENT_FILE ?= $(wildcard oauth-client.json)

.PHONY: test install
test:
	$(PYTHON) -m unittest discover -s tests -v

install:
	install -Dm755 bin/drift-drive "$(DESTDIR)$(PREFIX)/bin/drift-drive"
	install -d "$(DESTDIR)$(PREFIX)/share/drift-drive/drift_drive"
	install -m644 drift_drive/*.py "$(DESTDIR)$(PREFIX)/share/drift-drive/drift_drive/"
ifneq ($(strip $(OAUTH_CLIENT_FILE)),)
	$(PYTHON) -c 'from drift_drive.oauth import load_client; import sys; load_client(sys.argv[1])' "$(OAUTH_CLIENT_FILE)"
	install -m644 "$(OAUTH_CLIENT_FILE)" "$(DESTDIR)$(PREFIX)/share/drift-drive/oauth-client.json"
endif
	install -Dm644 assets/$(APP_ID).desktop "$(DESTDIR)$(PREFIX)/share/applications/$(APP_ID).desktop"
	install -Dm644 assets/$(APP_ID).metainfo.xml "$(DESTDIR)$(PREFIX)/share/metainfo/$(APP_ID).metainfo.xml"
	install -Dm644 assets/icons/hicolor/scalable/apps/$(APP_ID).svg "$(DESTDIR)$(PREFIX)/share/icons/hicolor/scalable/apps/$(APP_ID).svg"
	install -Dm644 LICENSE "$(DESTDIR)$(PREFIX)/share/licenses/drift-drive/LICENSE"
