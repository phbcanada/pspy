# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

"""The row layout ("C"): names fill rows left to right, directories
above files with a border between, each section with its own width."""

from pspy import layout
from pspy.layout import BORDER, RowLayout


def _shape( page ):
    """A page as a list: "border", or the indexes in each row."""
    return [ "border" if l is BORDER else list(l.indexes()) for l in page.lines ]


def test_sections_and_border():
    # 5 dirs 10 wide (colw 13), 3 files 14 wide (colw 17); 52 columns
    # fit 4 dirs or 3 files a row.
    lay = RowLayout([10]*5 + [14]*3, 5, 52, 20)
    assert lay.npages() == 1
    assert _shape(lay.pages[0]) == [[0, 1, 2, 3], [4], "border", [5, 6, 7]]
    assert lay.x_of(3) == 39
    assert lay.x_of(7) == 34


def test_no_border_without_both_sections():
    assert _shape(RowLayout([4]*3, 3, 80, 10).pages[0]) == [[0, 1, 2]]
    assert _shape(RowLayout([4]*3, 0, 80, 10).pages[0]) == [[0, 1, 2]]


def test_empty():
    lay = RowLayout([], 0, 80, 10)
    assert lay.npages() == 0
    assert lay.right(0) == 0 and lay.down(0) == 0


def test_long_name_is_clipped_to_the_screen():
    lay = RowLayout([200, 3], 0, 40, 10)
    assert _shape(lay.pages[0]) == [[0], [1]]
    assert lay.pages[0].lines[0].colw == 40


def test_pages_and_border_never_ends_a_page():
    # 3 dir rows, then the border would be the last line of page 1:
    # it moves to the top of page 2 with the files.
    lay = RowLayout([5]*3 + [5]*2, 3, 8, 4)
    assert [ _shape(p) for p in lay.pages ] == [
        [[0], [1], [2]],
        ["border", [3], [4]],
    ]
    assert lay.page_of(2) == 0 and lay.page_of(3) == 1
    assert lay.pages[1].first() == 3 and lay.pages[1].count() == 2


def test_one_line_pages_have_no_border():
    lay = RowLayout([5, 5], 1, 80, 1)
    assert [ _shape(p) for p in lay.pages ] == [[[0]], [[1]]]


def test_left_and_right_read_in_order_and_stop_at_the_ends():
    lay = RowLayout([10]*5 + [14]*3, 5, 52, 20)
    assert lay.right(3) == 4            # end of a row to the next row
    assert lay.right(4) == 5            # across the border
    assert lay.left(5) == 4
    assert lay.left(0) == 0
    assert lay.right(7) == 7


def test_down_and_up_go_to_the_nearest_column():
    # dirs at x 0, 13, 26, 39 / 0; files at x 0, 17, 34
    lay = RowLayout([10]*5 + [14]*3, 5, 52, 20)
    assert lay.down(1) == 4             # short row: its only entry
    assert lay.down(4) == 5             # across the border
    assert lay.up(6) == 4               # nearest in the short row above
    assert lay.down(5) == 5             # last row: stays
    assert lay.up(0) == 0               # first row: stays


def test_goal_column_brings_you_back():
    # dirs at x 0, 10, 20, 30, 40; files at x 0, 17, 34
    lay = RowLayout([7]*5 + [14]*3, 5, 52, 20)
    start = 2                           # x 20
    down = lay.down(start)
    assert down == 6                    # nearest to 20 is x 17
    assert lay.up(down, goalx=20) == start
    # Without the goal, 17 is nearest to 20 anyway here; pick a case where
    # it isn't: from x 10, down goes to x 17 (7 away, not 0 at 10 away),
    # and back up with the goal returns to x 10, not x 20.
    assert lay.down(1) == 6
    assert lay.up(6) == 2
    assert lay.up(6, goalx=10) == 1


def test_down_crosses_a_page_break():
    lay = RowLayout([5]*3 + [5]*2, 3, 8, 4)
    assert lay.down(2) == 3
    assert lay.up(3) == 2


def test_gap_matches_the_column_layout():
    assert layout.GAP == 3
