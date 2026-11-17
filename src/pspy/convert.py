"""Convert an original spy ~/.spyrc into pspy's config.toml format.

    mkdir -p ~/.config/pspy
    python -m pspy.convert [~/.spyrc] > ~/.config/pspy/config.toml

Prints to stdout and writes no files, so the result can be reviewed
first. `set` lines are skipped. Bindings with no pspy equivalent are
listed as comments at the end.
"""

import json, os, re, sys, tomllib

from . import config as pspyconfig

# spy commands that pspy does as a shell command instead.
_AS_SHELL = {
    "longlist"  : "ls -lstd %",
    "file"      : "file %",
    "date"      : "date",
    "who"       : "who -u",
}

# spy "unix" bindings whose command is one of these are really built-ins.
_UNIX_BUILTINS = {
    ""  : "shell",      # prompt for a command
    "!" : "repeat",     # repeat the last command
    "?" : "history",    # choose from history
}

_FN_KEYS = {
    "LEFT": "left", "RIGHT": "right", "UP": "up", "DOWN": "down",
    "HOME": "home", "END": "end", "NPAGE": "pgdn", "PPAGE": "pgup",
    "DCHAR": "del", "ICHAR": "ins",
}
_FN_KEYS.update( { str(n): f"f{n}" for n in range(1, 13) } )


def convert_key( text ):
    """spy key notation -> pspy key notation, or None if unsupported."""
    if len(text) == 1:
        return text
    if len(text) == 2 and text[0] == "^":
        return "^" + (text[1].lower() if text[1].isalpha() else text[1])
    if text.startswith("FN") and text[2:] in _FN_KEYS:
        return f"<{_FN_KEYS[text[2:]]}>"
    return None


def _extract( rest, word ):
    """Remove word(...) from rest, allowing nested parentheses.
    Returns (text inside, rest without it) or (None, rest)."""
    start = rest.find(word + "(")
    if start < 0:
        return None, rest
    depth = 0
    for i in range(start + len(word), len(rest)):
        if rest[i] == "(":
            depth += 1
        elif rest[i] == ")":
            depth -= 1
            if depth == 0:
                return rest[start + len(word) + 1 : i], rest[:start] + rest[i+1:]
    return None, rest        # unbalanced: leave it alone


def convert( text ):
    """Convert .spyrc text. Returns (keys, shell, skipped), where keys maps
    pspy key -> action, shell maps pspy key -> dict(run, label), and
    skipped is a list of (line, reason). Later bindings of a key replace
    earlier ones, as in spy."""
    keys, shell, skipped = {}, {}, []

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.split()[0] == "set":
            continue

        m = re.match(r"map\s+(\S+)\s+(\S+)\s*(.*)$", stripped)
        if not m:
            skipped.append((stripped, "not understood"))
            continue
        spykey, action, rest = m.groups()

        key = convert_key(spykey)
        if key is None:
            skipped.append((stripped, f"no pspy key for {spykey}"))
            continue

        label, rest = _extract(rest, "english")
        _, rest = _extract(rest, "menu")
        command = rest.strip()

        keys.pop(key, None)
        shell.pop(key, None)

        if action == "unix":
            if command in _UNIX_BUILTINS:
                keys[key] = _UNIX_BUILTINS[command]
            else:
                shell[key] = { "run": command, "label": label }
        elif action in pspyconfig.ACTIONS:
            keys[key] = action
        elif action in _AS_SHELL:
            shell[key] = { "run": _AS_SHELL[action], "label": label }
        else:
            skipped.append((stripped, f"no pspy equivalent for '{action}'"))

    return keys, shell, skipped


def _q( s ):
    # A JSON string is also a valid TOML basic string.
    return json.dumps(s, ensure_ascii=False)


def to_toml( keys, shell, skipped, source ):
    width = max( [len(_q(k)) for k in list(keys) + list(shell)] + [0] )
    out = [
        f"# pspy config converted from {source}",
        "# `pspy --init-config` writes a file showing the format.",
        "",
        "[keys]",
    ]
    for key, action in keys.items():
        out.append(f"{_q(key):{width}} = {_q(action)}")

    out += [ "", "[shell]" ]
    for key, b in shell.items():
        if "$<" in b["run"]:
            out.append("# Uses csh's $< to read input, which only works if $SHELL is csh/tcsh.")
            out.append('# Consider: { run = "... \\"$INPUT\\" ...", prompt = "..." }')
        if b["label"]:
            out.append(f'{_q(key):{width}} = {{ run = {_q(b["run"])}, label = {_q(b["label"])} }}')
        else:
            out.append(f"{_q(key):{width}} = {_q(b['run'])}")

    if skipped:
        out += [ "", "# Not converted:" ]
        for line, reason in skipped:
            out.append(f"#   {line}    ({reason})")

    return "\n".join(out) + "\n"


def main( argv=None ):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) > 1 or (argv and argv[0] in ("-h", "--help")):
        print(__doc__.strip(), file=sys.stderr)
        return 2

    path = os.path.expanduser(argv[0] if argv else "~/.spyrc")
    try:
        with open(path) as f:
            text = f.read()
    except OSError as e:
        print(f"pspy.convert: {e}", file=sys.stderr)
        return 1

    result = to_toml(*convert(text), source=path)

    # Check the output loads cleanly before handing it over.
    problems = pspyconfig.parse(tomllib.loads(result)).problems
    for problem in problems:
        print(f"pspy.convert: warning: {problem}", file=sys.stderr)

    sys.stdout.write(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
