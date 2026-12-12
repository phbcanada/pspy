# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

"""Settings: built-in key bindings plus overrides from the user's
config.toml (see paths.py for where it lives), and display options.

This module does no curses screen work, so it can be loaded (and tested)
before the screen starts. config.default.toml, shipped with the package,
documents the file format; `pspy --init-config` copies it for editing.
"""

import curses, os, tomllib
from dataclasses import dataclass, field
from importlib import resources

from . import paths

# [display] symbols: Unicode symbols on screen ("unicode"), plain ASCII
# ("ascii"), or Unicode when the locale is UTF-8 ("auto").
SYMBOL_MODES = ("auto", "unicode", "ascii")


# Action names usable in [keys], mapped to the spy method that does the
# work. Names follow the original C spy where it had the same command.
ACTIONS = {
    # Moving around
    "left"          : "moveLeft",
    "right"         : "moveRight",
    "up"            : "moveUp",
    "down"          : "moveDown",
    "pageup"        : "pageUp",
    "pagedown"      : "pageDown",
    "first"         : "first",
    "last"          : "last",
    "redraw"        : "redraw",

    # Directories and files
    "display"       : "display",        # show file, or enter directory
    "enter"         : "edit",           # edit file, or enter directory
    "climb"         : "jumpUp",         # parent directory
    "climbreal"     : "jumpUpReal",     # parent of the real directory, past symlinks
    "home"          : "goHome",
    "jump"          : "jumpInput",
    "search"        : "findInput",
    "next"          : "findRepeat",
    "hidden"        : "toggleHidden",   # hide or show names starting with "."
    "layout"        : "toggleLayout",   # rows with directories above files, or columns
    "prev"          : "findReverse",

    # Picking
    "pick"          : "pick",
    "patternpick"   : "pickPattern",
    "unpick"        : "pickAll",        # unpick all, or pick all if none picked
    "picksection"   : "pickSection",    # pick all dirs or all files (unpick if any are)

    # File operations
    "copy"          : "copy",
    "move"          : "move",
    "remove"        : "remove",
    "take"          : "take",
    "drop"          : "drop",
    "inventory"     : "inventory",
    "untake"        : "empty",          # discard the taken files

    # Shell
    "shell"         : "shellInput",     # prompt for a command
    "history"       : "shellChoose",    # choose from command history
    "repeat"        : "shellRepeat",    # rerun the last command

    "quit"          : "quit",
}

# Actions whose key also works straight from a "[Hit any key to continue]"
# pause, instead of only dismissing it.
AFTER_PAUSE_ACTIONS = { "shell", "history", "repeat", "search", "next", "jump" }


DEFAULT_KEYS = {
    "c"         : "copy",
    "d"         : "display",
    "^m"        : "enter",
    "^j"        : "enter",
    "h"         : "left",
    "H"         : "home",
    "A"         : "hidden",
    "C"         : "layout",
    "j"         : "down",
    "J"         : "jump",
    "k"         : "up",
    "l"         : "right",
    "m"         : "move",
    "p"         : "pick",
    "P"         : "patternpick",
    "Q"         : "quit",
    "R"         : "remove",
    "u"         : "climb",
    "U"         : "climbreal",
    "x"         : "unpick",
    "X"         : "picksection",
    "!"         : "shell",
    "?"         : "history",
    "."         : "repeat",
    "/"         : "search",
    "n"         : "next",
    "N"         : "prev",
    "i"         : "inventory",
    "^t"        : "take",
    "^d"        : "drop",
    "^e"        : "untake",
    "^f"        : "pagedown",
    "^b"        : "pageup",
    "^l"        : "redraw",
    "<left>"    : "left",
    "<right>"   : "right",
    "<up>"      : "up",
    "<down>"    : "down",
    "<home>"    : "first",
    "<end>"     : "last",
    "<pgdn>"    : "pagedown",
    "<pgup>"    : "pageup",
}


@dataclass
class ShellBinding:
    run: str                    # shell command; % expands to the picked files
    prompt: str = None          # if set, ask for input and pass it as $INPUT
    label: str = None           # description (for a future help listing)
    after_pause: bool = False   # key also works from "[Hit any key]"


DEFAULT_SHELL = {
    "L" : ShellBinding("ls -lstd %"),
    "b" : ShellBinding("cd $B; make", after_pause=True),
    "B" : ShellBinding("cd $B; $PAGER LOG_$VARIANT", after_pause=True),
    "e" : ShellBinding("%"),
    "E" : ShellBinding("chmod +x %"),
    "T" : ShellBinding("touch %"),
    "f" : ShellBinding("file --mime %"),
}


_NAMED_KEYS = {
    "left"  : curses.KEY_LEFT,
    "right" : curses.KEY_RIGHT,
    "up"    : curses.KEY_UP,
    "down"  : curses.KEY_DOWN,
    "home"  : curses.KEY_HOME,
    "end"   : curses.KEY_END,
    "pgup"  : curses.KEY_PPAGE,
    "pgdn"  : curses.KEY_NPAGE,
    "del"   : curses.KEY_DC,
    "ins"   : curses.KEY_IC,
    "tab"   : "\t",
    "esc"   : "\x1b",
    "space" : " ",
}
_NAMED_KEYS.update( { f"f{n}": curses.KEY_F0 + n for n in range(1, 13) } )


def parse_key( text ):
    """Turn key notation into what getch() delivers: a one-character string
    for ordinary and control keys, or a curses.KEY_* int for special keys.

        "x"      the character x
        "^x"     Ctrl-x (case-insensitive; "^[" is Escape, "^m" is Return)
        "<up>"   a named key: left right up down home end pgup pgdn
                 del ins tab esc space f1..f12

    Raises ValueError for anything else.
    """
    if not isinstance(text, str):
        raise ValueError(f"key must be a string, not {text!r}")

    if len(text) == 1:
        return text

    if len(text) == 2 and text[0] == "^":
        code = ord(text[1].upper())
        if 0x3F <= code <= 0x5F:            # ^? and ^@ .. ^_
            return chr(code ^ 0x40)

    if len(text) > 2 and text[0] == "<" and text[-1] == ">":
        named = _NAMED_KEYS.get(text[1:-1].lower())
        if named is not None:
            return named

    raise ValueError(f"unknown key {text!r}")


def key_name( key ):
    """The config notation for a key as getch() delivers it, the reverse of
    parse_key(): "x", "^t", "<up>". Keys the notation has no name for fall
    back to curses' own name, or the key code."""
    if isinstance(key, str) and len(key) == 1:
        code = ord(key)
        if key == " ":
            return "<space>"
        if code == 0x1B:
            return "<esc>"
        if key == "\t":
            return "<tab>"
        if code < 0x20 or code == 0x7F:
            return "^" + chr(code ^ 0x40).lower()
        return key

    if isinstance(key, int):
        for name, value in _NAMED_KEYS.items():
            if value == key:
                return f"<{name}>"
        if 0 <= key < 0x80:
            return key_name(chr(key))
        try:
            return curses.keyname(key).decode("ascii", "replace")
        except (ValueError, curses.error):
            return f"key code {key}"

    return repr(key)


def default_bindings():
    """The built-in bindings, already parsed: (keys, shell)."""
    keys  = { parse_key(k): a for k, a in DEFAULT_KEYS.items() }
    shell = { parse_key(k): b for k, b in DEFAULT_SHELL.items() }
    return keys, shell


@dataclass
class Config:
    keys: dict = field(default_factory=dict)     # parsed key -> action name
    shell: dict = field(default_factory=dict)    # parsed key -> ShellBinding
    unbind: set = field(default_factory=set)     # parsed keys bound to ""
    symbols: str = "auto"                       # [display] symbols
    problems: list = field(default_factory=list)
    path: str = None                            # file it came from


def load( path=None ):
    """Read the config file. A missing file is not an error. Problems are
    collected in Config.problems; bad entries are skipped so the defaults
    for those keys stay in effect."""
    path = os.path.expanduser(path or paths.config_path())
    config = Config(path=path)

    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except FileNotFoundError:
        return config
    except (OSError, tomllib.TOMLDecodeError) as e:
        config.problems.append(str(e))
        return config

    return parse(data, config)


def parse( data, config=None ):
    """Validate already-decoded TOML data into a Config."""
    config = config or Config()

    def problem( msg ):
        config.problems.append(msg)

    for section in data:
        if section not in ("keys", "shell", "display"):
            problem(f"unknown section [{section}] ignored")

    def table( name ):
        value = data.get(name, {})
        if not isinstance(value, dict):
            problem(f"[{name}] must be a table")
            return {}
        return value

    for name, value in table("display").items():
        if name == "symbols":
            if value in SYMBOL_MODES:
                config.symbols = value
            else:
                problem(f"[display] symbols must be one of {', '.join(SYMBOL_MODES)}")
        else:
            problem(f"[display] unknown setting {name!r} ignored")

    for text, action in table("keys").items():
        try:
            key = parse_key(text)
        except ValueError as e:
            problem(f"[keys] {e}")
            continue
        if action == "":
            config.unbind.add(key)
        elif action in ACTIONS:
            config.keys[key] = action
        else:
            problem(f"[keys] {text!r}: unknown action {action!r}")

    for text, value in table("shell").items():
        try:
            key = parse_key(text)
        except ValueError as e:
            problem(f"[shell] {e}")
            continue
        if key in config.keys:
            problem(f"[shell] {text!r} is also bound in [keys]; using [keys]")
            continue

        if value == "":
            config.unbind.add(key)
            continue
        if isinstance(value, str):
            config.shell[key] = ShellBinding(value)
            continue
        if not isinstance(value, dict):
            problem(f"[shell] {text!r}: expected a command string or a table")
            continue

        unknown = set(value) - { "run", "prompt", "label", "after_pause" }
        if unknown:
            problem(f"[shell] {text!r}: unknown field(s) {', '.join(sorted(unknown))} ignored")
        run = value.get("run")
        if not isinstance(run, str) or not run:
            problem(f"[shell] {text!r}: needs a 'run' command")
            continue
        binding = ShellBinding(run)
        for name, kind in (("prompt", str), ("label", str), ("after_pause", bool)):
            if name in value:
                if isinstance(value[name], kind):
                    setattr(binding, name, value[name])
                else:
                    problem(f"[shell] {text!r}: '{name}' must be a {kind.__name__}")
        config.shell[key] = binding

    return config


def merged( config ):
    """Defaults with the config applied: (keys, shell), each a dict from
    parsed key to action name / ShellBinding. A key bound in the config
    replaces any default for that key, whichever table the default was in."""
    keys, shell = default_bindings()
    for key in set(config.keys) | set(config.shell) | config.unbind:
        keys.pop(key, None)
        shell.pop(key, None)
    keys.update(config.keys)
    shell.update(config.shell)
    return keys, shell


def default_text():
    """The text of the config.default.toml shipped with pspy."""
    return resources.files(__package__).joinpath("config.default.toml").read_text()


def init_config( path=None ):
    """Write config.default.toml to path (default: where pspy looks for
    its config), never replacing an existing file. Returns (path, wrote)."""
    path = os.path.expanduser(path or paths.config_path())
    if os.path.exists(path):
        return (path, False)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "x") as f:
        f.write(default_text())
    return (path, True)
