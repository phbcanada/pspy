# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

"""Spot shell commands that destroy files, so repeating one can ask first."""

import os, shlex

# Commands that delete or overwrite data whatever their arguments.
_DESTRUCTIVE = { "rm", "rmdir", "unlink", "shred", "srm", "dd", "truncate" }

# Words that run the command after them: "sudo rm ...", "xargs rm ...".
_WRAPPERS = { "sudo", "doas", "xargs", "nice", "nohup", "time", "command",
              "env", "exec", "builtin" }

_SEPARATORS = { ";", "&", "&&", "|", "||", "(", ")", "\n" }


def _commands( cmd ):
    """Split cmd into the word lists of its simple commands."""
    try:
        lexer = shlex.shlex( cmd, posix=True, punctuation_chars=";&|()" )
        lexer.whitespace_split = True
        words = list(lexer)
    except ValueError:              # Unbalanced quotes: do the best we can.
        words = cmd.replace(";", " ; ").replace("|", " | ").replace("&", " & ").split()

    current = []
    for w in words:
        if w in _SEPARATORS:
            if current:
                yield current
            current = []
        else:
            current.append(w)
    if current:
        yield current


def _command_name( words ):
    """The program a simple command runs, skipping VAR=x, sudo, xargs etc."""
    i = 0
    while i < len(words):
        w = words[i]
        if "=" in w and not w.startswith("=") and w.split("=")[0].isidentifier():
            i += 1
            continue
        name = os.path.basename(w)
        if name in _WRAPPERS:
            i += 1
            while i < len(words) and words[i].startswith("-"):
                i += 1
            continue
        return name, words[i+1:]
    return None, []


def is_destructive( cmd ):
    """True when cmd removes or overwrites files: rm, find -delete,
    git clean, mkfs and the like, anywhere in a pipeline or list."""
    if not cmd:
        return False

    for words in _commands( cmd ):
        name, args = _command_name( words )
        if name is None:
            continue
        if name in _DESTRUCTIVE or name.startswith("mkfs"):
            return True
        if name == "find" and ("-delete" in args or
                any(a in ("rm", "/bin/rm") for a in args)):
            return True
        if name == "git" and args:
            if args[0] == "clean":
                return True
            if args[0] == "reset" and "--hard" in args:
                return True
            if args[0] in ("checkout", "restore") and \
                    any(a in (".", "--", "-f", "--force") for a in args[1:]):
                return True
    return False
