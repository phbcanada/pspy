# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

"""The "?" history list: a full-screen numbered list of history entries,
oldest at the top and most recent (number 1) at the bottom, like the
original spy's.

The highlighted entry can be edited in place with the same keys as the
prompt line (see lineedit.py); it starts in command mode. j/k move between
entries, NG jumps to entry N, / searches, Return runs the entry and
Escape cancels. Edits don't change the stored history.
"""

import curses

from . import lineedit, symbols


class ListEditor:
    def __init__( self, title=None ):
        self.__myTitle = title or "History:"


    def run( self, display, strings, editor=None, completer=None ):
        """Show strings (oldest first) and return the accepted text, or
        None if cancelled. editor, if given, is the prompt's LineEditor:
        the list starts on the same entry and keeps its edits. completer
        handles Tab while editing an entry (see LineEditor); by default
        it's the prompt's."""
        strings = [ str(s) for s in strings ]
        if not strings:
            display.putmsg("History is empty.")
            return None

        if completer is None and editor is not None:
            completer = editor.completer
        ed = lineedit.LineEditor("", strings, list_mode=True, completer=completer)
        if editor is not None:
            # Carry over edits made on the prompt line, and its position.
            editor.lines[editor.index] = editor.text
            ed.lines[:len(strings)] = editor.lines[:len(strings)]
            ed.text = ed.lines[ed.index]
            if editor.index < len(strings):
                ed.goto(editor.index)
            ed._clamp()

        try:
            return self.__run(display, ed)
        finally:
            display.damaged()


    def __run( self, display, ed ):
        offset = 0
        top = None
        display.clear()
        while True:
            (h, w) = display.getmaxyx()
            rows = max(1, h - 2)            # title row and message row
            n = len(ed.lines) - 1           # history entries (no new line)

            # Keep the current entry on screen; start with the newest at
            # the bottom.
            if top is None:
                top = max(0, n - rows)
            if ed.index < top:
                top = ed.index
            elif ed.index >= top + rows:
                top = ed.index - rows + 1
            top = max(0, min(top, max(0, n - rows)))

            display.erase()
            display.putyx(0, 0, "%s  [j/k move, i/a/x/cw.. edit, / search, Return run, Esc cancel]"
                          % self.__myTitle)

            cursor_yx = (1, 0)
            for row, i in enumerate(range(top, min(n, top + rows))):
                y = row + 1
                label = "%3d: " % (n - i)
                room = max(4, w - len(label) - 1)
                if i == ed.index:
                    # Highlight "NNN:" but not the space after it.
                    display.boldyx(y, 0, label.rstrip())
                    display.putyx(y, len(label.rstrip()), " ")
                    prefix, text, cursor = ed.view()
                    if prefix:                  # typing a search: show on
                        text, cursor = ed.text, ed.cursor   # the bottom row
                    visible, col, offset = lineedit.fit_line(text, cursor, room, offset)
                    display.putyx(y, len(label), visible)
                    cursor_yx = (y, len(label) + col)
                else:
                    text = ed.lines[i]
                    display.putyx(y, 0, label + symbols.clip(text, room))

            prefix, text, cursor = ed.view()
            if prefix:
                display.putyx(h - 1, 0, prefix + text[:w - 2])
                cursor_yx = (h - 1, len(prefix) + min(cursor, w - 3))
            elif ed.message:
                display.putyx(h - 1, 0, ed.message[:w - 1])
            if ed.bell:
                curses.beep()

            display.moveXY(*cursor_yx)
            display.refresh()

            key = display.readKey()
            if key == curses.KEY_RESIZE:
                continue

            result = ed.feed(key)
            if result is None:
                continue
            if result[0] == lineedit.ACCEPT:
                return result[1]
            if result[0] == lineedit.CANCEL:
                return None
            if result[0] == lineedit.REDRAW:
                display.clear()
