import os
import sys

from . import VERSION


def main():
    if sys.argv[1:] == ["--version"]:
        print(f"Drift Drive {VERSION}")
        return 0
    os.umask(0o077)
    try:
        import gi
        gi.require_version("Gtk", "4.0")
        gi.require_version("Adw", "1")
        from .desktop import Application
    except (ImportError, ValueError) as exc:
        print(f"Drift Drive needs PyGObject, GTK 4 and libadwaita. {exc}", file=sys.stderr)
        return 1
    return Application().run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
