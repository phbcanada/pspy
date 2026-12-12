# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

import curses, curses.ascii, os, re, select, signal, socket, sys, termios, time, traceback
from . import layout, lineedit, mytty, symbols

_dbg = None

def ENABLEDEBUG():
    global _dbg
    _dbg = open(".SCREEN.txt", "w")

def DEBUG(string):
    global _dbg
    if _dbg: _dbg.write( string )

_ttysave = []
_window  = None
_kEscDelayMs = 25


# Signals Python changes from their defaults. A child inherits "ignored"
# across exec, so without resetting these, pipelines like `yes | head`
# report "Broken pipe" and Ctrl-C would not stop child processes.
_kChildSignals = [ signal.SIGINT, signal.SIGQUIT, signal.SIGPIPE, signal.SIGXFSZ ]

def _runChild( argv, env=None ):
    """Run argv and wait for it, the way system(3) does: the child gets
    default signal handling, while pspy ignores SIGINT/SIGQUIT until the
    child exits, so Ctrl-C goes to the child and pspy keeps running.
    Returns the exit code (negative signal number if the child was killed)."""
    saved = { s: signal.signal(s, signal.SIG_IGN) for s in (signal.SIGINT, signal.SIGQUIT) }
    try:
        pid = os.fork()
        if pid == 0:
            try:
                for s in _kChildSignals:
                    signal.signal(s, signal.SIG_DFL)
                if env is None:
                    os.execvp(argv[0], argv)
                else:
                    os.execvpe(argv[0], argv, env)
            except BaseException as e:
                os.write(2, f'pspy: cannot run {argv[0]}: {e}\n'.encode(errors='replace'))
            finally:
                os._exit(127)

        while True:
            try:
                (_, status) = os.waitpid(pid, 0)
                break
            except InterruptedError:
                continue
        return os.waitstatus_to_exitcode(status)
    finally:
        for s, handler in saved.items():
            signal.signal(s, handler)

def _hostname():
    """The short host name, as shell prompts show it (\\h)."""
    return socket.gethostname().split('.')[0] or "localhost"


def tildepath( path, home=None ):
    """path with the home directory shown as ~, as shell prompts do."""
    if home is None:
        home = os.path.expanduser("~")
    home = home.rstrip("/")
    if not home:
        return path         # home is / (or unknown): nothing to shorten
    if path == home:
        return "~"
    if path.startswith(home + "/"):
        return "~" + path[len(home):]
    return path


class TerminalGone(Exception):
    """pspy's terminal went away: a hang-up (SIGHUP), or key reads that
    keep failing, as they do once the terminal has closed."""


def _hangup( signum, frame ):
    raise TerminalGone("hang-up")


# Key reads fail only briefly on a live terminal (a signal interrupting
# the read). This many failures in a row, each within a second of the
# last, means the terminal is gone and retrying would spin forever.
_kMaxReadErrors = 20


def concatenate( strings ):
    sum = ''
    for string in strings[:-1]:
        sum += str(string) + ' '
    sum += str(strings[-1])
    return sum


def _cap( name ):
    """A terminfo string capability, or b'' if the terminal lacks it."""
    try:
        return curses.tigetstr(name) or b''
    except curses.error:
        return b''


def _cursorPosition( timeout=0.3 ):
    """Ask the terminal where its cursor is (the DSR query). Returns a
    0-based (row, column), or None if it doesn't answer in time. Keys
    typed before the answer are handed back to curses."""
    fd = sys.stdin.fileno()
    sys.stdout.flush()
    os.write(sys.stdout.fileno(), b'\x1b[6n')
    buf = b''
    deadline = time.monotonic() + timeout
    while True:
        left = deadline - time.monotonic()
        if left <= 0:
            break
        try:
            (r, _, _) = select.select([fd], [], [], left)
        except InterruptedError:
            continue
        if not r:
            break
        chunk = os.read(fd, 64)
        if not chunk:
            break
        buf += chunk
        if re.search(rb'\x1b\[\d+;\d+R', buf):
            break
    m = re.search(rb'\x1b\[(\d+);(\d+)R', buf)
    typed = (buf[:m.start()] + buf[m.end():]) if m else buf
    for ch in reversed(typed):
        curses.ungetch(ch)
    if not m:
        return None
    return (int(m.group(1)) - 1, int(m.group(2)) - 1)


def _raw():
    # Cygwin hack: delay raw mode to allow cooked output to drain.
    # time.sleep(0.01)

    DEBUG("_raw\n")
    global _mode, _window

    # Curses tty handling is fucked. Use the tty module directly...
    mytty.setraw()

    # In keypad mode, escape sequences for special keys
    # (like the cursor keys) will be interpreted and
    # a special value like curses.KEY_LEFT will be returned
    if  _window:
        _window.keypad(1)
    _mode = _raw


def _cooked():
    DEBUG("_cooked\n")
    global _mode, _window

    if  _window:
        _window.keypad(0)

    if _ttysave is not None:
        mytty.set(_ttysave)
    _mode = _cooked


def _reset():
    global _mode, _modes
    DEBUG("_reset[%d]\n" % len(_modes))
    _cooked()


_mode  = _cooked
_modes = []
# The terminal's settings at startup, restored on exit. None if stdin is
# not a terminal (e.g. when imported by the tests).
try:
    _ttysave = mytty.get()
except termios.error:
    _ttysave = None


#===========================================================================



def wrapper(func, *args, **kwds):
    """Wrapper function that initializes curses and calls another function,
    restoring normal keyboard/screen behavior on error.
    The callable object 'func' is then passed the main window '_window'
    as its first argument, followed by any other arguments passed to
    wrapper().
    """

    # Exit when the terminal closes. Set this explicitly: SIGHUP may have
    # been ignored by whatever started pspy (nohup, some tool shells), and
    # an ignored SIGHUP would leave pspy running with no terminal.
    signal.signal(signal.SIGHUP, _hangup)

    try:
        # Initialize curses
        window=curses.initscr()

        # After an Escape keypress, ncurses waits ESCDELAY ms (default 1000)
        # to see if it starts a key sequence such as an arrow key. Those
        # bytes arrive together from a local terminal, so a short wait is
        # enough and makes Escape feel instant. An ESCDELAY environment
        # variable still takes precedence (e.g. for a slow remote link).
        if 'ESCDELAY' not in os.environ:
            curses.set_escdelay(_kEscDelayMs)

        # Turn off echoing of keys, and enter cbreak mode,
        # where no buffering is performed on keyboard input
        curses.cbreak()
        curses.noecho()
        curses.typeahead(-1)

        # In keypad mode, escape sequences for special keys
        # (like the cursor keys) will be interpreted and
        # a special value like curses.KEY_LEFT will be returned
        window.keypad(1)

        # Start color, too.  Harmless if the terminal doesn't have
        # color; user can test with has_color() later on.  The try/catch
        # works around a minor bit of over-conscientiousness in the curses
        # module -- the error return from C start_color() is ignorable.
        # try:
        #   curses.start_color()
        # except:
        #   pass

        return func(window, *args, **kwds)

    finally:
        # Best effort each: after a hang-up there is no terminal to restore,
        # and an error here would hide the one that got us here.
        for restore in (_reset, curses.nocbreak, curses.echo, curses.endwin):
            try:
                restore()
            except Exception:
                pass
        

#===========================================================================


class screen:
    def __init__( self ):
        # ENABLEDEBUG()

        self.__myContent    = None
        self.__myPage       = -1
        self.__myIndex      = -1
        self.__myDamage     = True
        self.__myNoRedraw   = False
        self.__myModified   = False
        self.__myNPages     = 0
        self.__myColWidth   = 1
        self.__myNColumns   = 1
        self.__myPageEnd    = 0
        # The sectioned layout (see layout.py) when rowLayout is set; None for
        # the column layout. The goal keeps the column j/k aim for, so
        # going down and back up returns to the same entry.
        self.rowLayout      = False
        self.__myRows       = None
        self.__myGoal       = (None, None)     # (index, x)
        # When the whole listing fits on one page, the row of the separator
        # drawn under it, and shell commands start on the line below; None
        # when it doesn't fit. Stale: a pause left output on the screen,
        # which isn't redrawn until the next key.
        self.__myListEnd    = None
        self.__myStale      = False
        self.__myPauseRow   = None     # where a pause prompt is, when stale
        self.__myCursesAt   = None     # where curses left the cursor for a command
        self.__myRunning    = True
        self.__myCursor     = (2, 0)
        self.__myMessage    = None
        self.__myLost       = False
        self.__myReadErrors = 0
        self.__myLastError  = 0.0

        # Don't install a SIGWINCH handler here: it would replace the one
        # ncurses installs in initscr(), and then ncurses never learns the
        # new size. ncurses reports resizes as curses.KEY_RESIZE from getch(),
        # which spy maps to handleResize().


    def __del__( self ):
        pass


    def pushraw( self ):
        global _mode, _modes
        DEBUG("_pushraw[%d]\n" % len(_modes))
        _modes.append(_mode)
        _raw()

        # Avoid side effect:
        # if _mode == _cooked:
        #   self.damaged()


    def pushcooked( self ):
        global _mode, _modes
        DEBUG("_pushcooked[%d]\n" % len(_modes))

        # Avoid side effect:
        # if _mode == _raw:
        #   _window.refresh()

        _modes.append(_mode)
        _cooked()


    def pop( self ):
        global _mode, _modes
        DEBUG("_pop[%d]\n" % len(_modes))
        if len(_modes) > 0:
            mode = _modes.pop()
            if callable(mode):
                mode()

    def refresh( self ):
        global _window
        _window.refresh()


    def getmaxyx( self ):
        global _window
        return _window.getmaxyx()


    def clrtoeol( self ):
        global _window
        _window.clrtoeol()


    def clear( self ):
        global _window
        _window.clear()


    def erase( self ):
        # Like clear(), but without forcing a full repaint (no flicker).
        global _window
        _window.erase()


    def moveXY( self, x, y ):
        global _window
        _window.move(x, y)


    def traceback( self ):
        (etype, evalue, tb) = sys.exc_info()[:3]
        print( "\nException: ", etype, evalue )
        DEBUG( f'\nException: {etype}, {evalue}' )
        traceback.print_tb(tb, file=_dbg)


    def ouch( self ):
        self.pushcooked()
        self.traceback()
        self.damaged()
        self.pop()
        self.pause()


    def pause( self ):
        global _mode, _window

        # Cygwin hack required due to rxvt tty mode synchronization problems:
        # time.sleep(0.05)

#       if _mode == _cooked:
#           print( "\n[Hit return to continue]", )
#           sys.stdout.flush()
#       else:

        # assume we don't know where we are:
        self.nowhere()
        self.__myStale = True
        self.__myPauseRow = _window.getmaxyx()[0] - 1
        self.putmsg2("[Hit any key to continue]", True)
        _window.refresh()

        # self.readline(False)
        self.delayRefresh()
        

    def __copyAttrs( self, source ):
        # Give ourselves all the window attributes:
        # Is there a better way to do this?
        for name in dir( source ):
            attr = getattr(source, name)
            if callable(attr):
                setattr(self, name, attr)


    def __removeAttrs( self, source ):
        # Remove all the window attributes:
        # Is there a better way to do this?
        for name in dir( source ):
            if hasattr(self, name):
                delattr(self, name)


    def handleResize( self ):
        # ncurses has already updated the window size by the time
        # KEY_RESIZE arrives; recompute the column layout and redraw.
        self.__myModified = True
        self.damaged()
        return True


    def error( self, msg ):
        global _window
        (h, w) = _window.getmaxyx()
        msg = 'error: ' + msg
        DEBUG(f'error: {msg}')
        try:
            self.boldyx(h-1, w - len(msg) - 1, msg)
        except Exception as e:
            pass


    def put( self, text ):
        global _window
        try:
            # DEBUG(f'put: {text}')
            _window.addstr(str(text))
        except Exception as e:
            DEBUG(f'put fail: {str(e)}')
            self.error('put')


    def putyx( self, y, x, text ):
        global _window
        try:
            # DEBUG(f'putyx: {y}, {x}, {text}')
            _window.addstr(y, x, str(text))
        except Exception as e:
            DEBUG(f'putyx fail: {str(e)}')
            self.error('putxy')


    # spawnArgv has the option of bypassing the shell and trying to execute the
    # specified target directly:
    def spawnArgv( self, argv ):
        return _runChild( argv )


    # spawnCommand must run a shell in order to pick up aliases and such
    def spawnCommand( self, cmd, dopause=True, doecho=False, env=None ):
        status = 0
        self.pushcooked()

        if doecho:
            sys.stdout.write(cmd)
            sys.stdout.write('\n')
            sys.stdout.flush()

        try:
            status = _runChild( [self.SHELL, "-c", cmd], env )
        except:
            self.ouch()
            status = 2

        self.pop()
        if dopause:
            self.__pauseAfterOutput()
        return status


    def shellRow( self ):
        """The line a shell command starts on: just below the listing's
        bottom separator, or the command line when the listing doesn't
        fit. None while a pause has left output on the screen: then the
        command goes at the bottom, below that output."""
        global _window
        if self.__myStale:
            return self.__myPauseRow
        if self.__myListEnd is not None:
            return self.__myListEnd + 1
        (h, w) = _window.getmaxyx()
        return h - 2


    def toShellLine( self, prefix="" ):
        """Clear from shellRow() down, write prefix there and leave the
        terminal's cursor after it, for the command's output to follow.
        Returns False, doing nothing, if there's no such line."""
        global _window
        row = self.shellRow()
        if row is None:
            return False
        self.__clearFrom(row)
        if prefix:
            self.put(prefix)
        # Have curses put the terminal's cursor after the prefix (nowhere()
        # may have set leaveok), since the command writes wherever it is,
        # and remember where that is for after the command.
        _window.leaveok(False)
        _window.refresh()
        self.__myCursesAt = (row, len(prefix))
        return True


    def __pauseAfterOutput( self ):
        """The pause after a shell command: the prompt goes on the line
        after the output, not on the bottom line, which may be far below
        a short output that started under the listing. Commands started
        from the pause go there too (see shellRow)."""
        global _window
        (h, w) = _window.getmaxyx()
        self.nowhere()
        self.__myStale = True
        out = sys.stdout.buffer
        cup = _cap('cup')
        where = _cursorPosition()
        if where is None:
            row = h - 1
        else:
            (row, col) = where
            if col > 0:     # the output didn't end with a newline
                if row < h - 1:
                    row += 1
                elif cup:
                    # Scroll up a line, so the prompt can go under it.
                    out.write(curses.tparm(cup, h - 1, 0) + b'\n')
        # The command moved the cursor behind curses' back. Put it back
        # where curses thinks it is, so its next moves are right.
        if self.__myCursesAt is not None and cup:
            out.write(curses.tparm(cup, *self.__myCursesAt))
        self.__myCursesAt = None
        out.flush()
        self.__myPauseRow = row
        self.__clearFrom(row)
        self.bold("[Hit any key to continue]")
        _window.refresh()
        self.damaged()
        self.delayRefresh()


    def __clearFrom( self, row ):
        """Clear the screen from row down, and leave curses there. The
        lines are repainted for real: a command's output may have changed
        them behind curses' back."""
        global _window
        (h, w) = _window.getmaxyx()
        row = max(0, min(row, h - 1))
        _window.move(row, 0)
        _window.clrtobot()
        _window.redrawln(row, h - row)

    
    def expand( self, string ):
        if string:
            string = os.path.expanduser(string) 
            string = os.path.expandvars(string) 
        return string


    def editLine( self, drawPrompt, editor, onList=None, row=None ):
        """Edit a line on the command line with a lineedit.LineEditor.
        drawPrompt() draws the prompt and leaves the cursor after it; it is
        called again after a redraw or resize. onList(editor), if given,
        handles "?" (the history list) and returns the chosen text or None.
        Returns the accepted text, or None if cancelled. row, if given,
        is where the line goes instead of the command line."""
        global _window
        offset = 0

        def start():
            if row is None:
                self.cmdline()
            else:
                self.__clearFrom(row)
            drawPrompt()
            return _window.getyx()

        (y, x0) = start()
        while True:
            (h, w) = _window.getmaxyx()
            prefix, text, cursor = editor.view()
            visible, col, offset = lineedit.fit_line(
                    prefix + text, len(prefix) + cursor, w - x0 - 1, offset)
            _window.move(y, x0)
            _window.clrtobot()
            self.put(visible)
            if editor.message:
                self.putmsg2(editor.message)
            if editor.bell:
                curses.beep()
            _window.move(y, x0 + col)
            _window.refresh()

            key = self.readKey()
            if key == curses.KEY_RESIZE:
                (y, x0) = start()
                continue

            result = editor.feed(key)
            if result is None:
                continue
            if result[0] == lineedit.ACCEPT:
                return result[1]
            if result[0] == lineedit.CANCEL:
                return None
            if result[0] == lineedit.REDRAW:
                _window.clearok(True)
                (y, x0) = start()
            elif result[0] == lineedit.LIST:
                if onList is None:
                    curses.beep()
                    continue
                return onList(editor)


    def __readFailed( self ):
        """Note a failed key read. Raises TerminalGone once reads have
        failed _kMaxReadErrors times in quick succession; a terminal that
        is still there fails only now and then (an interrupted read)."""
        now = time.monotonic()
        if now - self.__myLastError > 1.0:
            self.__myReadErrors = 0
        self.__myLastError = now
        self.__myReadErrors += 1
        if self.__myReadErrors >= _kMaxReadErrors:
            raise TerminalGone("key reads keep failing")


    def readKey( self ):
        """Read one key for editing: a str (any Unicode character) or a
        curses.KEY_* int."""
        global _window
        while True:
            try:
                key = _window.get_wch()
            except curses.error:
                self.__readFailed()     # e.g. interrupted; try again
                continue
            self.__myReadErrors = 0
            return key


    def read( self ):
        """Read one key for the main loop: the getch() code, or None if
        the read failed (no key)."""
        global _window
        try:
            ch = _window.getch()
        except curses.error:
            ch = -1
        if ch == -1:                    # ERR: no key was read
            self.__readFailed()
            return None
        self.__myReadErrors = 0
        return ch


    def rows( self ):
        global _window
        (h, w) = _window.getmaxyx()
        # Keep at least one row so paging maths can't divide by zero
        # in a very short terminal.
        return max(1, h-4)


    def cols( self ):
        return self.__myNColumns


    def pages( self ):
        return self.__myNPages


    def page( self ):
        return self.__myPage


    def max( self ):
        return len( self.__myContent )


    def boldyx( self, y, x, text ):
        global _window
        _window.standout()
        try:
            # DEBUG(f'boldyx: {y}, {x}, {text}')
            _window.addstr(y, x, str(text))
        except Exception as e:
            DEBUG(f'boldyx fail: {str(e)}')
            self.error('highlight')
        _window.standend()

    highlight = boldyx

    def bold( self, text ):
        global _window
        _window.standout()
        self.put(str(text))
        _window.standend()


    def nowhere( self ):
        # Current cursor position unknown:
        curses.setsyx(-1, -1)
        self.__myLost = True


    def tocmdline( self ):
        global _window
        (h, w) = _window.getmaxyx()
        _window.move(h-2, 0)


    def cmdline( self ):
        global _window
        self.tocmdline()
        _window.clrtobot()


    def tobottomline( self ):
        global _window
        if not self.__myLost:
            (h, w) = _window.getmaxyx()
            _window.move(h-1, 0)
        else:
            # Minor hack, try to get to the next line:
            _window.scrollok(True)
            self.put('\n')
            _window.scrollok(False)


    def defermsg( self, msg ):
        self.__myMessage = msg


    def putmsg( self, msg, bold=False ):
        global _window
        (h, w) = _window.getmaxyx()
        if self.__myLost:
            _window.move(h-1, 0)
        else:
            _window.move(h-2, 0)

        _window.clrtobot()
        if bold:
            self.bold(msg)
        else:
            self.put(msg)


    def putmsg2( self, msg, bold=False ):
        global _window
        (h, w) = _window.getmaxyx()
        _window.move(h-1, 0)
        _window.clrtobot()
        if bold:
            self.bold(msg)
        else:
            self.put(msg)


    def puthead( self, msg = None ):
        global _window
        # (h, w) = _window.getmaxyx()
        _window.move(1, 0)
        _window.clrtoeol()
        if msg:
            self.put(msg)


    def putdbg( self, msg ):
        global _window
        (h, w) = _window.getmaxyx()
        self.putyx(1, w - len(msg), msg)


    def find( self, key ):
        if self.__myContent.find( key ):
            self.__getIndex()


    def findPattern( self, pattern, reverse ):
        if self.__myContent.findPattern( pattern, reverse ):
            self.__getIndex()
            return True
        return False
    

    def __fitpage( self ):
        if self.__myRows is not None:
            pages = self.__myRows.pages
            self.__myPageEnd = pages[self.page()].count() if 0 <= self.page() < len(pages) else 0
            return
        if self.page() < (self.pages() - 1):
            self.__myPageEnd = self.nperpage
        else:
            self.__myPageEnd = self.max() % self.nperpage
            if  self.__myPageEnd == 0:
                self.__myPageEnd = self.nperpage


    def __nperpage( self ):
        return self.cols() * self.rows()

    nperpage = property( __nperpage )


    def __fitnew( self ):
        global _window
        (h, w) = _window.getmaxyx()

        if self.__myContent is None:
            return

        n = len( self.__myContent )
        maxw  = 1
        for i in self.__myContent:
            l = len(str(i))
            if l > maxw:
                maxw = l

        # Filename wider than screen?
        if  maxw > (w-3):
            maxw = w - 3

        self.__myColWidth = maxw + 3
        self.__myNColumns = int(w / self.__myColWidth)
        if  self.__myNColumns == 0:
            self.__myNColumns = 1
        self.__myNPages = int(n / self.nperpage) + int((n % self.nperpage) > 0)

        self.__myRows = None
        if self.rowLayout:
            entries = list(self.__myContent)
            widths = [ len(str(e)) for e in entries ]
            ndirs = 0
            for e in entries:
                if not (hasattr(e, 'isdir') and e.isdir()):
                    break
                ndirs += 1
            self.__myRows = layout.RowLayout(widths, ndirs, w, self.rows())
            self.__myNPages = self.__myRows.npages()

        self.__myModified = False

        # Figure out what the current index should be:
        self.__getIndex()
        self.damaged()


    # Callback method for implicit content changes.
    def update( self ):
        self.__myModified = True
        self.damaged()
        # self.__fitnew()
        # if hasattr(self.__myContent, 'getCurrentIndex'):
        #   self.puthead("CHANGED %d / %d" % (self.getCurrentIndex(), self.getContent().getCurrentIndex()))


    def setContent( self, contents ):
        DEBUG(f'setContent: {contents}')
        self.__myContent = contents
        self.__myModified = True


    def getContent( self ):
        return self.__myContent
        
#--------------------------------------------------------------------------

    def pageUp( self ):
        if self.page() > 0:
            self.__setIndex(self.__myIndex, self.__myPage - 1)
        return True

        
    def pageDown( self ):
        if self.page() < (self.pages() - 1):
            self.__setIndex(self.__myIndex, self.__myPage + 1)
        return True


    def first( self ):
        self.__setIndex(0, 0)
        return True
        

    def last( self ):
        self.__setIndex(self.__myPageEnd, self.__myNPages)
        return True
        

    def __rowMove( self, how ):
        """Move in the sectioned layout: how(layout, index) gives the new index."""
        current = self.getCurrentIndex()
        self.__setAbsolute( how(self.__myRows, current) )


    def __rowVertical( self, up ):
        current = self.getCurrentIndex()
        (gi, gx) = self.__myGoal
        if gi != current:
            gx = None
        if up:
            new = self.__myRows.up(current, gx)
        else:
            new = self.__myRows.down(current, gx)
        if gx is None and current in range(self.max()):
            gx = self.__myRows.x_of(current)
        self.__setAbsolute(new)
        self.__myGoal = (new, gx)


    def __setAbsolute( self, absindex ):
        if self.__myRows is None or absindex < 0:
            return
        page = self.__myRows.page_of(absindex)
        self.__setIndex(absindex - self.__myRows.pages[page].first(), page)


    def moveUp( self ):
        if self.__myRows is not None:
            self.__rowVertical(True)
            return True
        i = self.__myIndex

        if (i % self.rows()) == 0:
            i = min(self.__myPageEnd, i + self.rows())
        i -= 1
        self.__setIndex(i, self.__myPage)
        return True


    def moveDown( self ):
        if self.__myRows is not None:
            self.__rowVertical(False)
            return True
        i = self.__myIndex
        i += 1
        if (i == self.__myPageEnd) or ((i % self.rows()) == 0):
            i -= 1
            i -= i % self.rows()

        self.__setIndex(i, self.__myPage)
        return True


    def moveLeft( self ):
        if self.__myRows is not None:
            self.__rowMove(lambda rows, i: rows.left(i))
            return True
        i = self.__myIndex
        i -= self.rows()
        if  i < 0:
            i += (self.rows()*self.cols())
            while i >= self.__myPageEnd:
                i -= self.rows()
        self.__setIndex(i, self.__myPage)
        return True


    def moveRight( self ):
        if self.__myRows is not None:
            self.__rowMove(lambda rows, i: rows.right(i))
            return True
        i = self.__myIndex
        i += self.rows()
        if i >= self.__myPageEnd:
            i -= (self.rows()*self.cols())
            while i < 0:
                i += self.rows()
        self.__setIndex(i, self.__myPage)
        return True

#--------------------------------------------------------------------------

    def getEntry( self, index ):
        try:
            return self.__myContent[ index ]
        except IndexError:
            return None


    def getAbsoluteIndex( self, pageoffset ):
        if self.__myRows is not None:
            pages = self.__myRows.pages
            start = pages[self.page()].first() if 0 <= self.page() < len(pages) else 0
            return start + pageoffset
        return self.page() * self.rows() * self.cols() + pageoffset


    def getCurrentIndex( self ):
        return self.getAbsoluteIndex( self.__myIndex )


    def getCurrent( self ):
        return self.getEntry( self.getCurrentIndex() )


    def __getIndex( self ):
        if self.__myModified:
            # New or changed content (say, find() straight after going up
            # to the parent) with the old content's layout: lay it out
            # first, which comes back here with the right one.
            self.__fitnew()
            return
        if hasattr(self.__myContent, 'getCurrentIndex'):
            absindex = self.__myContent.getCurrentIndex()
        else:
            absindex = 0

        if absindex >= 0 and self.__myRows is not None:
            self.__setAbsolute(absindex)
        elif absindex >= 0:
            index = absindex % self.nperpage
            page  = int(absindex / self.nperpage)
            # self.putdbg( "__setIndex(%d, %d)" % (index, page) )
            self.__setIndex( index, page )


    def __setIndex( self, index, page ):
        if  page >= self.pages():
            page = self.pages() - 1
        if  page < 0:                   # also when there are no pages
            page = 0

        if self.__myPage != page:
            self.__myPage = page
            self.damaged()

        self.__fitpage()

        if  index < 0:
            index = 0
        elif index >= self.__myPageEnd:
            index = self.__myPageEnd - 1

        self.__myIndex = index
        absindex = self.getAbsoluteIndex(index)
        # Not getEntry(-1) for an empty page: that's the last entry.
        entry = self.getEntry(absindex) if absindex >= 0 else None
        if entry and hasattr(self.__myContent, 'setCurrent'):
            self.__myContent.setCurrent(entry)


    def damaged( self ):
        self.__myDamage = True


    def notdamaged( self ):
        self.__myDamage = False


    def delayRefresh( self ):
        self.__myNoRedraw = True


    def __drawTop( self ):
        global _window
        if self.__myContent is None:
            self.error("No Content.")
            return

        try:
            head = getattr(self.__myContent, 'title')
        except:
            head = "Content[%d]:" % len(self.__myContent)

        showtime = time.strftime("%a %b %d %H:%M", time.localtime())

        (h, w) = _window.getmaxyx()

        # hostname:path, like an scp target. A long path is cut on the
        # left, but the host always shows.
        prefix  = _hostname() + ":"
        head = tildepath(head)
        room = w - len(prefix) - len(showtime) - 2
        head = symbols.clipleft(head, room)

        self.putyx(0, 0, "%s%s" % (prefix, head))

        self.putyx(0, w - len(showtime), showtime)
        if self.pages() > 1:
            self.putyx(1, 0, symbols.pageline(self.page(), self.pages()))

        elif self.pages() == 0:
            self.putyx(1, 0, symbols.S.empty)


    def redraw( self ):
        global _window
        if self.__myModified:
            self.__fitnew()

        if self.__myDamage:
            _window.clear()
            self.__myDamage = False
            # self.putmsg("[%d x %d x %d] %d/page, end=%d\n" % (self.rows(), self.cols(), self.pages(), self.nperpage, self.__myPageEnd))

        self.__myLost = False
        self.__drawTop()

        colw = self.__myColWidth
        ncol = self.cols()
        nrow = self.rows()
        nperpage = (ncol * nrow)
        i = self.__myPage * nperpage

        try:
            n = len( self.__myContent )
        except TypeError:
            n = 0

        curyx = (2, 1)
        if self.__myRows is not None:
            curyx = self.__drawRows(n) or curyx
        else:
            for col in range(ncol):
                x = col*colw
                for row in range(nrow):
                    if i < 0  or  i >= n:
                        break

                    y = row+2

                    entry = self.__myContent[i]
                    if hasattr(entry, 'current'):
                        iscurrent = entry.current()
                    else:
                        iscurrent = ((i % self.__myPageEnd) == self.__myIndex)
                    curyx = self.__drawEntry(entry, iscurrent, y, x, colw) or curyx
                    i += 1

                if i >= n:
                    break

        self.__drawBottomSeparator(n, nrow)
        self.__myStale = False

        if self.__myMessage is not None:
            self.putmsg(self.__myMessage)
            self.__myMessage = None

        self.__myCursor = curyx
        self.reposition()


    def __drawEntry( self, entry, iscurrent, y, x, colw ):
        """Draw one name; returns where the cursor goes if it's current."""
        if iscurrent:
            if hasattr(entry, 'prefix') and hasattr(entry, 'text'):
                prefix = entry.prefix()
                lp = len(prefix)
                self.putyx(y, x, prefix)
                self.bold(symbols.clip(entry.text, colw - lp))
                return (y, x+lp-1)
            s = symbols.clip(str(entry), colw)
            self.highlight(y, x, s)
            return (y, x)
        self.putyx(y, x, symbols.clip(str(entry), colw))
        return None


    def __drawBottomSeparator( self, n, nrow ):
        """When everything fits on one page, draw a separator under the
        listing (if there's room above the message line) and note its row
        for shell commands."""
        global _window
        (h, w) = _window.getmaxyx()
        self.__myListEnd = None
        if n == 0 or self.pages() != 1:
            return
        if self.__myRows is not None:
            used = len(self.__myRows.pages[0].lines)
        else:
            used = min(n, nrow)
        y = 2 + used
        if y >= h - 2:
            return
        try:
            _window.addstr(y, 0, symbols.S.rule * (w - 1), curses.A_DIM)
        except curses.error:
            return
        self.__myListEnd = y


    def __drawRows( self, n ):
        """Draw this page of the sectioned layout; returns the cursor position."""
        global _window
        (h, w) = _window.getmaxyx()
        pages = self.__myRows.pages
        if not (0 <= self.__myPage < len(pages)):
            return None
        current = self.getCurrentIndex()
        curyx = None
        for (k, line) in enumerate(pages[self.__myPage].lines):
            y = k + 2
            if line is layout.BORDER:
                try:
                    _window.addstr(y, 0, symbols.S.rule * (w - 1), curses.A_DIM)
                except curses.error:
                    pass
                continue
            for i in line.indexes():
                if i >= n:
                    break
                entry = self.__myContent[i]
                if hasattr(entry, 'current'):
                    iscurrent = entry.current()
                else:
                    iscurrent = (i == current)
                curyx = self.__drawEntry(entry, iscurrent, y, line.x(i), line.colw) or curyx
        return curyx


    def reposition( self ):
        global _window
        # self.puthead('curyx: %d, %d' % self.__myCursor)
        # Bug: moving to cursor position doesn't work right unless
        # it thinks we're not there already...
        _window.move( self.__myCursor[0], self.__myCursor[1] )
        _window.refresh()


    def stop( self ):
        self.__myRunning = False


    def setWindow( self, window ):
        global _window
        if window:
            _window = window
            (h, w) = _window.getmaxyx()
            DEBUG(f'setWindow: {h}, {w}')
            # WHY DID I DO THIS?
            # This was to give myself all the attributes of the curses window object.
            # This doesn't seem to work any longer: self.__copyAttrs( window )
            self.pushraw()
        else:
            self.pop()
            # WHY DID I DO THIS? self.__removeAttrs( _window )


    def __run( self, window, callback ):
        self.setWindow( window )
        self.runInputLoop( callback )


    def runInputLoop( self, callback ):
        self.__myRunning = True
        ch = "start"

        self.onStart()
        # Always refit on startup because of window resizes
        self.__fitnew()

        while self.__myRunning:
            noredraw = self.__myNoRedraw
            if not noredraw:
                self.redraw()

            ch = self.read()
            self.__myNoRedraw = False

            if ch  and  callable( callback ):
                self.__myRunning = callback( ch, noredraw )

            if noredraw:
                # self.cmdline()
                # self.puthead()

                # if we did a no-redraw input (usually from a
                # Hit Return to continue message), assume the screen
                # is in a damaged state...
                self.damaged()

        self.pop()
        self.setWindow( None )


    # Virtual initialization method
    def onStart( self ):
        global _window
        _window.idlok(True)
        

    def testinput( self, key, noredraw ):
        global _window

        if key == 'q' or key == ord('q'):
            return False

        (h, w) = _window.getmaxyx()
        if key:
            _window.move(h-2, 0)
            _window.clrtoeol()
            self.put('%d x %d' % _window.getmaxyx())

            _window.move(h-1, 0)
            _window.clrtoeol()

            if isinstance(key, str) and len(key) > 0:
                self.put('%s [%s] [%d]' % (str(type(key)), key, ord(key[0])))
                self.highlight(h-1, w/2, key)
            
                if ord(key[0]) == curses.ascii.FF:
                    self.damaged()
            elif isinstance(key, int):
                self.put('Got: %c type: %s [%d]' % ( key, str(type(key)), key))
                if key == curses.ascii.FF:
                    self.damaged()

        return True


    def oldwraprun( self, callback ):
        wrapper( self.__run, callback )


#===========================================================================

def runtest():
    spyscreen = screen()
    spyscreen.setContent(dir(spyscreen)) # Dummy content
    spyscreen.oldwraprun( spyscreen.testinput )


if __name__ == '__main__':
    etype  = None
    evalue = None
    result = None
    ouch = False
    try:
        result = runtest()
    except:
        (etype, evalue, tb) = sys.exc_info()[:3]
        ouch = True

    if ouch:
        import traceback
        print( "\nException Thrown: ", etype, evalue )
        traceback.print_tb(tb)
    else:
        print( "Exit: ", result )

    sys.stdout.flush()
