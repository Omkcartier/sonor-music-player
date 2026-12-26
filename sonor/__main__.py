"""Application entrypoint for Sonor."""

from __future__ import annotations

import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio

from . import __app_id__
from .scanner import upsert_single_track
from .window import SonorWindow


class SonorApplication(Adw.Application):
    def __init__(self) -> None:
        super().__init__(
            application_id=__app_id__,
            flags=Gio.ApplicationFlags.HANDLES_OPEN,
        )
        self._win: SonorWindow | None = None

    def do_activate(self) -> None:
        if self._win is None:
            self._win = SonorWindow(self)
        self._win.present()

    def do_open(self, files, _n_files: int, _hint: str) -> None:
        self.do_activate()
        if self._win is None:
            return
        added = []
        for gfile in files:
            p = gfile.get_path()
            if p:
                t = upsert_single_track(p)
                if t:
                    added.append(t)
        if added:
            m = {tr.path: tr for tr in self._win._all_tracks}
            for t in added:
                m[t.path] = t
            self._win._set_library(list(m.values()))
            self._win._play_track(added[0])


def main() -> int:
    app = SonorApplication()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
