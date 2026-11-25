# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

import pytest

from pspy import config, main, paths


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    return tmp_path


def test_xdg_defaults(home):
    assert paths.config_path() == str(home / ".config/pspy/config.toml")
    assert paths.state_dir() == str(home / ".local/state/pspy")
    assert paths.take_dir() == str(home / ".local/state/pspy/taken")
    assert paths.trash_dir() == str(home / ".local/state/pspy/trash")


def test_xdg_variables(home, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / "cfg"))
    monkeypatch.setenv("XDG_STATE_HOME", str(home / "st"))
    assert paths.config_path() == str(home / "cfg/pspy/config.toml")
    assert paths.state_dir() == str(home / "st/pspy")


def test_relative_xdg_variables_are_ignored(home, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", "cfg")
    assert paths.config_path() == str(home / ".config/pspy/config.toml")


def test_init_config_writes_the_defaults_once(home, capsys):
    main(["--init-config"])
    path = home / ".config/pspy/config.toml"
    assert path.read_text() == config.default_text()
    assert capsys.readouterr().out == f"Wrote {path}\n"

    path.write_text("# mine\n")
    main(["--init-config"])
    assert path.read_text() == "# mine\n"
    assert capsys.readouterr().out == f"Keeping your existing {path}\n"
