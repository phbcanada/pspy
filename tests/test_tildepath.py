# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

"""The top bar shows the home directory as ~."""

from pspy.screen import tildepath


def test_home_itself():
    assert tildepath("/home/pi", "/home/pi") == "~"


def test_under_home():
    assert tildepath("/home/pi/music/a b", "/home/pi") == "~/music/a b"


def test_trailing_slash_on_home():
    assert tildepath("/home/pi/music", "/home/pi/") == "~/music"


def test_name_that_only_starts_like_home():
    assert tildepath("/home/pip/x", "/home/pi") == "/home/pip/x"


def test_outside_home():
    assert tildepath("/usr/local", "/home/pi") == "/usr/local"


def test_root_home_is_left_alone():
    assert tildepath("/etc", "/") == "/etc"
