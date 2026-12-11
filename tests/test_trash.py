# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

"""Removing a symlink trashes the link itself, never what it points to,
whether it points to a file, a directory or nothing."""

import io, os, sys

import pytest

from pspy import spy as spymod
from pspy.directory import direntry


@pytest.fixture
def s( tmp_path, monkeypatch ):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(spymod.time, "sleep", lambda s: None)
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    s = spymod.spy()
    s._spy__makeTrashDir()
    return s


def _trash():
    return spymod._trashDir()


@pytest.mark.parametrize("kind", ["dir", "file", "dangling"])
def test_trash_symlink( s, tmp_path, kind ):
    real = tmp_path / "real"
    if kind == "dir":
        real.mkdir()
        (real / "keep").write_text("x")
    elif kind == "file":
        real.write_text("x")
    os.symlink(real, "link")

    assert s.trashEntry(direntry("link", kind == "dir")) is True

    assert not os.path.lexists("link")
    trashed = os.path.join(_trash(), "link")
    assert os.path.islink(trashed)
    assert os.readlink(trashed) == str(real)
    if kind == "dir":
        assert (real / "keep").read_text() == "x"
    elif kind == "file":
        assert real.read_text() == "x"


def test_trash_symlink_replaces_earlier_one( s, tmp_path ):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    os.symlink(tmp_path / "a", "link")
    s.trashEntry(direntry("link", True))
    os.symlink(tmp_path / "b", "link")
    s.trashEntry(direntry("link", True))
    assert os.readlink(os.path.join(_trash(), "link")) == str(tmp_path / "b")
    assert os.listdir(tmp_path / "a") == []


def test_empty_trash_removes_links_only( s, tmp_path, monkeypatch, capsys ):
    real = tmp_path / "real"
    real.mkdir()
    (real / "keep").write_text("x")
    os.symlink(real, os.path.join(_trash(), "dirlink"))
    os.symlink(tmp_path / "gone", os.path.join(_trash(), "dangling"))
    monkeypatch.setattr(sys, "stdin", io.StringIO("y\n"))

    assert s.emptyTrash() is True
    assert os.listdir(_trash()) == []
    assert (real / "keep").read_text() == "x"
    assert "dirlink@" in capsys.readouterr().out
