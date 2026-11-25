# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

"""pspy: a curses file browser and command launcher."""

import argparse, sys


def main( argv=None ):
    parser = argparse.ArgumentParser(
        prog="pspy", description="A curses file browser and command launcher.")
    parser.add_argument("--init-config", action="store_true",
        help="write a starter config.toml listing every key binding, "
             "if you don't have one, and exit")
    parser.add_argument("--version", action="store_true",
        help="show the version and exit")
    args = parser.parse_args(argv)

    if args.version:
        from importlib.metadata import version, PackageNotFoundError
        try:
            print("pspy", version("pspy"))
        except PackageNotFoundError:
            print("pspy (not installed; running from source)")
        return

    if args.init_config:
        from .config import init_config
        (path, wrote) = init_config()
        if wrote:
            print(f"Wrote {path}")
        else:
            print(f"Keeping your existing {path}")
        return

    from .spy import bootstrap
    bootstrap()


# Old name for main(), kept for anything that still calls it.
startup = main

__all__ = ["main", "startup"]
