# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

import curses
import pytest

from pspy.lineedit import (LineEditor, expand_history_ref, next_word_start,
                           prev_word_start, word_end, INSERT, COMMAND, SEARCH,
                           ACCEPT, CANCEL, LIST, REDRAW)

ESC = "\x1b"


def keys( ed, *seq ):
    """Feed keys; each argument is a string of keys or a special key.
    Returns the last non-None result."""
    result = None
    for item in seq:
        for k in ([item] if isinstance(item, int) or item.startswith("<") else item):
            r = ed.feed(k)
            if r is not None:
                result = r
    return result


def cmd( text, *seq, cursor=None, history=() ):
    """An editor in command mode on text, cursor at 0 unless given."""
    ed = LineEditor(text, history)
    ed.mode = COMMAND
    ed.cursor = 0 if cursor is None else cursor
    keys(ed, *seq)
    return ed


# --- Word motions ------------------------------------------------------

S = "cd foo/bar; ls -l"

def test_word_helpers():
    assert next_word_start(S, 0) == 3           # cd -> foo
    assert next_word_start(S, 3) == 6           # foo -> /
    assert next_word_start(S, 3, big=True) == 12  # foo/bar; -> ls
    assert prev_word_start(S, 12) == 10         # ls -> ;
    assert prev_word_start(S, 12, big=True) == 3
    assert word_end(S, 0) == 1
    assert word_end(S, 3) == 5
    assert word_end(S, 3, big=True) == 10


# --- Insert mode -------------------------------------------------------

def test_typing_and_accept():
    ed = LineEditor()
    assert keys(ed, "ls -l\r") == (ACCEPT, "ls -l")


def test_unicode_and_initial_text():
    ed = LineEditor("café")
    assert keys(ed, " ünï\r") == (ACCEPT, "café ünï")


def test_insert_editing_keys():
    ed = LineEditor()
    keys(ed, "echo hello world", "\x17")                # ^W
    assert ed.text == "echo hello "
    keys(ed, "\x01", "<del>", "\x05", "there")          # ^A, Delete, ^E
    assert ed.text == "cho hello there"
    keys(ed, "<left>", "<left>", "\x0b")                # ^K
    assert ed.text == "cho hello the"
    keys(ed, "\x15")                                    # ^U
    assert (ed.text, ed.cursor) == ("", 0)              # cursor was at the end


def test_backspace_on_empty_line_cancels():
    ed = LineEditor()
    keys(ed, "ab")
    assert keys(ed, "\x7f", "\x7f") is None and ed.text == ""
    assert keys(ed, "\x7f") == (CANCEL,)


def test_ctrl_c_cancels_in_every_mode():
    for setup in ("", ESC, ESC + "/x"):
        ed = LineEditor("text")
        keys(ed, setup) if setup else None
        assert ed.feed("\x03") == (CANCEL,)


def test_ctrl_l_redraws():
    assert LineEditor().feed("\x0c") == (REDRAW,)


def test_curses_keys_are_understood():
    ed = LineEditor("ab")
    keys(ed, curses.KEY_LEFT, curses.KEY_BACKSPACE)
    assert ed.text == "b" and ed.cursor == 0
    keys(ed, curses.KEY_END, "c", curses.KEY_HOME, curses.KEY_DC)
    assert ed.text == "c"
    assert ed.feed(curses.KEY_ENTER) == (ACCEPT, "c")


# --- Escape ------------------------------------------------------------

def test_escape_enters_command_mode_and_escape_again_cancels():
    ed = LineEditor()
    keys(ed, "hello", ESC)
    assert ed.mode == COMMAND and ed.cursor == 4        # vi moves back one
    assert ed.feed(ESC) == (CANCEL,)


def test_escape_on_empty_line_recalls_most_recent():
    ed = LineEditor("", ["first", "second"])
    keys(ed, ESC)
    assert (ed.mode, ed.text, ed.number) == (COMMAND, "second", 1)


def test_escape_on_empty_line_without_history_cancels():
    assert LineEditor().feed(ESC) == (CANCEL,)


def test_q_cancels_in_command_mode():
    assert cmd("x").feed("Q") == (CANCEL,)


# --- Command-mode motions ----------------------------------------------

@pytest.mark.parametrize("seq, cursor", [
    ("w", 3), ("ww", 6), ("2w", 6), ("W", 3), ("2W", 12), ("$", 16),
    ("$b", 15), ("$B", 15), ("e", 1), ("E", 1), ("we", 5), ("wE", 10),
    ("fl", 12), ("2f/", 0), ("tl", 11), ("$Fo", 5), ("$To", 6),
    ("f;", 10), ("fo;", 5), ("fo;,", 4), ("ll", 2), ("$hh", 14),
    ("$0", 0), ("w^", 0),
])
def test_motions(seq, cursor):
    assert cmd(S, seq).cursor == cursor


def test_motion_failures_ring():
    ed = cmd("abc", "h")
    assert ed.bell
    ed = cmd("abc", "fz")
    assert ed.bell and ed.cursor == 0


# --- Operators ---------------------------------------------------------

@pytest.mark.parametrize("seq, text, cursor", [
    ("dw", "foo/bar; ls -l", 0),
    ("2dw", "/bar; ls -l", 0),
    ("d2w", "/bar; ls -l", 0),
    ("dW", "foo/bar; ls -l", 0),
    ("de", " foo/bar; ls -l", 0),
    ("wd$", "cd ", 2),
    ("wD", "cd ", 2),
    ("x", "d foo/bar; ls -l", 0),
    ("3x", "foo/bar; ls -l", 0),
    ("$X", "cd foo/bar; ls l", 15),
    ("df;", " ls -l", 0),
    ("dt;", "; ls -l", 0),
    ("$dF ", "cd foo/bar; lsl", 14),   # F excludes the cursor char
    ("dd", "", 0),
    ("wdb", "foo/bar; ls -l", 0),
])
def test_delete(seq, text, cursor):
    ed = cmd(S, seq)
    assert (ed.text, ed.cursor, ed.mode) == (text, cursor, COMMAND)


@pytest.mark.parametrize("seq, text", [
    ("cwmv\r", "mv foo/bar; ls -l"),        # cw acts like ce
    ("wcWbaz\r", "cd baz ls -l"),
    ("ccpwd\r", "pwd"),
    ("Spwd\r", "pwd"),
    ("wCx\r", "cd x"),
    ("sC\r", "Cd foo/bar; ls -l"),
    ("ct;mv\r", "mv; ls -l"),
])
def test_change(seq, text):
    assert keys(cmd(S), seq) == (ACCEPT, text)


def test_yank_and_put():
    ed = cmd("ab cd", "yw$p")
    assert ed.text == "ab cdab "
    ed = cmd("ab cd", "dwP")
    assert (ed.text, ed.cursor) == ("ab cd", 2)
    ed = cmd("ab", "x2p")
    assert ed.text == "baa"


def test_insert_commands():
    assert keys(cmd("bc"), "ia\r") == (ACCEPT, "abc")
    assert keys(cmd("ac"), "ab\r") == (ACCEPT, "abc")
    assert keys(cmd("  bc"), "$Ia\r") == (ACCEPT, "  abc")
    assert keys(cmd("ab"), "Ac\r") == (ACCEPT, "abc")


def test_replace_and_toggle():
    ed = cmd("abc", "lrX")
    assert (ed.text, ed.cursor) == ("aXc", 1)
    ed = cmd("ab(_c", "5~")
    assert ed.text == "AB)-C"


def test_undo_toggles_last_change():
    ed = cmd("hello world", "dw")
    assert ed.text == "world"
    keys(ed, "u")
    assert ed.text == "hello world"
    keys(ed, "u")
    assert ed.text == "world"


def test_undo_whole_insert():
    ed = cmd("abc", "Axyz", ESC, "u")
    assert ed.text == "abc"


def test_U_restores_recalled_line():
    ed = LineEditor("", ["git status"])
    keys(ed, ESC, "dwiecho ", ESC, "x")
    assert ed.text != "git status"
    keys(ed, "U")
    assert ed.text == "git status"


# --- History -----------------------------------------------------------

H = ["make", "ls -l", "git status", "git log"]

def test_history_up_down_in_insert_mode():
    ed = LineEditor("", H)
    keys(ed, "<up>")
    assert (ed.text, ed.number, ed.mode) == ("git log", 1, INSERT)
    keys(ed, "\x10", " -p")                         # ^P then type
    assert ed.text == "git status -p"
    keys(ed, "<down>", "<down>")
    assert (ed.text, ed.number) == ("", 0)
    assert ed.feed("<down>") is None and ed.bell     # no newer


def test_history_keeps_edits_while_editing_but_not_in_history():
    ed = LineEditor("", H)
    keys(ed, "new", "<up>", "!", "<down>")
    assert ed.text == "new"
    keys(ed, "<up>")
    assert ed.text == "git log!"
    assert ed.history == H


def test_history_in_command_mode():
    ed = LineEditor("", H)
    keys(ed, ESC, "k")
    assert ed.text == "git status"
    keys(ed, "2k")
    assert ed.text == "make"
    assert ed.feed("k") is None and ed.bell
    keys(ed, "j")
    assert ed.text == "ls -l"


def test_G_goes_to_numbered_entry():
    ed = LineEditor("", H)
    keys(ed, ESC, "3G")
    assert (ed.text, ed.number) == ("ls -l", 3)
    keys(ed, "G")
    assert ed.number == 1
    keys(ed, "9G")
    assert ed.bell


def test_search_history():
    ed = LineEditor("", H)
    keys(ed, ESC, "/s -", "\r")
    assert (ed.text, ed.cursor) == ("ls -l", 1)
    keys(ed, "/git\r")
    assert ed.text == "git log"                     # wraps round
    keys(ed, "n")
    assert ed.text == "git status"
    keys(ed, "N")
    assert ed.text == "git log"


def test_search_not_found_and_view():
    ed = LineEditor("", H)
    keys(ed, ESC, "/zz")
    assert ed.mode == SEARCH and ed.view() == ("/", "zz", 2)
    keys(ed, "\r")
    assert ed.bell and "not found" in ed.message and ed.text == "git log"
    keys(ed, "/", ESC)
    assert ed.mode == COMMAND


def test_question_mark_opens_list():
    assert cmd("x", history=H).feed("?") == (LIST,)


# --- List mode ---------------------------------------------------------

def test_list_mode_starts_on_most_recent_in_command_mode():
    ed = LineEditor("", H, list_mode=True)
    assert (ed.mode, ed.text, ed.number) == (COMMAND, "git log", 1)
    assert ed.feed("j") is None and ed.bell          # no new line to go to
    keys(ed, "k")
    assert ed.text == "git status"
    assert ed.feed("?") is None and ed.bell
    keys(ed, "A -s", "\r")
    assert keys(ed, ESC, "\r") == (ACCEPT, "git status -s")


# --- History references ------------------------------------------------

@pytest.mark.parametrize("text, result", [
    ("ls", "ls"),
    ("!!", "git log"),
    ("!", "git log"),
    ("!! | less", "git log | less"),
    ("! -p", "git log -p"),
    ("!3", "ls -l"),
    ("!3 /tmp", "ls -l /tmp"),
    ("!git s", "git status"),
    ("!m", "make"),
    ("!3x", "make"),            # not a number, so a prefix search... fails below
])
def test_expand_history_ref(text, result):
    if text == "!3x":
        with pytest.raises(ValueError):
            expand_history_ref(text, H)
    else:
        assert expand_history_ref(text, H) == result


@pytest.mark.parametrize("text", ["!9", "!0", "!nope"])
def test_expand_history_ref_errors(text):
    with pytest.raises(ValueError):
        expand_history_ref(text, H)


def test_expand_history_ref_empty_history():
    with pytest.raises(ValueError):
        expand_history_ref("!!", [])


# --- Fitting long lines ------------------------------------------------

from pspy.lineedit import fit_line

def test_fit_line_short_text_is_unchanged():
    assert fit_line("hello", 5, 20) == ("hello", 5, 0)


def test_fit_line_scrolls_to_keep_cursor_visible():
    text = "".join(chr(ord("a") + i % 26) for i in range(50))
    width = 10
    offset = 0
    for cursor in list(range(51)) + list(range(50, -1, -1)):
        visible, col, offset = fit_line(text, cursor, width, offset)
        assert len(visible) <= width
        assert 0 <= col < width
        if 0 < col < width - 1 and cursor < len(text):
            assert visible[col] == text[cursor]     # never on a marker
    assert fit_line(text, 0, width, 30)[0].endswith(">")
    assert fit_line(text, 50, width, 0)[0].startswith("<")


def test_fit_line_only_scrolls_when_needed():
    text = "x" * 40
    _, _, offset = fit_line(text, 30, 10)
    assert fit_line(text, 28, 10, offset)[2] == offset


def test_recalled_line_cursor_position():
    ed = LineEditor("", H)
    keys(ed, "<up>")
    assert ed.cursor == len("git log")              # insert: at the end
    keys(ed, ESC, "k")
    assert ed.cursor == 0                           # command: at the start
    assert keys(ed, "wcwlog\r") == (ACCEPT, "git log")
