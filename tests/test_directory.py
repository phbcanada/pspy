# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

"""A directory object for a path that isn't a usable directory must say why,
so a failed jump can tell the user."""

from pspy.directory import directory


def test_missing_directory( tmp_path ):
    d = directory(str(tmp_path / "no-such-dir"))
    assert not d.valid()
    assert d.getError() == "No such file or directory"


def test_file_is_not_a_directory( tmp_path ):
    f = tmp_path / "afile"
    f.write_text("")
    d = directory(str(f))
    assert not d.valid()
    assert d.getError() == "Not a directory"


def test_directory_removed_after_use( tmp_path ):
    sub = tmp_path / "sub"
    sub.mkdir()
    d = directory(str(sub))
    assert d.valid()
    sub.rmdir()
    assert not d.valid()
    assert d.getError() == "No such file or directory"


def test_real_directory( tmp_path ):
    d = directory(str(tmp_path))
    assert d.valid()
    assert d.getError() == "No Error"
