import tomllib

from pspy import config, convert

SPYRC = r"""
#	SET UP ENVIRONMENT
set menusize=18
set env EDITOR=/opt/homebrew/bin/vim

map ^[	redraw
map .	unix	menu(unix)	!
map ,	unix	menu(unix)	!
map ,	date
map ?	unix	menu(unix)	?
map !	unix		menu(unix)
map u	climb		menu(climb)
map FNPPAGE	pageup
map FNLEFT  left		menu(left)
map L	longlist
map ^t	take english(Yank '%' to BUFFER)
map ^x	unix english(Make '%' executable)	chmod +x %
map M	unix english(Make Directory)		(echo -n 'Name(s): ';mkdir $<)
map F	unix english(Find in files...)	(echo 'Find: \c';${EDITOR} `grep -l $< %`)
map S	showdetail
map FNPRINT	redraw
# map V	visibility
"""


def test_convert_bindings():
    keys, shell, skipped = convert.convert(SPYRC)

    assert keys == {
        "^[": "redraw",
        ".": "repeat",          # unix !
        "?": "history",         # unix ?
        "!": "shell",           # unix with no command
        "u": "climb",
        "<pgup>": "pageup",
        "<left>": "left",
        "^t": "take",
    }
    assert shell[","] == { "run": "date", "label": None }      # later binding wins
    assert shell["L"]["run"] == "ls -lstd %"
    assert shell["^x"] == { "run": "chmod +x %", "label": "Make '%' executable" }
    assert shell["M"]["run"] == "(echo -n 'Name(s): ';mkdir $<)"
    assert shell["F"]["label"] == "Find in files..."

    reasons = dict(skipped)
    assert "showdetail" in reasons["map S\tshowdetail"]
    assert "FNPRINT" in reasons["map FNPRINT\tredraw"]
    assert not any(line.startswith(("set", "#")) for line, _ in skipped)


def test_output_loads_cleanly():
    text = convert.to_toml(*convert.convert(SPYRC), source="test")
    c = config.parse(tomllib.loads(text))
    assert c.problems == []
    # Quotes and backslashes survive the round trip:
    assert c.shell["F"].run == r"(echo 'Find: \c';${EDITOR} `grep -l $< %`)"
    assert c.keys["\x1b"] == "redraw"
    assert "$INPUT" in text                                 # $< hint
    assert "# Not converted:" in text


def test_main(tmp_path, capsys):
    path = tmp_path / ".spyrc"
    path.write_text(SPYRC)
    assert convert.main([str(path)]) == 0
    out, err = capsys.readouterr()
    assert out.startswith(f"# pspy config converted from {path}")
    assert err == ""

    assert convert.main([str(tmp_path / "missing")]) == 1
