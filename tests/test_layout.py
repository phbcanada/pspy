# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

"""The sectioned layout ("C"): directories above files with a border
between, each section filled down its columns with its own width."""

from pspy import layout
from pspy.layout import BORDER, RowLayout


def _shape( page ):
    """A page as a list: "border", or the indexes on each line."""
    return [ "border" if l is BORDER else list(l.indexes()) for l in page.lines ]


# 5 dirs 10 wide (colw 13), 3 files 14 wide (colw 17); 52 columns fit
# 4 dirs or 3 files a line. The dirs take 2 lines, so 3 columns:
#   0  2  4
#   1  3
#   -------
#   5  6  7
def _five_and_three():
    return RowLayout([10]*5 + [14]*3, 5, 52, 20)


def test_sections_fill_down_the_columns():
    lay = _five_and_three()
    assert lay.npages() == 1
    assert _shape(lay.pages[0]) == [[0, 2, 4], [1, 3], "border", [5, 6, 7]]
    assert lay.x_of(4) == 26
    assert lay.x_of(3) == 13
    assert lay.x_of(7) == 34


def test_just_enough_columns_for_the_lines():
    # 7 names, up to 5 a line: 2 lines, so 4 columns of 2, 2, 2, 1.
    lay = RowLayout([4]*7, 0, 35, 20)
    assert _shape(lay.pages[0]) == [[0, 2, 4, 6], [1, 3, 5]]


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
    # 3 dir lines, then the border would be the last line of page 1:
    # it moves to the top of page 2 with the files.
    lay = RowLayout([5]*3 + [5]*2, 3, 8, 4)
    assert [ _shape(p) for p in lay.pages ] == [
        [[0], [1], [2]],
        ["border", [3], [4]],
    ]
    assert lay.page_of(2) == 0 and lay.page_of(3) == 1
    assert lay.pages[1].first() == 3 and lay.pages[1].count() == 2


def test_a_long_section_is_cut_into_whole_columns_per_page():
    # 10 files, 2 a line, 3 lines a page: 6 on page 1 (3 lines of 2
    # columns), 4 on page 2 (2 lines of 2).
    lay = RowLayout([5]*10, 0, 16, 3)
    assert [ _shape(p) for p in lay.pages ] == [
        [[0, 3], [1, 4], [2, 5]],
        [[6, 8], [7, 9]],
    ]


def test_a_section_starts_in_the_room_left_on_the_page():
    # 2 dirs a column apiece (too wide for two a line), 2 dir lines and
    # the border leave 2 lines for the first 4 files.
    lay = RowLayout([12]*2 + [5]*6, 2, 16, 5)
    assert [ _shape(p) for p in lay.pages ] == [
        [[0], [1], "border", [2, 4], [3, 5]],
        [[6, 7]],
    ]


def test_one_line_pages_have_no_border():
    lay = RowLayout([5, 5], 1, 80, 1)
    assert [ _shape(p) for p in lay.pages ] == [[[0]], [[1]]]


def test_left_and_right_move_along_the_line_and_wrap():
    lay = _five_and_three()
    assert lay.right(0) == 2
    assert lay.right(4) == 0            # last column round to the first
    assert lay.right(3) == 1            # short line: round as well
    assert lay.left(0) == 4             # first round to the last
    assert lay.left(1) == 3             # the last on its line
    assert lay.right(7) == 5            # stays in its section


def test_down_and_up_go_along_the_column():
    lay = _five_and_three()
    assert lay.down(0) == 1
    assert lay.up(1) == 0
    assert lay.down(2) == 3


def test_down_and_up_cross_the_border_to_the_nearest_column():
    # dirs at x 0, 13, 26; files at x 0, 17, 34
    lay = _five_and_three()
    assert lay.down(3) == 6             # x 13 -> 17
    assert lay.down(4) == 7             # x 26 -> 34 (8 away; 17 is 9)
    assert lay.up(7) == 4               # x 34 -> 26, the bottom of it
    assert lay.up(6) == 3               # x 17 -> 13, the bottom of it
    assert lay.up(5) == 1


def test_the_ends_wrap_within_the_column():
    lay = _five_and_three()
    assert lay.down(5) == 5             # a one-line section: itself
    assert lay.up(0) == 1               # top of the dirs: round to the bottom
    lay = RowLayout([5]*4, 0, 16, 10)   # 2 columns of 2
    assert lay.down(1) == 0
    assert lay.up(2) == 3


def test_goal_column_brings_you_back():
    # dirs 7 wide (colw 10), 52 columns: 5 a line, 7 dirs take 2 lines
    # of 4 columns, at x 0, 10, 20, 30. Files at x 0, 17, 34.
    lay = RowLayout([7]*7 + [14]*3, 7, 52, 20)
    start = 3                           # bottom of the column at x 10
    down = lay.down(start)
    assert down == 8                    # nearest to 10 is x 17
    assert lay.up(down) == 5            # from 17, nearest is x 20
    assert lay.up(down, goalx=10) == start


def test_down_stays_on_the_page():
    lay = RowLayout([5]*3 + [5]*2, 3, 8, 4)
    assert lay.down(2) == 0             # round within the page's dirs
    assert lay.up(3) == 4


def test_gap_matches_the_column_layout():
    assert layout.GAP == 3
