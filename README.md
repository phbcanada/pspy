# pspy

A full-screen file browser and command launcher for the terminal, built on
curses. It's a Python descendant of `spy`, an old C program. You move
through directories with vi keys, pick files, and run shell commands on
them, with `%` standing for the picked files.

- vi-style movement (`h j k l`, `^f`/`^b`), searching (`/`, `n`, `N`) and
  jumping to any directory (`J`)
- pick files (`p`, or by pattern with `P`), then copy, move, remove, or
  run a command on them
- a `!` prompt for shell commands, with vi-style line editing, history
  (`?` lists it) and Tab filename completion
- "take" and "drop" to carry files from one directory to another
- every key can be rebound in a TOML config file, including keys that
  run your own shell commands

## Install

pspy needs Python 3.11 or later. It's written for macOS. Other Unix
systems should mostly work, but opening a file in its default application
uses `/usr/bin/open` unless you set `$LAUNCHER` (e.g. to `xdg-open`).

With [uv](https://docs.astral.sh/uv/):

```bash
uv tool install git+https://github.com/phbcanada/pspy
```

Or with [pipx](https://pipx.pypa.io/):

```bash
pipx install git+https://github.com/phbcanada/pspy
```

Either way pspy gets a virtualenv of its own, and the `pspy` command goes
in `~/.local/bin`. Upgrade with `uv tool upgrade pspy` or
`pipx upgrade pspy`.

## Configure

pspy works without a config file. To change key bindings, write a starter
file that lists every binding and explains the format:

```bash
pspy --init-config
```

That creates `~/.config/pspy/config.toml` (or `$XDG_CONFIG_HOME/pspy/`),
and never overwrites an existing one. If pspy finds a problem in the file,
it lists the problem before starting and uses the default for that key.

pspy keeps its command and jump history, taken files and trash in
`~/.local/state/pspy` (or `$XDG_STATE_HOME/pspy`).

If you have a config for the original `spy`, `python -m pspy.convert`
turns a `~/.spyrc` into pspy's format.

### Upgrading from ~/.pspy

Earlier versions kept everything in `~/.pspy`. pspy keeps using that
directory until the new locations exist. To move across:

```bash
mkdir -p ~/.config/pspy ~/.local/state
```

```bash
mv ~/.pspy/config.toml ~/.config/pspy/
```

```bash
mv ~/.pspy ~/.local/state/pspy
```

## Working on pspy

```bash
make run        # run from the source tree
make test       # run the tests
make install    # editable install with pipx, so source changes apply at once
```
