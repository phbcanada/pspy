# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

"""Displaying or editing a file must always say what happened when it
fails, and must find a launcher and an editor on Linux as well as macOS."""

import sys

from pspy import spy as spymod
from pspy.directory import direntry


class _FakeScreen:
    def __init__( self ):
        self.msgs = []

    def putmsg( self, msg, bold=False ):
        self.msgs.append(msg)

    defermsg = putmsg

    def spawnArgv( self, argv ):
        import subprocess
        return subprocess.run(argv).returncode

    def damaged( self ):
        pass

    def tobottomline( self ):
        pass

    def refresh( self ):
        pass

    def reposition( self ):
        pass


def _spy( tmp_path, monkeypatch, launcher ):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(spymod.time, "sleep", lambda s: None)
    s = spymod.spy()
    s.LAUNCHER = launcher
    screen = _FakeScreen()
    s._spy__myScreen = screen
    s.checkContent = lambda: None
    return (s, screen)


def test_success_says_so( tmp_path, monkeypatch ):
    (s, screen) = _spy(tmp_path, monkeypatch, "/usr/bin/true")
    assert s.application([direntry("song.mp3", False)]) is True
    assert screen.msgs == ["Opened song.mp3 with true"]


def test_failure_says_why( tmp_path, monkeypatch ):
    (s, screen) = _spy(tmp_path, monkeypatch, "/usr/bin/false")
    s.application([direntry("song.mp3", False)])
    assert screen.msgs == ["false: exit status 1"]


def test_missing_launcher_says_so( tmp_path, monkeypatch ):
    (s, screen) = _spy(tmp_path, monkeypatch, str(tmp_path / "no-such-opener"))
    s.application([direntry("song.mp3", False)])
    assert screen.msgs[0].startswith("Cannot run ")


def test_no_launcher_says_so( tmp_path, monkeypatch ):
    (s, screen) = _spy(tmp_path, monkeypatch, "")
    s.application([direntry("song.mp3", False)])
    assert screen.msgs == ["Can't display song.mp3"]


def test_default_opener_on_linux( monkeypatch ):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setattr(spymod.shutil, "which",
            lambda name: "/usr/bin/xdg-open" if name == "xdg-open" else None)
    assert spymod._defaultOpener() == "/usr/bin/xdg-open"
    monkeypatch.setattr(spymod.shutil, "which", lambda name: None)
    assert spymod._defaultOpener() == ""


def test_default_opener_on_macos( monkeypatch ):
    monkeypatch.setattr(sys, "platform", "darwin")
    assert spymod._defaultOpener() == "/usr/bin/open"


def test_editor_not_found_says_so( tmp_path, monkeypatch ):
    (s, screen) = _spy(tmp_path, monkeypatch, "")
    s.VISUAL = ""
    s.EDITOR = str(tmp_path / "no-such-editor")
    s.openEditor([direntry("notes.txt", False)])
    assert screen.msgs == ["Cannot run %s: not found (set $VISUAL or $EDITOR)"
            % s.EDITOR]


def test_no_editor_says_so( tmp_path, monkeypatch ):
    (s, screen) = _spy(tmp_path, monkeypatch, "")
    s.VISUAL = s.EDITOR = ""
    s.openEditor([direntry("notes.txt", False)])
    assert screen.msgs == ["Can't edit notes.txt"]


def test_editor_failure_says_status( tmp_path, monkeypatch ):
    (s, screen) = _spy(tmp_path, monkeypatch, "")
    s.VISUAL = "/usr/bin/false"
    s.openEditor([direntry("notes.txt", False)])
    assert screen.msgs == ["false exited with status 1"]


def test_editor_success_is_quiet( tmp_path, monkeypatch ):
    (s, screen) = _spy(tmp_path, monkeypatch, "")
    s.VISUAL = "/usr/bin/true"
    s.openEditor([direntry("notes.txt", False)])
    assert screen.msgs == []


def test_linux_editor_defaults( monkeypatch ):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(spymod.shutil, "which",
            lambda name: "/usr/bin/vi" if name == "vi" else None)
    assert spymod._defaultVisual() == ""
    assert spymod._defaultEditor() == "/usr/bin/vi"


def test_no_opener_without_a_desktop( monkeypatch ):
    # Over ssh xdg-open can't reach a desktop, so don't use it.
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.setattr(spymod.shutil, "which", lambda name: "/usr/bin/" + name)
    assert spymod._defaultOpener() == ""
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    assert spymod._defaultOpener() == "/usr/bin/xdg-open"


class _Entry( direntry ):
    def __init__( self, text, kind ):
        super().__init__(text, False)
        self.kind = kind

    def classify( self ):
        return self.kind


def test_enter_on_undisplayable_file_says_cant_edit( tmp_path, monkeypatch ):
    (s, screen) = _spy(tmp_path, monkeypatch, "")
    s.edit(_Entry("song.mp3", "application"))
    assert screen.msgs == ["Can't edit song.mp3"]
    s.display([_Entry("song.mp3", "application")])
    assert screen.msgs[-1] == "Can't display song.mp3"


def test_unknown_type_says_cant_display( tmp_path, monkeypatch ):
    (s, screen) = _spy(tmp_path, monkeypatch, "/usr/bin/true")
    s.display([_Entry("a.out", "unknown")])
    assert screen.msgs == ["Can't display a.out"]
