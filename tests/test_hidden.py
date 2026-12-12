# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

"""The "A" key hides and shows names starting with ".", in every
directory, and keeps picks on the names still shown."""

import pytest

from pspy import config
from pspy.directory import directory


@pytest.fixture(autouse=True)
def _restore():
    yield
    directory.showHidden = True


def _names( d ):
    return [ x.name() for x in d ]


def _tree( tmp_path ):
    (tmp_path / ".git").mkdir()
    (tmp_path / "src").mkdir()
    (tmp_path / ".profile").write_text("")
    (tmp_path / "notes").write_text("")
    return directory(str(tmp_path))


def test_shown_by_default( tmp_path ):
    d = _tree(tmp_path)
    assert sorted(_names(d)) == [".git", ".profile", "notes", "src"]


def test_toggle_hides_and_shows_without_a_directory_change( tmp_path ):
    d = _tree(tmp_path)
    len(d)
    directory.showHidden = False
    assert sorted(_names(d)) == ["notes", "src"]
    directory.showHidden = True
    assert sorted(_names(d)) == [".git", ".profile", "notes", "src"]


def test_applies_to_directories_made_while_hidden( tmp_path ):
    directory.showHidden = False
    assert sorted(_names(_tree(tmp_path))) == ["notes", "src"]


def test_picks_survive_the_toggle( tmp_path ):
    d = _tree(tmp_path)
    for x in d:
        if x.name() in ("notes", ".profile"):
            x.pick(True)
    directory.showHidden = False
    assert [ x.name() for x in d.getPicked() ] == ["notes"]
    directory.showHidden = True
    # A picked name that was hidden is dropped, so nothing unseen is acted on.
    assert [ x.name() for x in d.getPicked() ] == ["notes"]


def test_bound_to_A():
    assert config.DEFAULT_KEYS["A"] == "hidden"
    assert config.ACTIONS["hidden"] == "toggleHidden"


class _FakeScreen:
    def __init__( self ):
        self.msgs = []

    def defermsg( self, msg ):
        self.msgs.append(msg)


def _spy( tmp_path, monkeypatch ):
    from pspy import spy as spymod
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(spymod.time, "sleep", lambda s: None)
    s = spymod.spy()
    screen = _FakeScreen()
    s._spy__myScreen = screen
    s.checkContent = lambda: None
    return (s, screen)


def test_setting_is_remembered_between_runs( tmp_path, monkeypatch ):
    (s, screen) = _spy(tmp_path, monkeypatch)
    assert directory.showHidden is True
    s.toggleHidden()
    assert screen.msgs == ["Hiding dot files"]

    directory.showHidden = True         # as in a fresh run
    _spy(tmp_path, monkeypatch)
    assert directory.showHidden is False

    (s, screen) = _spy(tmp_path, monkeypatch)
    s.toggleHidden()
    assert screen.msgs == ["Showing dot files"]
    directory.showHidden = False
    _spy(tmp_path, monkeypatch)
    assert directory.showHidden is True


def test_bad_settings_file_means_defaults( tmp_path, monkeypatch ):
    state = tmp_path / "state" / "pspy"
    state.mkdir(parents=True)
    (state / "settings").write_text("not json")
    _spy(tmp_path, monkeypatch)
    assert directory.showHidden is True
    (state / "settings").write_text('{"showHidden": "no"}')
    _spy(tmp_path, monkeypatch)
    assert directory.showHidden is True


def test_save_failure_is_reported( tmp_path, monkeypatch ):
    (s, screen) = _spy(tmp_path, monkeypatch)
    state = tmp_path / "state" / "pspy"
    state.mkdir(parents=True, exist_ok=True)
    (state / "settings_temp").mkdir()   # can't be opened as a file
    s.toggleHidden()
    assert screen.msgs[0].startswith("Hiding dot files (couldn't save the setting: ")
