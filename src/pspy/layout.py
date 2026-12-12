# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

"""The row layout ("C" toggles it): names fill each row left to right,
directories in a section of their own above the files, with a border
line between. Each section has its own column width, so one long file
name doesn't spread the directories out, or the other way round.

This module only does the arithmetic, so it can be tested without
curses: which entry goes on which page, line and column, and where the
cursor goes for each movement key. Indexes are positions in the
content, directories first (as directory.__getitem__ gives them).
"""

from dataclasses import dataclass, field


GAP = 3     # columns between names, as in the column layout


@dataclass
class Row:
    first: int          # index of the row's first entry
    count: int          # entries in the row
    colw: int           # column width for this row's section

    def x( self, index ):
        return (index - self.first) * self.colw

    def indexes( self ):
        return range(self.first, self.first + self.count)


BORDER = "border"


@dataclass
class Page:
    lines: list = field(default_factory=list)  # Row or BORDER, top to bottom

    def rows( self ):
        return [ l for l in self.lines if l is not BORDER ]

    def first( self ):
        rows = self.rows()
        return rows[0].first if rows else 0

    def count( self ):
        return sum(r.count for r in self.rows())


def _section_rows( first, widths, width ):
    """Rows for one section: entries first .. first+len(widths)-1."""
    if not widths:
        return []
    maxw = min(max(widths + [1]), max(width - GAP, 1))
    colw = maxw + GAP
    ncols = max(1, width // colw)
    rows = []
    for start in range(0, len(widths), ncols):
        rows.append(Row(first + start, min(ncols, len(widths) - start), colw))
    return rows


class RowLayout:
    def __init__( self, widths, ndirs, width, height ):
        """widths: display width of each entry (directories first);
        ndirs: how many of them are directories; width, height: the
        columns and lines available for names on each page."""
        self.width  = width
        self.height = max(1, height)
        n = len(widths)
        ndirs = max(0, min(ndirs, n))

        lines = _section_rows(0, list(widths[:ndirs]), width)
        files = _section_rows(ndirs, list(widths[ndirs:]), width)
        if lines and files and self.height > 1:
            lines.append(BORDER)
        lines += files

        # Cut into pages. A border never ends a page: it would separate
        # nothing from the files on the next one.
        self.pages = []
        page = Page()
        for line in lines:
            if len(page.lines) == self.height \
                    or (line is BORDER and len(page.lines) == self.height - 1):
                self.pages.append(page)
                page = Page()
            page.lines.append(line)
        self.pages.append(page)

        # Where each entry is: (page number, Row)
        self.__where = {}
        for (p, page) in enumerate(self.pages):
            for row in page.rows():
                for i in row.indexes():
                    self.__where[i] = (p, row)
        self.n = n


    def npages( self ):
        return len(self.pages) if self.n else 0


    def page_of( self, index ):
        return self.__where[index][0] if index in self.__where else 0


    def x_of( self, index ):
        (p, row) = self.__where[index]
        return row.x(index)


    # Movement. Each returns the new index; at an edge it stays put.

    def left( self, index ):
        return max(0, index - 1) if self.n else index


    def right( self, index ):
        return min(self.n - 1, index + 1) if self.n else index


    def down( self, index, goalx=None ):
        return self.__vertical(index, +1, goalx)


    def up( self, index, goalx=None ):
        return self.__vertical(index, -1, goalx)


    def __vertical( self, index, step, goalx ):
        """The entry in the next row up or down (across the border and
        page breaks) whose column starts nearest goalx, by default this
        entry's own. Ties go left."""
        if index not in self.__where:
            return index
        rows = [ r for page in self.pages for r in page.rows() ]
        (p, row) = self.__where[index]
        k = next(j for (j, r) in enumerate(rows) if r is row) + step
        if k < 0 or k >= len(rows):
            return index
        if goalx is None:
            goalx = row.x(index)
        target = rows[k]
        return min(target.indexes(), key=lambda i: (abs(target.x(i) - goalx), i))
