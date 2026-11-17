"""Where pspy keeps its files, following the XDG Base Directory spec:

    config.toml                 $XDG_CONFIG_HOME/pspy   (~/.config/pspy)
    history, taken/, trash/     $XDG_STATE_HOME/pspy    (~/.local/state/pspy)

Earlier versions kept everything in ~/.pspy. While the new location
doesn't exist yet and ~/.pspy does, pspy carries on using ~/.pspy, so an
existing setup keeps working. Moving the files across switches over.

Paths are worked out on each call, so changes to $HOME (as in the tests)
take effect.
"""

import os


def _xdg( var, default ):
    # The spec says to ignore a relative path in the variable.
    value = os.environ.get(var, "")
    if os.path.isabs(value):
        return value
    return os.path.join(os.path.expanduser("~"), default)


def legacy_dir():
    return os.path.join(os.path.expanduser("~"), ".pspy")


def config_path():
    new = os.path.join(_xdg("XDG_CONFIG_HOME", ".config"), "pspy", "config.toml")
    old = os.path.join(legacy_dir(), "config.toml")
    if not os.path.exists(new) and os.path.exists(old):
        return old
    return new


def state_dir():
    new = os.path.join(_xdg("XDG_STATE_HOME", os.path.join(".local", "state")), "pspy")
    old = legacy_dir()
    if not os.path.isdir(new) and os.path.isdir(old):
        return old
    return new


def take_dir():
    return os.path.join(state_dir(), "taken")


def trash_dir():
    return os.path.join(state_dir(), "trash")
