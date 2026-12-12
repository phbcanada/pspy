# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

"""The "X" key picks every name in the cursor's section: all the
directories, or all the files. If any of them are picked, it unpicks
them instead."""

from pspy import config
from pspy.directory import directory


def _tree( tmp_path ):
    for d in ("src", "tests"):
        (tmp_path / d).mkdir()
    for f in ("a.txt", "b.txt", "c.txt"):
        (tmp_path / f).write_text("")
    return directory(str(tmp_path))


def _entry( d, name ):
    return [ x for x in d if x.name() == name ][0]


def _picked( d ):
    return sorted(x.name() for x in d.getPicked())


def test_on_a_file_picks_all_the_files( tmp_path ):
    d = _tree(tmp_path)
    assert d.pickSection(_entry(d, "b.txt")) == (3, True)
    assert _picked(d) == ["a.txt", "b.txt", "c.txt"]


def test_on_a_directory_picks_all_the_directories( tmp_path ):
    d = _tree(tmp_path)
    assert d.pickSection(_entry(d, "src")) == (2, True)
    assert _picked(d) == ["src", "tests"]


def test_again_unpicks_and_leaves_the_other_section( tmp_path ):
    d = _tree(tmp_path)
    _entry(d, "src").pick(True)
    assert d.pickSection(_entry(d, "a.txt")) == (3, True)
    assert d.pickSection(_entry(d, "a.txt")) == (3, False)
    assert _picked(d) == ["src"]


def test_any_picked_unpicks_them( tmp_path ):
    d = _tree(tmp_path)
    _entry(d, "a.txt").pick(True)
    _entry(d, "tests").pick(True)
    assert d.pickSection(_entry(d, "c.txt")) == (1, False)
    assert _picked(d) == ["tests"]


def test_bound_to_X():
    assert config.DEFAULT_KEYS["X"] == "picksection"
    assert config.ACTIONS["picksection"] == "pickSection"
