# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

import ast, curses, pathlib
import pytest

from pspy import config
from pspy.config import ShellBinding, parse_key

SRC = pathlib.Path(__file__).parent.parent / "src" / "pspy"


# --- Key notation ------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("x",       "x"),
    ("%",       "%"),
    ("^",       "^"),           # the caret key itself
    ("^t",      "\x14"),
    ("^T",      "\x14"),
    ("^[",      "\x1b"),
    ("^m",      "\r"),
    ("^?",      "\x7f"),
    ("^@",      "\x00"),
    ("<up>",    curses.KEY_UP),
    ("<PgDn>",  curses.KEY_NPAGE),
    ("<f5>",    curses.KEY_F0 + 5),
    ("<esc>",   "\x1b"),
    ("<space>", " "),
])
def test_parse_key(text, expected):
    assert parse_key(text) == expected


@pytest.mark.parametrize("text", ["", "xy", "^1", "<bogus>", "<>", 5, None])
def test_parse_key_rejects(text):
    with pytest.raises(ValueError):
        parse_key(text)


# --- Built-in defaults -------------------------------------------------

def spy_methods():
    # spy.py can't be imported without a terminal, so read its methods
    # from the source instead.
    tree = ast.parse((SRC / "spy.py").read_text())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "spy")
    return { n.name for n in cls.body if isinstance(n, ast.FunctionDef) }


def test_every_action_names_a_spy_method():
    missing = set(config.ACTIONS.values()) - spy_methods()
    assert not missing


def test_defaults_are_valid():
    assert set(config.DEFAULT_KEYS.values()) <= set(config.ACTIONS)
    assert config.AFTER_PAUSE_ACTIONS <= set(config.ACTIONS)
    keys, shell = config.default_bindings()
    assert len(keys) == len(config.DEFAULT_KEYS)
    assert not set(keys) & set(shell)


# --- Loading -----------------------------------------------------------

def write(tmp_path, text):
    path = tmp_path / "config.toml"
    path.write_text(text)
    return str(path)


def test_missing_file_is_not_an_error(tmp_path):
    c = config.load(str(tmp_path / "nope.toml"))
    assert c.problems == []
    assert config.merged(c) == config.default_bindings()


def test_load_valid(tmp_path):
    c = config.load(write(tmp_path, """
        [keys]
        "z"  = "climb"
        "c"  = ""

        [shell]
        "t"  = "tail -f %"
        "M"  = { run = 'mkdir "$INPUT"', prompt = "Name: ", label = "Make dir", after_pause = true }
    """))
    assert c.problems == []
    assert c.keys == { "z": "climb" }
    assert c.unbind == { "c" }
    assert c.shell["t"] == ShellBinding("tail -f %")
    assert c.shell["M"] == ShellBinding('mkdir "$INPUT"', "Name: ", "Make dir", True)


def test_bad_entries_are_reported_and_skipped(tmp_path):
    c = config.load(write(tmp_path, """
        [keys]
        "z"      = "frobnicate"
        "<nope>" = "quit"
        "g"      = "climb"

        [shell]
        "g" = "echo duplicate"
        "w" = { prompt = "no run" }
        "y" = { run = "ok", colour = "red", after_pause = "yes" }
        "v" = 42

        [extra]
    """))
    assert c.keys == { "g": "climb" }
    assert c.shell == { "y": ShellBinding("ok") }
    text = "\n".join(c.problems)
    for fragment in ["unknown action 'frobnicate'", "unknown key '<nope>'",
                     "'g' is also bound in [keys]", "'w': needs a 'run'",
                     "unknown field(s) colour", "'after_pause' must be a bool",
                     "'v': expected", "unknown section [extra]"]:
        assert fragment in text
    assert len(c.problems) == 8


def test_toml_syntax_error(tmp_path):
    c = config.load(write(tmp_path, "[keys\n"))
    assert len(c.problems) == 1
    assert c.keys == {} and c.shell == {}


# --- Merging with defaults --------------------------------------------

def test_config_replaces_default_in_other_table():
    c = config.parse({ "keys": { "e": "copy" }, "shell": { "x": "echo x" } })
    keys, shell = config.merged(c)
    assert keys["e"] == "copy" and "e" not in shell        # was a shell default
    assert shell["x"].run == "echo x" and "x" not in keys  # was a key default


def test_unbind_removes_default():
    keys, shell = config.merged(config.parse({ "keys": { "c": "", "L": "" } }))
    assert "c" not in keys and "L" not in shell


# --- The shipped config.default.toml -----------------------------------

def test_default_file_matches_builtin_defaults():
    # pspy --init-config copies this file for the user to edit, so it must
    # say exactly what pspy does with no config file at all.
    c = config.load(str(SRC / "config.default.toml"))
    assert c.problems == []
    assert c.unbind == set()
    assert (c.keys, c.shell) == config.default_bindings()


# --- [display] ----------------------------------------------------------

def test_display_symbols_default():
    assert config.parse({}).symbols == "auto"


@pytest.mark.parametrize("mode", ["auto", "unicode", "ascii"])
def test_display_symbols_valid(mode):
    c = config.parse({"display": {"symbols": mode}})
    assert c.symbols == mode
    assert c.problems == []


@pytest.mark.parametrize("value", ["fancy", "", True, 1])
def test_display_symbols_invalid(value):
    c = config.parse({"display": {"symbols": value}})
    assert c.symbols == "auto"
    assert len(c.problems) == 1


def test_display_unknown_setting():
    c = config.parse({"display": {"colour": "yes"}})
    assert len(c.problems) == 1


@pytest.mark.parametrize("key, expected", [
    ("x",                   "x"),
    ("\x07",                "^g"),
    ("\x7f",                "^?"),
    ("\x1b",                "<esc>"),
    (" ",                   "<space>"),
    ("\t",                  "<tab>"),
    (curses.KEY_UP,         "<up>"),
    (curses.KEY_F0 + 5,     "<f5>"),
    (ord("z"),              "z"),
])
def test_key_name(key, expected):
    assert config.key_name(key) == expected


@pytest.mark.parametrize("text", ["x", "^g", "^t", "<up>", "<pgdn>", "<f12>", "<esc>"])
def test_key_name_round_trips(text):
    assert config.key_name(parse_key(text)) == text
