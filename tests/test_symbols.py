# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

import unicodedata
import pytest

from pspy import symbols
from pspy.directory import direntry


@pytest.fixture(params=["unicode", "ascii"])
def mode(request):
    symbols.use(request.param)
    yield request.param
    symbols.use("ascii")


def test_use_picks_set():
    assert symbols.use("unicode") is symbols.UNICODE
    assert symbols.use("ascii") is symbols.ASCII


def test_auto_follows_locale(monkeypatch):
    monkeypatch.setattr(symbols.locale, "getpreferredencoding", lambda _: "UTF-8")
    assert symbols.use("auto") is symbols.UNICODE
    monkeypatch.setattr(symbols.locale, "getpreferredencoding", lambda _: "US-ASCII")
    assert symbols.use("auto") is symbols.ASCII
    monkeypatch.setattr(symbols.locale, "getpreferredencoding", lambda _: "bogus")
    assert symbols.use("auto") is symbols.ASCII


def test_sets_have_same_names():
    assert vars(symbols.UNICODE).keys() == vars(symbols.ASCII).keys()


def test_listing_markers_are_one_column():
    # Column layout uses len(), so these must never be drawn wide.
    for name in ("dir", "pick"):
        for s in (symbols.UNICODE, symbols.ASCII):
            c = getattr(s, name)
            assert len(c) == 1
            assert unicodedata.east_asian_width(c) in ("N", "Na")


def test_ascii_set_is_ascii():
    for value in vars(symbols.ASCII).values():
        assert value.isascii()


def test_direntry_prefix(mode):
    S = symbols.S
    assert direntry("src", True).prefix() == S.dir + " "
    assert direntry("a.c", False, pick=True).prefix() == " " + S.pick
    e = direntry("src", True)
    e.toggle()
    assert e.picked() is True
    assert str(e) == S.dir + S.pick + "src"
    e.toggle()
    assert e.picked() is False


def test_direntry_follows_later_use():
    e = direntry("src", True)
    symbols.use("ascii")
    assert e.flag() == "*"
    symbols.use("unicode")
    assert e.flag() == symbols.UNICODE.dir
    symbols.use("ascii")


def test_clip(mode):
    more = symbols.S.more
    assert symbols.clip("short", 10) == "short"
    assert symbols.clip("exactly10!", 10) == "exactly10!"
    cut = symbols.clip("a_rather_long_name", 10)
    assert len(cut) == 10 and cut.endswith(more)
    assert symbols.clip("abc", 0) == ""


def test_clipleft(mode):
    e = symbols.S.ellipsis
    path = "/Users/someone/src/project"
    assert symbols.clipleft(path, 100) == path
    cut = symbols.clipleft(path, 12)
    assert len(cut) == 12
    assert cut.startswith(e) and path.endswith(cut[len(e):])
    assert symbols.clipleft(path, 0) == ""


def test_pageline(mode):
    S = symbols.S
    assert symbols.pageline(0, 3) == "  Page 1/3 " + S.nextpage
    assert symbols.pageline(1, 3) == S.prevpage + " Page 2/3 " + S.nextpage
    assert symbols.pageline(2, 3) == S.prevpage + " Page 3/3  "
