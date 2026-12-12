# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

"""Going up out of a directory entered through a symlink returns to the
directory holding the link, as the shell's cd does, not to the parent of
the link's target."""

import os

from pspy import spy as spymod


class _Screen:
    content = None
    def getContent( self ):         return self.content
    def setContent( self, c ):      self.content = c
    def defermsg( self, msg ):      raise AssertionError(msg)
    def update( self ):             pass


def _spy( tmp_path, monkeypatch ):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(spymod.time, "sleep", lambda s: None)
    s = spymod.spy()
    s._spy__myScreen = _Screen()
    return s


def test_up_follows_navigation_path( tmp_path, monkeypatch ):
    (tmp_path / "real" / "target").mkdir(parents=True)
    (tmp_path / "here").mkdir()
    os.symlink(tmp_path / "real" / "target", tmp_path / "here" / "link")
    monkeypatch.chdir(tmp_path)
    s = _spy(tmp_path, monkeypatch)
    screen = s._spy__myScreen

    assert s.setDirectory(str(tmp_path / "here"))
    assert s.setDirectory("link")
    assert screen.getContent().path == str(tmp_path / "here" / "link")
    assert os.environ["PWD"] == str(tmp_path / "here" / "link")

    assert s.setDirectory("..")
    assert screen.getContent().path == str(tmp_path / "here")


def test_start_uses_logical_pwd( tmp_path, monkeypatch ):
    (tmp_path / "real").mkdir()
    os.symlink(tmp_path / "real", tmp_path / "link")
    monkeypatch.chdir(tmp_path / "link")
    monkeypatch.setenv("PWD", str(tmp_path / "link"))
    s = _spy(tmp_path, monkeypatch)

    assert s.setDirectory(".")
    assert s._spy__myScreen.getContent().path == str(tmp_path / "link")


def test_climbreal_goes_up_from_the_target( tmp_path, monkeypatch ):
    (tmp_path / "real" / "target").mkdir(parents=True)
    (tmp_path / "here").mkdir()
    os.symlink(tmp_path / "real" / "target", tmp_path / "here" / "link")
    s = _spy(tmp_path, monkeypatch)
    screen = s._spy__myScreen
    found = []
    screen.find = found.append
    screen.puthead = lambda text: None
    screen.refresh = lambda: None

    assert s.setDirectory(str(tmp_path / "here" / "link"))
    s.jumpUpReal()
    assert screen.getContent().path == os.path.realpath(tmp_path / "real")
    assert found == ["target"]
