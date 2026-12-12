# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

"""Where pspy keeps its files, following the XDG Base Directory spec:

    config.toml                 $XDG_CONFIG_HOME/pspy   (~/.config/pspy)
    history, settings,          $XDG_STATE_HOME/pspy    (~/.local/state/pspy)
    taken/, trash/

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


def config_path():
    return os.path.join(_xdg("XDG_CONFIG_HOME", ".config"), "pspy", "config.toml")


def state_dir():
    return os.path.join(_xdg("XDG_STATE_HOME", os.path.join(".local", "state")), "pspy")


def take_dir():
    return os.path.join(state_dir(), "taken")


def trash_dir():
    return os.path.join(state_dir(), "trash")
