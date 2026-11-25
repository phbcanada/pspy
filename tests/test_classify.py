# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

import pytest

from pspy.directory import classify_mime, direntry


@pytest.mark.parametrize("mime, expected", [
    ("text/plain; charset=us-ascii", "text"),
    ("text/x-shellscript; charset=us-ascii", "text"),
    ("image/png; charset=binary", "image"),
    ("application/json; charset=us-ascii", "text"),
    ("application/xml; charset=utf-8", "text"),
    ("application/vnd.api+json; charset=utf-8", "text"),
    ("application/x-ndjson; charset=us-ascii", "text"),
    ("application/x-unknownthing; charset=utf-8", "text"),
    ("inode/x-empty; charset=binary", "text"),
    ("application/pdf; charset=binary", "application"),
    ("application/zip; charset=binary", "application"),
    ("application/octet-stream; charset=binary", "application"),
    ("video/mp4; charset=binary", "application"),
    ("application/x-mach-binary; charset=binary", "unknown"),
    ("application/x-mach-binary\nexe (for architecture arm64e):\tapplication/x-mach-binary; charset=binary",
     "unknown"),
    ("", "unknown"),
    ("cannot open `x'", "unknown"),
])
def test_classify_mime(mime, expected):
    assert classify_mime(mime) == expected


def test_json_without_suffix_is_text(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data").write_text('{"a": [1, 2]}\n')
    (tmp_path / "data.zzqq9").write_text('{"a": [1, 2]}\n')
    assert direntry("data", False).classify() == "text"
    assert direntry("data.zzqq9", False).classify() == "text"


def test_json_suffix_is_text_without_running_file():
    assert direntry("whatever.JSON", False).classify() == "text"
