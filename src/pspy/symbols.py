# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

"""The symbols pspy draws on screen: Unicode where the terminal can show
it, plain ASCII otherwise. Chosen once at startup with use(), from the
[display] symbols setting in the config ("auto", "unicode" or "ascii").

Every symbol in the directory listing must be one column wide, since
column layout measures names with len(). Characters Unicode marks as
"ambiguous" width (drawn two columns wide by some CJK terminal setups)
are only used where an extra column does no harm.

Read symbols through the module (symbols.S.dir), not with
"from .symbols import S", so a later use() call takes effect.
"""

import codecs, locale
from types import SimpleNamespace

UNICODE = SimpleNamespace(
    dir      = "►",        # ►  before a directory name
    pick     = "✱",        # ✱  before a picked name
    head     = "▌ ",       # ▌  start of the top line
    ellipsis = "…",        # …  start of a path cut on the left
    more     = "…",        # …  end of a name cut on the right
    enter    = "→",        # →  shown while entering a directory
    prevpage = "◂",        # ◂  earlier pages exist
    nextpage = "▸",        # ▸  later pages exist
    empty    = "∅ empty",  # ∅
    rule     = "─",        # ─  separator line above a shell command's output
)

ASCII = SimpleNamespace(
    dir      = "*",
    pick     = "+",
    head     = "= ",
    ellipsis = "...",
    more     = ">",
    enter    = ">",
    prevpage = "<",
    nextpage = ">",
    empty    = "<Empty>",
    rule     = "-",
)

S = ASCII


def unicode_ok():
    """True if the locale's encoding is UTF-8, i.e. the terminal is
    expected to show Unicode."""
    try:
        return codecs.lookup(locale.getpreferredencoding(False)).name == "utf-8"
    except LookupError:
        return False


def use( mode="auto" ):
    """Pick the symbol set for mode ("auto", "unicode" or "ascii")."""
    global S
    if mode == "auto":
        mode = "unicode" if unicode_ok() else "ascii"
    S = UNICODE if mode == "unicode" else ASCII
    return S


def clip( text, width ):
    """text cut to at most width columns, ending in S.more if cut."""
    if len(text) <= width:
        return text
    if width <= len(S.more):
        return text[:max(width, 0)]
    return text[:width - len(S.more)] + S.more


def clipleft( text, width ):
    """text cut to at most width columns from the left, starting with
    S.ellipsis if cut (for paths, where the end matters most)."""
    if len(text) <= width:
        return text
    if width <= len(S.ellipsis):
        return text[len(text) - max(width, 0):]
    return S.ellipsis + text[len(text) - (width - len(S.ellipsis)):]


def pageline( page, pages ):
    """The page indicator for page (0-based) of pages."""
    left  = S.prevpage if page > 0 else " "
    right = S.nextpage if page < pages - 1 else " "
    return "%s Page %d/%d %s" % (left, page + 1, pages, right)
