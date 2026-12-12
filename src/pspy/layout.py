# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

"""The sectioned layout ("C" toggles it): directories in a section of
their own above the files, with a border line between. Within each
section names fill down the columns, then across, as in the column
layout. Each section has its own column width, so one long file name
doesn't spread the directories out, or the other way round.

This module only does the arithmetic, so it can be tested without
curses: which entry goes on which page, line and column, and where the
cursor goes for each movement key. Indexes are positions in the
content, directories first (as directory.__getitem__ gives them).

A section longer than a page is cut into blocks, one per page, each
filled down its own columns, so every page shows whole columns. The
entries on a page are always a run of consecutive indexes.
"""

from dataclasses import dataclass, field


GAP = 3     # columns between names, as in the column layout


@dataclass
class Block:
    """A run of entries filled down nrows lines, then across."""
    first: int          # index of the block's first entry
    count: int          # entries in the block
    nrows: int          # lines it takes
    colw: int           # column width for its section

    def ncols( self ):
        return -(-self.count // self.nrows)

    def rowcol( self, index ):
        k = index - self.first
        return (k % self.nrows, k // self.nrows)

    def at( self, row, col ):
        """The index at row, col, or None if that spot is empty."""
        if not (0 <= row < self.nrows and col >= 0):
            return None
        k = col * self.nrows + row
        return self.first + k if k < self.count else None

    def column( self, col ):
        """The indexes in column col, top to bottom."""
        return [ i for i in (self.at(r, col) for r in range(self.nrows))
                 if i is not None ]


@dataclass(eq=False)
class Row:
    """One line of a block, for drawing."""
    block: Block
    row: int

    @property
    def colw( self ):
        return self.block.colw

    def x( self, index ):
        return self.block.rowcol(index)[1] * self.block.colw

    def indexes( self ):
        b = self.block
        return [ i for i in (b.at(self.row, c) for c in range(b.ncols()))
                 if i is not None ]


BORDER = "border"


@dataclass
class Page:
    lines: list = field(default_factory=list)  # Row or BORDER, top to bottom

    def rows( self ):
        return [ l for l in self.lines if l is not BORDER ]

    def blocks( self ):
        seen = []
        for r in self.rows():
            if not seen or seen[-1] is not r.block:
                seen.append(r.block)
        return seen

    def first( self ):
        blocks = self.blocks()
        return blocks[0].first if blocks else 0

    def count( self ):
        return sum(b.count for b in self.blocks())


def _section_shape( widths, width ):
    """Column width and most columns for a section's names."""
    maxw = min(max(widths + [1]), max(width - GAP, 1))
    colw = maxw + GAP
    return (colw, max(1, width // colw))


class RowLayout:
    def __init__( self, widths, ndirs, width, height ):
        """widths: display width of each entry (directories first);
        ndirs: how many of them are directories; width, height: the
        columns and lines available for names on each page."""
        self.width  = width
        self.height = max(1, height)
        n = len(widths)
        ndirs = max(0, min(ndirs, n))
        self.n = n

        self.pages = []
        page = Page()

        def room():
            return self.height - len(page.lines)

        sections = [ (0, list(widths[:ndirs])), (ndirs, list(widths[ndirs:])) ]
        sections = [ s for s in sections if s[1] ]
        for (k, (first, ws)) in enumerate(sections):
            if k > 0 and self.height > 1:
                # A border never ends a page: it would separate nothing
                # from the names on the next one.
                if room() < 2:
                    self.pages.append(page)
                    page = Page()
                page.lines.append(BORDER)
            (colw, maxcols) = _section_shape(ws, width)
            done = 0
            while done < len(ws):
                if room() == 0:
                    self.pages.append(page)
                    page = Page()
                left = len(ws) - done
                # Just enough lines to fit what's left in the columns
                # there are (or what's left of the page).
                nrows = min(room(), -(-left // maxcols))
                count = min(left, nrows * maxcols)
                block = Block(first + done, count, nrows, colw)
                for r in range(nrows):
                    page.lines.append(Row(block, r))
                done += count
        self.pages.append(page)

        # Where each entry is: (page number, Block)
        self.__where = {}
        for (p, pg) in enumerate(self.pages):
            for b in pg.blocks():
                for i in range(b.first, b.first + b.count):
                    self.__where[i] = (p, b)


    def npages( self ):
        return len(self.pages) if self.n else 0


    def page_of( self, index ):
        return self.__where[index][0] if index in self.__where else 0


    def x_of( self, index ):
        (p, b) = self.__where[index]
        return b.rowcol(index)[1] * b.colw


    # Movement, as in the column layout: it stays on the page, and wraps
    # round within a block (one section's part of the page). Down and up
    # cross the border to the other section's block, if it's on the page.

    def right( self, index ):
        """Same line, next column; from the last one, the first."""
        if index not in self.__where:
            return index
        (p, b) = self.__where[index]
        (r, c) = b.rowcol(index)
        nxt = b.at(r, c + 1)
        return nxt if nxt is not None else b.at(r, 0)


    def left( self, index ):
        """Same line, previous column; from the first, the last."""
        if index not in self.__where:
            return index
        (p, b) = self.__where[index]
        (r, c) = b.rowcol(index)
        if c > 0:
            return b.at(r, c - 1)
        for c in range(b.ncols() - 1, -1, -1):
            if b.at(r, c) is not None:
                return b.at(r, c)
        return index


    def down( self, index, goalx=None ):
        return self.__vertical(index, +1, goalx)


    def up( self, index, goalx=None ):
        return self.__vertical(index, -1, goalx)


    def __vertical( self, index, step, goalx ):
        """Next or previous name in the column. Past the end of it: into
        the next or previous block on the page, in the column whose start
        is nearest goalx (by default this one's own; ties go left), or
        if there isn't one, round to the other end of this column."""
        if index not in self.__where:
            return index
        (p, b) = self.__where[index]
        (r, c) = b.rowcol(index)
        nxt = b.at(r + step, c)
        if nxt is not None:
            return nxt
        blocks = self.pages[p].blocks()
        k = next(j for (j, x) in enumerate(blocks) if x is b) + step
        if 0 <= k < len(blocks):
            target = blocks[k]
            if goalx is None:
                goalx = c * b.colw
            col = min(range(target.ncols()),
                      key=lambda cc: (abs(cc * target.colw - goalx), cc))
            column = target.column(col)
            return column[0] if step > 0 else column[-1]
        column = b.column(c)
        return column[0] if step > 0 else column[-1]
