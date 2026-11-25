# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT
# Based on Python's tty module by Steen Lumholt (PSF License).

"""Terminal utilities."""

from termios import *

__all__ = ["get", "set", "setraw", "setcbreak"]

# Indexes for termios list.
IFLAG = 0
OFLAG = 1
CFLAG = 2
LFLAG = 3
ISPEED = 4
OSPEED = 5
CC = 6

def setraw(fd=0, when=TCSAFLUSH):
    """Put terminal into a raw mode. Return previous setting. """
    mode = tcgetattr(fd)
    original = mode[:]
    mode[IFLAG] = mode[IFLAG] & ~(BRKINT | ICRNL | INPCK | ISTRIP | IXON)
    mode[OFLAG] = mode[OFLAG] & ~(OPOST)
    mode[CFLAG] = mode[CFLAG] & ~(CSIZE | PARENB)
    mode[CFLAG] = mode[CFLAG] | CS8
    mode[LFLAG] = mode[LFLAG] & ~(ECHO | ICANON | IEXTEN | ISIG)
    mode[CC][VMIN] = 1
    mode[CC][VTIME] = 0
    tcsetattr(fd, when, mode)
    return original

def setcbreak(fd=0, when=TCSAFLUSH):
    """Put terminal into a cbreak mode. Return previous setting. """
    mode = tcgetattr(fd)
    original = mode[:]
    mode[LFLAG] = mode[LFLAG] & ~(ECHO | ICANON)
    mode[CC][VMIN] = 1
    mode[CC][VTIME] = 0
    tcsetattr(fd, when, mode)
    return original

def set(mode, fd=0, when=TCSAFLUSH):
    """Put terminal into given mode. Return previous setting. """
    original = tcgetattr(fd)
    tcsetattr(fd, when, mode)
    return original

def get(fd=0):
    """Return current setting. """
    return tcgetattr(fd)
