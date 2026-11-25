# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

"""pspy must exit when its terminal goes away, not spin at 100% CPU.

Runs pspy on a pseudo-terminal, closes the master side (which is what
happens when a terminal window closes), and checks that pspy exits.
"""

import fcntl, os, pathlib, select, signal, struct, sys, termios, time
import curses
import pytest

from pspy import screen

SRC = pathlib.Path(__file__).parent.parent / "src"

pty = pytest.importorskip("pty")


def _start_pspy( home, ignore_sighup ):
    pid, fd = pty.fork()
    if pid == 0:
        try:
            if ignore_sighup:
                # Like a launch under nohup: SIGHUP starts out ignored, so
                # only noticing the dead terminal can stop pspy.
                signal.signal(signal.SIGHUP, signal.SIG_IGN)
            env = dict(os.environ, HOME=str(home), TERM="xterm",
                       PYTHONPATH=str(SRC), LANG="en_US.UTF-8")
            for var in ("ESCDELAY", "XDG_CONFIG_HOME", "XDG_STATE_HOME"):
                env.pop(var, None)
            os.chdir(home)
            os.execve(sys.executable, [sys.executable, "-m", "pspy"], env)
        finally:
            os._exit(127)
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
    return pid, fd


def _read_until_drawn( fd, timeout=10 ):
    """Read pspy's output until the screen has been drawn."""
    seen = b""
    end = time.time() + timeout
    while time.time() < end and b"tests" not in seen:
        r, _, _ = select.select([fd], [], [], 0.1)
        if r:
            try:
                seen += os.read(fd, 65536)
            except OSError:
                break
    return seen


def _wait_exit( pid, timeout ):
    """The exit status if pid exits within timeout seconds, else None."""
    end = time.time() + timeout
    while time.time() < end:
        done, status = os.waitpid(pid, os.WNOHANG)
        if done:
            return status
        time.sleep(0.05)
    return None


@pytest.mark.parametrize("ignore_sighup", [False, True],
                         ids=["sighup", "sighup-ignored"])
def test_exits_when_terminal_closes(tmp_path, ignore_sighup):
    (tmp_path / "tests").mkdir()            # something to look for on screen
    pid, fd = _start_pspy(tmp_path, ignore_sighup)
    status = None
    try:
        assert b"tests" in _read_until_drawn(fd), "pspy never drew its screen"
        os.close(fd)
        fd = None
        status = _wait_exit(pid, 5)
        assert status is not None, "pspy kept running after its terminal closed"
        assert os.waitstatus_to_exitcode(status) == 128 + signal.SIGHUP
    finally:
        if fd is not None:
            os.close(fd)
        if status is None:
            try:
                os.kill(pid, signal.SIGKILL)
                os.waitpid(pid, 0)
            except (ProcessLookupError, ChildProcessError):
                pass


# --- Failed key reads, without a real terminal -------------------------

class _FailingWindow:
    """A curses window whose reads fail (getch gives ERR, get_wch raises)
    for the first `fails` calls, then return 'x'."""
    def __init__( self, fails ):
        self.fails = fails
    def getch( self ):
        if self.fails:
            self.fails -= 1
            return -1
        return ord("x")
    def get_wch( self ):
        if self.fails:
            self.fails -= 1
            raise curses.error("no input")
        return "x"


@pytest.fixture
def display(monkeypatch):
    monkeypatch.setattr(screen, "_window", None)
    d = screen.screen()
    yield d
    # screen.__del__ pops tty modes and pauses on the real screen; there
    # is none here. Plain assignment so this outlives monkeypatch's undo.
    d.pop = d.pause = lambda: None


def test_read_error_is_no_key(display, monkeypatch):
    monkeypatch.setattr(screen, "_window", _FailingWindow(1))
    assert display.read() is None
    assert display.read() == ord("x")


def test_read_gives_up_when_reads_keep_failing(display, monkeypatch):
    monkeypatch.setattr(screen, "_window", _FailingWindow(10**6))
    with pytest.raises(screen.TerminalGone):
        for _ in range(screen._kMaxReadErrors):
            display.read()


def test_readkey_retries_a_few_errors(display, monkeypatch):
    monkeypatch.setattr(screen, "_window", _FailingWindow(3))
    assert display.readKey() == "x"


def test_readkey_gives_up_when_reads_keep_failing(display, monkeypatch):
    monkeypatch.setattr(screen, "_window", _FailingWindow(10**6))
    with pytest.raises(screen.TerminalGone):
        display.readKey()
