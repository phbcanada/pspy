# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

import curses

import pytest

from pspy.lineedit import (ACCEPT, LineEditor, complete_command, complete_path,
                           complete_shell_word)


def feed(ed, *keys):
    for k in keys:
        result = ed.feed(k)
    return result


def fixed(matches, start=0):
    return lambda text: (start, list(matches))


def test_tab_cycles_through_matches_then_back_to_typed():
    ed = LineEditor("fo", completer=fixed(["foo/", "food/"]))
    feed(ed, "\t")
    assert (ed.text, ed.message) == ("foo/", "1 of 2")
    feed(ed, "\t")
    assert (ed.text, ed.message) == ("food/", "2 of 2")
    feed(ed, "\t")
    assert (ed.text, ed.message) == ("fo", "2 matches")
    feed(ed, "\t")
    assert ed.text == "foo/"


def test_shift_tab_goes_backwards():
    ed = LineEditor("fo", completer=fixed(["foo/", "food/"]))
    feed(ed, curses.KEY_BTAB)
    assert ed.text == "food/"
    feed(ed, curses.KEY_BTAB)
    assert ed.text == "foo/"


def test_replaces_only_the_fragment_and_keeps_the_tail():
    seen = []
    def completer(text):
        seen.append(text)
        return (4, ["bin/"])
    ed = LineEditor("/usrb/x", completer=completer)
    ed.cursor = 5                       # after "/usrb"
    feed(ed, "\t")
    assert seen == ["/usrb"]
    assert (ed.text, ed.cursor) == ("/usrbin//x", 8)


def test_single_match_ends_the_cycle_so_tab_descends():
    calls = []
    def completer(text):
        calls.append(text)
        return (text.rfind("/") + 1, ["src/"] if text == "" else ["pspy/"])
    ed = LineEditor("", completer=completer)
    feed(ed, "\t", "\t")
    assert ed.text == "src/pspy/"
    assert calls == ["", "src/"]


def test_typing_ends_the_cycle_and_keeps_the_match():
    ed = LineEditor("fo", completer=fixed(["foo/", "food/"]))
    feed(ed, "\t", "\t", "x")
    assert ed.text == "food/x"


def test_no_match_rings():
    ed = LineEditor("zz", completer=fixed([]))
    feed(ed, "\t")
    assert ed.bell and ed.message == "No match." and ed.text == "zz"


def test_undo_reverts_the_completion():
    ed = LineEditor("fo", completer=fixed(["foo/", "food/"]))
    feed(ed, "\t", "\t", "\x1b", "u")
    assert ed.text == "fo"


def test_tab_without_completer_rings():
    ed = LineEditor("x")
    feed(ed, "\t")
    assert ed.bell and ed.text == "x"


def test_accept_after_completion():
    ed = LineEditor("fo", completer=fixed(["foo/"]))
    assert feed(ed, "\t", "\r") == (ACCEPT, "foo/")


@pytest.fixture
def tree(tmp_path, monkeypatch):
    for d in ("alpha", "Alps", "beta", ".hidden", "alpha/inner"):
        (tmp_path / d).mkdir()
    (tmp_path / "alfile").write_text("x")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_complete_path_directories_only(tree):
    assert complete_path("al", dirs_only=True) == (0, ["alpha/"])
    assert complete_path("al") == (0, ["alfile", "alpha/"])


def test_complete_path_case_insensitive_fallback(tree):
    assert complete_path("AL", dirs_only=True) == (0, ["alpha/", "Alps/"])
    assert complete_path("Al", dirs_only=True) == (0, ["Alps/"])


def test_complete_path_hidden_only_when_asked(tree):
    assert complete_path("", dirs_only=True) == (0, ["alpha/", "Alps/", "beta/"])
    assert complete_path(".h", dirs_only=True) == (0, [".hidden/"])


def test_complete_path_in_subdirectory_and_absolute(tree):
    assert complete_path("alpha/i", dirs_only=True) == (6, ["inner/"])
    text = str(tree) + "/be"
    assert complete_path(text, dirs_only=True) == (len(text) - 2, ["beta/"])


def test_complete_path_expands_tilde_but_keeps_it(tree, monkeypatch):
    monkeypatch.setenv("HOME", str(tree))
    assert complete_path("~/be", dirs_only=True) == (2, ["beta/"])


def test_complete_path_missing_directory(tree):
    assert complete_path("nope/x") == (5, [])


@pytest.fixture
def awkward(tree):
    (tree / "My Docs").mkdir()
    (tree / "My Docs" / "it's 50%.txt").write_text("x")
    (tree / "beta" / "b.txt").write_text("x")
    return tree


def test_shell_completes_the_last_word(awkward):
    assert complete_shell_word("ls -l al") == (6, ["alfile", "alpha/"])
    assert complete_shell_word("cat beta/b") == (9, ["b.txt"])
    assert complete_shell_word("ls beta/ >al") == (10, ["alfile", "alpha/"])
    assert complete_shell_word("make --file=al") == (12, ["alfile", "alpha/"])


def test_shell_escapes_unquoted_names(awkward):
    assert complete_shell_word("ls My") == (3, ["My\\ Docs/"])
    assert complete_shell_word("ls My\\ Docs/i") == (12, ["it\\'s\\ 50\\%.txt"])


def test_shell_completes_inside_quotes(awkward):
    # The quote stays open for a directory and closes after a file.
    assert complete_shell_word("ls 'My") == (3, ["My\\ Docs/"])
    assert complete_shell_word("ls 'My Docs/i") == (12, ["it'\\''s 50\\%.txt'"])
    assert complete_shell_word('ls "My Docs/i') == (12, ['it\'s 50\\%.txt"'])


def test_shell_completion_in_the_editor(awkward):
    ed = LineEditor("vi My", completer=complete_shell_word)
    feed(ed, "\t", "\t")
    assert ed.text == "vi My\\ Docs/it\\'s\\ 50\\%.txt"


@pytest.fixture
def bin_path(awkward, monkeypatch):
    bins = [awkward / "bin1", awkward / "bin2"]
    for d in bins:
        d.mkdir()
    for d, name in ((bins[0], "gitk"), (bins[0], "grep"), (bins[1], "git"),
                    (bins[1], "grep"), (bins[1], ".gizmo"), (bins[1], "Gnu")):
        (d / name).write_text("x")
        (d / name).chmod(0o755)
    (bins[1] / "gimme").write_text("not executable")
    (bins[1] / "gadir").mkdir()
    monkeypatch.setenv("PATH", ":".join(str(d) for d in bins))
    return bins


def test_complete_command_searches_path(bin_path):
    assert complete_command("gi") == ["git", "gitk"]
    assert complete_command("gr") == ["grep"]           # one, though twice
    assert complete_command("ga") == []                  # a directory
    assert complete_command(".gi") == [".gizmo"]
    assert complete_command("GR") == ["grep"]            # case fallback
    assert complete_command("gn") == ["Gnu"]
    assert complete_command("cd") == ["cd"]              # a built-in


def test_complete_command_sees_new_programs(bin_path):
    assert complete_command("gl") == []
    (bin_path[0] / "glow").write_text("x")
    (bin_path[0] / "glow").chmod(0o755)
    import os
    st = os.stat(bin_path[0])
    os.utime(bin_path[0], (st.st_atime, st.st_mtime + 10))
    assert complete_command("gl") == ["glow"]


def test_shell_completes_commands_in_command_position(bin_path):
    assert complete_shell_word("gi") == (0, ["git", "gitk"])
    assert complete_shell_word("  gi") == (2, ["git", "gitk"])
    assert complete_shell_word("ls; gi") == (4, ["git", "gitk"])
    assert complete_shell_word("ls && gi") == (6, ["git", "gitk"])
    assert complete_shell_word("ls |gi") == (4, ["git", "gitk"])
    assert complete_shell_word("(gi") == (1, ["git", "gitk"])
    assert complete_shell_word("sudo gi") == (5, ["git", "gitk"])
    assert complete_shell_word("sudo -E env -i gr") == (15, ["grep"])


def test_shell_completes_files_elsewhere(bin_path):
    assert complete_shell_word("ls al") == (3, ["alfile", "alpha/"])
    assert complete_shell_word("ls >al") == (4, ["alfile", "alpha/"])
    assert complete_shell_word("ls 2>&al") == (6, ["alfile", "alpha/"])
    assert complete_shell_word("sudo ls -l al") == (11, ["alfile", "alpha/"])
    assert complete_shell_word("al/") == (3, [])         # a path, not a command
    assert complete_shell_word("./al") == (2, ["alfile", "alpha/"])
    assert complete_shell_word("") == (0, ["alfile", "alpha/", "Alps/", "beta/",
                                           "bin1/", "bin2/", "My\\ Docs/"])


class FakeDisplay:
    def __init__(self, keys):
        self.keys = list(keys)
    def readKey(self):
        return self.keys.pop(0)
    def getmaxyx(self):
        return (24, 80)
    def __getattr__(self, name):
        return lambda *args: None


def test_history_list_completes_with_the_prompts_completer():
    from pspy.listeditor import ListEditor
    prompt = LineEditor("", ["cd fo"], completer=fixed(["foo/"], start=3))
    keys = ["A", "\t", "\r"]            # append to the entry, Tab, accept
    assert ListEditor().run(FakeDisplay(keys), ["cd fo"], prompt) == "cd foo/"


def test_history_list_completes_with_its_own_completer():
    from pspy.listeditor import ListEditor
    keys = ["A", "\t", "\r"]
    result = ListEditor().run(FakeDisplay(keys), ["cd fo"],
                              completer=fixed(["foo/"], start=3))
    assert result == "cd foo/"
