# pspy

A full-screen file browser and command launcher for the terminal, built on
curses. You move through directories with vi keys, pick files, and run
shell commands on them, with `%` standing for the picked files.

- vi-style movement (`h j k l`, `^f`/`^b`), searching (`/`, `n`, `N`) and
  jumping to any directory (`J`)
- pick files (`p`, by pattern with `P`, or all the files or all the
  directories with `X`), then copy, move, remove, or run a command on them
- a `!` prompt for shell commands, with vi-style line editing, history
  (`?` lists it) and Tab filename completion. Output appears under the
  listing when it fits on the screen; pipe long output through a pager
  (`| less`), as the screen has no scrollback
- "take" and "drop" to carry files from one directory to another
- `A` hides or shows dot files (names starting with `.`), and `C`
  switches between one set of columns and a layout with the directories
  in a section above the files, each with its own column width;
  pspy remembers both
- every key can be rebound in a TOML config file, including keys that
  run your own shell commands

## History

pspy is a Python rewrite of a C program I wrote in the early 1980s. Over
the years that program went by several names: `vsh` (visual shell), `spy`,
and `hi` (HCR Interface).

## Install

pspy needs Python 3.11 or later. It's written for macOS. Other Unix
systems should mostly work, but opening a file in its default application
uses `/usr/bin/open` on macOS and, elsewhere, `xdg-open` when pspy runs in
a desktop session (`$DISPLAY` or `$WAYLAND_DISPLAY` set; not over ssh),
unless you set `$LAUNCHER`. On macOS Enter opens a text file in its desktop app; elsewhere
it uses `$VISUAL` or `$EDITOR` (by default the first of vim, vi or nano).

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

pspy keeps its command and jump history, settings (whether dot files are
hidden, and the layout), taken files and trash in
`~/.local/state/pspy` (or `$XDG_STATE_HOME/pspy`).

## Working on pspy

```bash
make run        # run from the source tree
make test       # run the tests
make install    # editable install with pipx, so source changes apply at once
```

## License

MIT. See [LICENSE](LICENSE).
