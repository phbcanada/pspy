import os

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


def test_old_location_is_used_until_the_new_one_exists(home):
    (home / ".pspy").mkdir()
    (home / ".pspy/config.toml").write_text("")
    assert paths.config_path() == str(home / ".pspy/config.toml")
    assert paths.state_dir() == str(home / ".pspy")

    (home / ".config/pspy").mkdir(parents=True)
    (home / ".config/pspy/config.toml").write_text("")
    (home / ".local/state/pspy").mkdir(parents=True)
    assert paths.config_path() == str(home / ".config/pspy/config.toml")
    assert paths.state_dir() == str(home / ".local/state/pspy")


def test_init_config_writes_the_defaults_once(home, capsys):
    main(["--init-config"])
    path = home / ".config/pspy/config.toml"
    assert path.read_text() == config.default_text()
    assert capsys.readouterr().out == f"Wrote {path}\n"

    path.write_text("# mine\n")
    main(["--init-config"])
    assert path.read_text() == "# mine\n"
    assert capsys.readouterr().out == f"Keeping your existing {path}\n"


def test_init_config_respects_an_old_config(home):
    (home / ".pspy").mkdir()
    (home / ".pspy/config.toml").write_text("# old\n")
    assert config.init_config() == (str(home / ".pspy/config.toml"), False)
    assert not (home / ".config").exists()
