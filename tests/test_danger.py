# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

import pytest

from pspy.danger import is_destructive


@pytest.mark.parametrize("cmd", [
    "rm %",
    "rm -rf %",
    "rm *",
    "/bin/rm -f foo",
    "sudo rm -rf /tmp/x",
    "ls | xargs rm",
    "make && rm -r build",
    "cd x; rm *.o",
    "FOO=1 rm a",
    "rmdir %",
    "shred -u secret",
    "dd if=/dev/zero of=%",
    "truncate -s 0 log",
    "mkfs.ext4 /dev/sdb1",
    "find . -name '*.pyc' -delete",
    "find . -exec rm {} +",
    "git clean -fdx",
    "git reset --hard HEAD",
    "git checkout -- .",
    "echo 'unbalanced; rm x",
])
def test_destructive(cmd):
    assert is_destructive(cmd)


@pytest.mark.parametrize("cmd", [
    "",
    "ls -l %",
    "vi %",
    "grep rm %",
    "echo 'rm -rf %'",
    "rmate %",
    "git status",
    "git reset HEAD~1",
    "find . -name '*.py'",
    "make clean",
])
def test_not_destructive(cmd):
    assert not is_destructive(cmd)
