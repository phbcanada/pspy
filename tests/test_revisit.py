# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

"""Picks in a directory must survive leaving it and coming back, however
pspy got there: Enter and ".." as well as a jump from the history."""

import os

from pspy import spy as spymod


def _spy( tmp_path, monkeypatch ):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(spymod.time, "sleep", lambda s: None)
    return spymod.spy()


def test_picks_survive_enter_and_up( tmp_path, monkeypatch ):
    top = tmp_path / "top"
    (top / "sub").mkdir(parents=True)
    (top / "a").write_text("")
    (top / "b").write_text("")
    s = _spy(tmp_path, monkeypatch)

    parent = s.getDirectory(str(top))
    [x for x in parent if x.name() == "a"][0].pick(True)

    s.getDirectory(str(top / "sub"))        # Enter sub
    again = s.getDirectory(str(top / "sub" / ".."))   # and back up

    assert again is parent
    assert [x.name() for x in again.getPicked()] == ["a"]


def test_visited_cache_is_bounded( tmp_path, monkeypatch ):
    s = _spy(tmp_path, monkeypatch)
    first = s.getDirectory(str(tmp_path))
    for i in range(spymod._maxVisitedDirs):
        s.getDirectory(str(tmp_path / str(i)))
    assert s.getDirectory(str(tmp_path)) is not first
