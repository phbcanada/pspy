"""pspy: a curses file browser and command launcher."""


def main():
    from .spy import bootstrap
    bootstrap()


# Old name for main(), kept for anything that still calls it.
startup = main

__all__ = ["main", "startup"]
