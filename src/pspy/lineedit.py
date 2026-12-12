# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

"""Line editing with history, in the style of the original spy's led.c.

LineEditor holds the text being edited and handles one key at a time.
It does no drawing and no curses screen work, so it can be tested on its
own; screen.py draws it and listeditor.py uses it for the history list.

Typing starts in insert mode:
    printable keys      insert
    Backspace           delete before the cursor (on an empty line: cancel)
    Delete              delete under the cursor
    Left/Right, Home/End, ^A/^E     move
    ^W / ^U / ^K        delete word before / to start / to end
    Up/Down, ^P/^N      older / newer history entry
    Tab / Shift-Tab     next / previous completion, if the prompt has a
                        completer (after the last match, back to what
                        was typed)
    Return              accept
    Escape              command mode (on an empty line: recall the most
                        recent history entry in command mode, or cancel
                        if there is no history)
    ^C                  cancel, in any mode
    ^L                  redraw, in any mode

Command mode is a subset of vi, with optional counts:
    h l Space Backspace 0 ^ $ w W b B e E f F t T ; ,      motions
    d{motion} c{motion} y{motion} dd cc yy D C x X s S      edit
    i a I A             insert
    r{char}  ~          replace character, toggle case (and ()[]{}-_)
    p P                 put the last deleted or yanked text
    u                   undo the last change (u again redoes it)
    U                   restore the line as it was when recalled
    k j - + Up Down ^P ^N       older / newer history entry
    [N]G                history entry N (1 is the most recent)
    / n N               search older entries for text / again / newer
    ?                   open the history list
    Return              accept
    Escape Q            cancel

Editing a recalled entry doesn't change the history: the editor works on
copies, and the caller adds the accepted text as the most recent entry.
"""

import curses, os

INSERT, COMMAND, SEARCH = "insert", "command", "search"

# Results of LineEditor.feed(). Anything else (None) means "keep going".
ACCEPT  = "accept"      # (ACCEPT, text)
CANCEL  = "cancel"      # (CANCEL,)
LIST    = "list"        # (LIST,)    open the history list
REDRAW  = "redraw"      # (REDRAW,)  redraw the screen

ESC     = "\x1b"
CTRL_C  = "\x03"
CTRL_L  = "\x0c"
ENTER   = { "\r", "\n", "<enter>" }
BACKSPACE = { "\x08", "\x7f", "<backspace>" }

_KEY_NAMES = {
    curses.KEY_LEFT      : "<left>",
    curses.KEY_RIGHT     : "<right>",
    curses.KEY_UP        : "<up>",
    curses.KEY_DOWN      : "<down>",
    curses.KEY_HOME      : "<home>",
    curses.KEY_END       : "<end>",
    curses.KEY_BACKSPACE : "<backspace>",
    curses.KEY_DC        : "<del>",
    curses.KEY_ENTER     : "<enter>",
    curses.KEY_BTAB      : "<btab>",
}

TAB     = "\t"

_TOGGLE = { "(": ")", ")": "(", "[": "]", "]": "[", "{": "}", "}": "{",
            "-": "_", "_": "-" }

_MAX_COUNT = 9999


def normalize_key( key ):
    """curses delivers a str (from get_wch) or an int; editor keys are
    one-character strings or "<name>" strings."""
    if isinstance(key, int):
        if key in _KEY_NAMES:
            return _KEY_NAMES[key]
        if 0 <= key < 256:
            return chr(key)
        return f"<{key}>"
    return key


# --- Filename completion ------------------------------------------------

def complete_path( text, dirs_only=False ):
    """Completer for a prompt whose whole input is one path (spaces
    allowed), e.g. the jump prompt. Completes the last component of text
    against the entries in its directory (relative paths are relative to
    the current directory; ~ and $VAR are expanded for the lookup but left
    as typed). Directories get a trailing "/". Hidden entries are offered
    only when the component starts with ".". Matching is case-sensitive,
    falling back to case-insensitive when nothing matches, since macOS
    file names usually are.

    Returns (start, matches) as LineEditor's completer must."""
    start = text.rfind("/") + 1
    (dirpart, base) = (text[:start], text[start:])
    where = os.path.expandvars(os.path.expanduser(dirpart)) if dirpart else "."
    try:
        names = os.listdir(where)
    except OSError:
        return (start, [])

    if not base.startswith("."):
        names = [ n for n in names if not n.startswith(".") ]

    def candidates( match ):
        result = []
        for name in sorted(names, key=str.lower):
            if not match(name):
                continue
            isdir = os.path.isdir(os.path.join(where, name))
            if isdir:
                result.append(name + "/")
            elif not dirs_only:
                result.append(name)
        return result

    matches = candidates(lambda n: n.startswith(base))
    if not matches:
        lower = base.lower()
        matches = candidates(lambda n: n.lower().startswith(lower))
    return (start, matches)


# Characters a file name needs escaped in a shell command. "%" is pspy's
# own: the command prompt replaces it with the picked files unless it's
# written "\%".
_SHELL_SPECIAL = set(" \t\n\\'\"$`&|;<>()*?[]{}#~!%")
_WORD_BREAKS   = set(";&|<>()=")
_CMD_BREAKS    = set(";&|(")        # the next word is a command
# Commands whose next word (after any options) is a command too.
_PREFIX_COMMANDS = { "sudo", "time", "nohup", "env", "exec", "nice",
                     "command", "builtin", "xargs", "caffeinate" }
# Built-ins of sh and csh that aren't also programs on $PATH.
_BUILTINS = { "alias", "bg", "cd", "dirs", "eval", "exec", "exit", "export",
              "fg", "jobs", "popd", "pushd", "rehash", "set", "setenv",
              "source", "ulimit", "umask", "unalias", "unset", "unsetenv" }

_path_cache = {}                    # $PATH directory -> (mtime, names)


def _executables( directory ):
    """Names of the executable files in directory, cached until its
    modification time changes."""
    try:
        mtime = os.stat(directory).st_mtime
    except OSError:
        return ()
    cached = _path_cache.get(directory)
    if cached and cached[0] == mtime:
        return cached[1]
    names = []
    try:
        with os.scandir(directory) as entries:
            for e in entries:
                try:
                    if e.is_file() and os.access(e.path, os.X_OK):
                        names.append(e.name)
                except OSError:
                    pass
    except OSError:
        pass
    _path_cache[directory] = (mtime, names)
    return names


def complete_command( text ):
    """Command names starting with text: the executables on $PATH and the
    shell built-ins, sorted and without duplicates. Hidden names only when
    text starts with "."; case-insensitive when nothing matches exactly."""
    names = set(_BUILTINS)
    for d in os.environ.get("PATH", "").split(os.pathsep):
        names.update(_executables(d or "."))
    if not text.startswith("."):
        names = { n for n in names if not n.startswith(".") }
    matches = [ n for n in names if n.startswith(text) ]
    if not matches:
        lower = text.lower()
        matches = [ n for n in names if n.lower().startswith(lower) ]
    return sorted(matches, key=lambda n: (n.lower(), n))


def _shell_escape( name, quote ):
    """name escaped for the quoting context quote (None, "'" or '"')."""
    if quote == "'":
        return name.replace("'", "'\\''").replace("%", "\\%")
    if quote == '"':
        return "".join("\\" + c if c in '"\\$`%' else c for c in name)
    return "".join("\\" + c if c in _SHELL_SPECIAL else c for c in name)


def complete_shell_word( text ):
    """Completer for the shell command prompt. Completes the file name in
    the last word of text (words end at unquoted blanks and at ; & | < >
    ( ) =), reading the word as the shell would: quotes and backslashes
    are removed for the lookup, which complete_path() does. Matches are
    escaped to suit where the name starts: backslashes outside quotes,
    or inside the quote that's open there, which a file (not a directory,
    so Tab can carry on into it) then closes.

    A word in command position (first on the line, or after ; & | or (,
    or after sudo, env and the like) with no "/" in it completes to a
    command name from $PATH instead, see complete_command().

    Returns (start, matches) as LineEditor's completer must."""
    start = 0
    chars, raws, quotes = [], [], []    # the word unquoted; each char's
                                        # index in text, and its quoting
    def add( c, i ):
        chars.append(c); raws.append(i); quotes.append(quote)

    is_cmd = True           # the word being read is in command position
    after_prefix = False    # ...because it follows sudo, env and the like
    quote = None
    i = 0
    while i < len(text):
        c = text[i]
        nxt = text[i+1] if i + 1 < len(text) else ""
        if quote == "'":
            if c == "'":
                quote = None
            elif c == "\\" and nxt == "%":
                add(nxt, i + 1); i += 1
            else:
                add(c, i)
        elif quote == '"':
            if c == '"':
                quote = None
            elif c == "\\" and nxt and nxt in '"\\$`%\n':
                add(nxt, i + 1); i += 1
            else:
                add(c, i)
        elif c == "\\":
            if nxt:
                add(nxt, i + 1); i += 1
        elif c in "'\"":
            quote = c
        elif c.isspace() or c in _WORD_BREAKS:
            if chars:
                word = "".join(chars)
                if is_cmd and word in _PREFIX_COMMANDS:
                    after_prefix = True
                elif not (is_cmd and after_prefix and word.startswith("-")):
                    is_cmd = after_prefix = False
            if c in _CMD_BREAKS and not (c == "&" and i and text[i-1] in "<>"):
                is_cmd, after_prefix = True, False
            elif not c.isspace():
                is_cmd = after_prefix = False
            start = i + 1
            chars, raws, quotes = [], [], []
        else:
            add(c, i)
        i += 1

    word = "".join(chars)
    if is_cmd and word and "/" not in word and word[0] not in "~$":
        return (start, [ _shell_escape(m, None) for m in complete_command(word) ])

    (cstart, matches) = complete_path(word)
    # Replace from just after the "/" that ends the directory part (or
    # from the start of the word), in the quoting in force there.
    if cstart:
        (start, quote) = (raws[cstart-1] + 1, quotes[cstart-1])
    else:
        quote = None

    result = []
    for m in matches:
        s = _shell_escape(m, quote)
        if quote and not m.endswith("/"):
            s += quote
        result.append(s)
    return (start, result)


# --- Word motions (vi's definitions) ------------------------------------

def _kind( c, big ):
    # 0 for blanks; otherwise words are runs of the same kind.
    if c.isspace():
        return 0
    if big or c.isalnum() or c == "_":
        return 1
    return 2


def next_word_start( s, i, big=False ):
    n = len(s)
    if i >= n:
        return n
    k = _kind(s[i], big)
    j = i
    if k:
        while j < n and _kind(s[j], big) == k:
            j += 1
    while j < n and s[j].isspace():
        j += 1
    return j


def prev_word_start( s, i, big=False ):
    j = i
    while j > 0 and s[j-1].isspace():
        j -= 1
    if j == 0:
        return 0
    k = _kind(s[j-1], big)
    while j > 0 and _kind(s[j-1], big) == k:
        j -= 1
    return j


def word_end( s, i, big=False ):
    n = len(s)
    j = i + 1
    while j < n and s[j].isspace():
        j += 1
    if j >= n:
        return max(n - 1, i)
    k = _kind(s[j], big)
    while j + 1 < n and _kind(s[j+1], big) == k:
        j += 1
    return j


def _first_nonblank( s ):
    return len(s) - len(s.lstrip())


# --- Fitting a long line into a narrow space ---------------------------

def fit_line( text, cursor, width, offset=0 ):
    """Scroll text sideways so the cursor stays visible in width columns.
    offset is the previous first visible character, so the view only
    moves when it has to. Returns (visible, cursor_column, offset).
    "<" and ">" replace the edge characters when text is hidden there."""
    width = max(width, 4)
    if len(text) < width:
        return text, cursor, 0
    # Keep the cursor off the edge columns, where the markers go.
    if cursor < offset + 1:
        offset = cursor - 1
    if cursor > offset + width - 2:
        offset = cursor - width + 2
    offset = max(0, min(offset, len(text) - width + 2))
    visible = text[offset : offset + width]
    if offset > 0:
        visible = "<" + visible[1:]
    if offset + width < len(text):
        visible = visible[:-1] + ">"
    return visible, cursor - offset, offset


# --- History references for the command prompt -------------------------

def expand_history_ref( text, history ):
    """csh-style history references, as the original spy accepted at its
    command prompt. history is oldest first.

        !! rest     the most recent command, followed by rest
        ! rest      the same
        !N rest     command N (1 is the most recent), followed by rest
        !text       the most recent command starting with text

    Returns text unchanged if it isn't a reference. Raises ValueError
    with a message if the reference matches nothing."""
    if not text.startswith("!"):
        return text

    rest = text[1:]
    if rest == "" or rest[0] in "! \t":
        if rest.startswith("!"):
            rest = rest[1:]
        if not history:
            raise ValueError("No commands in history.")
        return history[-1] + rest

    digits = len(rest) - len(rest.lstrip("0123456789"))
    if digits and (digits == len(rest) or rest[digits].isspace()):
        n = int(rest[:digits])
        if not 1 <= n <= len(history):
            raise ValueError(f"!{n}: no such command in history.")
        return history[-n] + rest[digits:]

    for cmd in reversed(history):
        if cmd.startswith(rest):
            return cmd
    raise ValueError(f"!{rest}: not found in history.")


# --- The editor ---------------------------------------------------------

class LineEditor:
    def __init__( self, text="", history=(), list_mode=False, completer=None ):
        """history is oldest first. In list_mode (the history list) there
        is no new line to edit: the editor starts on the most recent entry,
        in command mode, and can't move past it.

        completer(text) is given the text before the cursor and returns
        (start, matches): the fragment text[start:] is replaced by each
        match in turn as Tab is pressed."""
        self.history = [ str(h) for h in history ]
        self._originals = self.history + [ text ]
        self.lines = list(self._originals)      # working copies
        self.index = len(self.history)          # the new line
        self.text = text
        self.cursor = len(text)
        self.mode = INSERT
        self.list_mode = list_mode

        self.register = ""          # last deleted or yanked text
        self.message = None         # for the caller to show, e.g. not found
        self.bell = False           # for the caller to beep

        self._undo = None           # (text, cursor) before the last change
        self._undo_pending = True   # save undo on the next insert-mode change
        self._count = ""
        self._op = None             # pending operator: d c y
        self._op_count = 1
        self._await = None          # command waiting for a character: f F t T r
        self._last_find = None      # (command, char) for ; and ,
        self._search_text = ""
        self._last_search = None
        self.completer = completer
        self._completion = None     # see _complete()

        if list_mode:
            if self.history:
                self.goto(len(self.history) - 1)
            self.mode = COMMAND
            self._clamp()

    # -- Public ---------------------------------------------------------

    @property
    def number( self ):
        """History number of the line being edited: 1 is the most recent
        entry, 0 the new line."""
        return len(self.history) - self.index

    def view( self ):
        """(prefix, text, cursor) for drawing. In search mode this is the
        search text being typed."""
        if self.mode == SEARCH:
            return ("/", self._search_text, len(self._search_text))
        return ("", self.text, self.cursor)

    def feed( self, key ):
        """Handle one key. Returns None to keep editing, or a tuple whose
        first item is ACCEPT, CANCEL, LIST or REDRAW."""
        key = normalize_key(key)
        self.bell = False
        self.message = None

        if key not in (TAB, "<btab>"):
            self._completion = None
        if key == CTRL_C:
            return (CANCEL,)
        if key == CTRL_L:
            return (REDRAW,)
        if self.mode == SEARCH:
            return self._search_key(key)
        if self.mode == INSERT:
            return self._insert_key(key)
        return self._command_key(key)

    def goto( self, index ):
        """Load another line (history entry) for editing, keeping any edits
        made to the current one until the editor is finished."""
        last = len(self.lines) - (2 if self.list_mode else 1)
        if not 0 <= index <= last or index == self.index:
            return False
        self.lines[self.index] = self.text
        self.index = index
        self.text = self.lines[index]
        # Like bash/zsh vi mode: at the end for typing more, at the start
        # in command mode, where w, cw and friends are useful.
        self.cursor = len(self.text) if self.mode == INSERT else 0
        self._undo = None
        self._undo_pending = True
        self._clamp()
        return True

    # -- Helpers --------------------------------------------------------

    def _ring( self ):
        self.bell = True
        self._count = ""
        self._op = None
        self._await = None

    def _clamp( self ):
        if self.mode == INSERT:
            self.cursor = max(0, min(self.cursor, len(self.text)))
        else:
            self.cursor = max(0, min(self.cursor, len(self.text) - 1))

    def _save_undo( self ):
        self._undo = (self.text, self.cursor)
        self._undo_pending = False

    def _set( self, text, cursor ):
        self.text = text
        self.cursor = cursor
        self._clamp()

    def _take_count( self ):
        n = min(int(self._count or 1), _MAX_COUNT)
        self._count = ""
        return n

    def _enter_insert( self, cursor ):
        self.mode = INSERT
        self.cursor = cursor
        self._clamp()

    def _history( self, step ):
        if not self.goto(self.index + step):
            self._ring()

    def _accept( self ):
        return (ACCEPT, self.text)

    # -- Completion -----------------------------------------------------

    def _complete( self, step ):
        """Replace the fragment before the cursor with the next (step +1)
        or previous (-1) match. Matches cycle, with what was typed as a
        stop between the last match and the first. A single match ends
        the cycle, so the next Tab completes from there (e.g. inside a
        directory just completed)."""
        state = self._completion
        if state is None:
            try:
                (start, matches) = self.completer(self.text[:self.cursor])
            except Exception as e:
                self.message = "Completion failed: %s" % e
                return self._ring()
            matches = list(matches)
            if not matches:
                self.message = "No match."
                return self._ring()
            typed = self.text[start:self.cursor]
            # Positions 0..n-1 are the matches; n is what was typed.
            state = { "start": start, "typed": typed, "tail": self.text[self.cursor:],
                      "matches": matches, "i": len(matches) }
            self._insert_change()

        n = len(state["matches"])
        i = state["i"] = (state["i"] + step) % (n + 1)

        fragment = state["matches"][i] if i < n else state["typed"]
        head = self.text[:state["start"]]
        self._set(head + fragment + state["tail"], len(head) + len(fragment))

        if n == 1:
            self._completion = None
            self._undo_pending = True
        else:
            self._completion = state
            self.message = ("%d of %d" % (i + 1, n)) if i < n else "%d matches" % n
        return None

    # -- Insert mode ----------------------------------------------------

    def _insert_change( self ):
        if self._undo_pending:
            self._save_undo()

    def _insert_key( self, key ):
        t, c = self.text, self.cursor

        if key in ENTER:
            return self._accept()

        if key == ESC:
            if not t and self.index == len(self.history) and not self.list_mode:
                if not self.history:
                    return (CANCEL,)
                self.mode = COMMAND
                self.goto(self.index - 1)
                return None
            self.mode = COMMAND
            self.cursor = c - 1
            self._clamp()
            return None

        if key in (TAB, "<btab>") and self.completer is not None:
            self._complete(-1 if key == "<btab>" else +1)
            return None

        if key in BACKSPACE:
            if not t and not self.list_mode:
                return (CANCEL,)
            if c == 0:
                return self._ring()
            self._insert_change()
            self._set(t[:c-1] + t[c:], c - 1)
        elif key == "<del>":
            if c >= len(t):
                return self._ring()
            self._insert_change()
            self._set(t[:c] + t[c+1:], c)
        elif key in ("<left>", "\x02"):                     # ^B
            if c == 0:
                return self._ring()
            self.cursor = c - 1
        elif key in ("<right>", "\x06"):                    # ^F
            if c >= len(t):
                return self._ring()
            self.cursor = c + 1
        elif key in ("<home>", "\x01"):
            self.cursor = 0
        elif key in ("<end>", "\x05"):
            self.cursor = len(t)
        elif key == "\x17":                                 # ^W
            start = prev_word_start(t, c, big=True)
            if start == c:
                return self._ring()
            self._insert_change()
            self.register = t[start:c]
            self._set(t[:start] + t[c:], start)
        elif key == "\x15":                                 # ^U
            if c:
                self._insert_change()
                self.register = t[:c]
                self._set(t[c:], 0)
        elif key == "\x0b":                                 # ^K
            if c < len(t):
                self._insert_change()
                self.register = t[c:]
                self._set(t[:c], c)
        elif key in ("<up>", "\x10"):
            self._history(-1)
        elif key in ("<down>", "\x0e"):
            self._history(+1)
        elif len(key) == 1 and key.isprintable():
            self._insert_change()
            self._set(t[:c] + key + t[c:], c + 1)
        else:
            self._ring()
        return None

    # -- Search mode (typing after /) -----------------------------------

    def _search_key( self, key ):
        if key in ENTER:
            self.mode = COMMAND
            text = self._search_text or self._last_search
            if not text:
                self.message = "No previous search."
                return self._ring()
            self._last_search = text
            self._search(text, -1)
        elif key == ESC:
            self.mode = COMMAND
        elif key in BACKSPACE:
            if not self._search_text:
                self.mode = COMMAND
            self._search_text = self._search_text[:-1]
        elif len(key) == 1 and key.isprintable():
            self._search_text += key
        else:
            self._ring()
        return None

    def _search( self, text, direction ):
        # Older entries first (direction -1), wrapping round.
        count = len(self.lines) - (1 if self.list_mode else 0)
        for step in range(1, count + 1):
            i = (self.index + direction * step) % count
            pos = self.lines[i].find(text) if i != self.index else -1
            if pos >= 0:
                self.goto(i)
                self.cursor = pos
                self._clamp()
                return
        if text in self.text:
            self.cursor = self.text.find(text)
            self._clamp()
            return
        self.message = f"'{text}' not found."
        self._ring()

    # -- Command mode ---------------------------------------------------

    _MOTIONS = set("hl 0^$wWbBeE;,") | { "<left>", "<right>", "<home>",
                                         "<end>" } | BACKSPACE

    def _command_key( self, key ):
        if self._await:
            cmd, self._await = self._await, None
            if len(key) != 1 or not key.isprintable():
                return self._ring()
            if cmd == "r":
                return self._replace(key)
            self._last_find = (cmd, key)
            return self._motion(cmd, key)

        if len(key) == 1 and key.isdigit() and (key != "0" or self._count):
            self._count += key
            return None

        if key in ("f", "F", "t", "T") or (key == "r" and not self._op):
            self._await = key
            return None

        if self._op:
            if key == self._op:
                return self._line_op()
            if key in self._MOTIONS:
                return self._motion(key)
            return self._ring()

        if key in ("d", "c", "y"):
            self._op = key
            self._op_count = self._take_count()
            return None

        if key in self._MOTIONS:
            return self._motion(key)

        return self._command(key)

    def _command( self, key ):
        t, c = self.text, self.cursor

        if key in ENTER:
            return self._accept()
        if key in (ESC, "Q"):
            return (CANCEL,)
        if key == "?":
            return (LIST,) if not self.list_mode else self._ring()

        # Shorthands for an operator and a motion:
        shorthand = { "x": ("d", "l"), "X": ("d", "h"), "D": ("d", "$"),
                      "C": ("c", "$"), "s": ("c", "l") }
        if key in shorthand:
            if not t:
                return self._ring()
            self._op, motion = shorthand[key]
            self._op_count = 1
            return self._motion(motion)
        if key == "S":
            self._op = "c"
            return self._line_op()

        n = self._take_count()
        if key == "i":
            self._save_undo()
            self._enter_insert(c)
        elif key == "a":
            self._save_undo()
            self._enter_insert(c + 1 if t else 0)
        elif key == "I":
            self._save_undo()
            self._enter_insert(_first_nonblank(t))
        elif key == "A":
            self._save_undo()
            self._enter_insert(len(t))
        elif key == "~":
            if not t:
                return self._ring()
            self._save_undo()
            chars = list(t)
            for i in range(c, min(c + n, len(t))):
                ch = chars[i]
                chars[i] = _TOGGLE.get(ch, ch.swapcase())
            self._set("".join(chars), min(c + n, len(t) - 1))
        elif key in ("p", "P"):
            if not self.register:
                return self._ring()
            self._save_undo()
            at = c + 1 if key == "p" and t else c
            put = self.register * n
            self._set(t[:at] + put + t[at:], at + len(put) - 1)
        elif key == "u":
            if self._undo is None:
                return self._ring()
            undo = self._undo
            self._undo = (t, c)
            self._set(*undo)
        elif key == "U":
            self._save_undo()
            self._set(self._originals[self.index], 0)
        elif key in ("k", "-", "<up>", "\x10"):
            self._history(-n)
        elif key in ("j", "+", "<down>", "\x0e"):
            self._history(+n)
        elif key == "G":
            if not self.goto(len(self.history) - n):
                self._ring()
        elif key == "/":
            self.mode = SEARCH
            self._search_text = ""
        elif key in ("n", "N"):
            if not self._last_search:
                self.message = "No previous search."
                return self._ring()
            self._search(self._last_search, -1 if key == "n" else +1)
        else:
            self._ring()
        return None

    def _replace( self, ch ):
        if not self.text:
            return self._ring()
        self._count = ""
        self._save_undo()
        c = self.cursor
        self._set(self.text[:c] + ch + self.text[c+1:], c)

    def _target( self, key, n, ch=None ):
        """Where motion key takes the cursor, repeated n times.
        Returns (position, inclusive) or None if it can't move."""
        t, c = self.text, self.cursor
        last = max(len(t) - 1, 0)

        if key in ("h", "<left>") or key in BACKSPACE:
            return (max(0, c - n), False) if c > 0 else None
        if key in ("l", " ", "<right>"):
            if self._op:
                return (min(len(t), c + n), False) if c < len(t) else None
            return (min(last, c + n), False) if c < last else None
        if key in ("0", "<home>"):
            return (0, False)
        if key == "^":
            return (_first_nonblank(t), False)
        if key in ("$", "<end>"):
            return (last, True) if t else None

        if key in ("w", "W"):
            big = key == "W"
            if self._op == "c" and c < len(t) and not t[c].isspace():
                # vi: cw changes to the end of the word, like ce
                pos = c - 1
                for _ in range(n):
                    pos = word_end(t, pos, big)
                return (pos, True)
            pos = c
            for _ in range(n):
                pos = next_word_start(t, pos, big)
            if not self._op:
                pos = min(pos, last)
            return (pos, False) if pos != c else None
        if key in ("b", "B"):
            pos = c
            for _ in range(n):
                pos = prev_word_start(t, pos, key == "B")
            return (pos, False) if pos != c else None
        if key in ("e", "E"):
            pos = c
            for _ in range(n):
                pos = word_end(t, pos, key == "E")
            return (pos, True) if pos != c or self._op else None

        if key in (";", ","):
            if not self._last_find:
                return None
            cmd, ch = self._last_find
            if key == ",":
                cmd = { "f": "F", "F": "f", "t": "T", "T": "t" }[cmd]
            key = cmd
        if key in ("f", "t"):
            pos = c
            for _ in range(n):
                pos = t.find(ch, pos + 1)
                if pos < 0:
                    return None
            return (pos - 1 if key == "t" else pos, True)
        if key in ("F", "T"):
            pos = c
            for _ in range(n):
                pos = t.rfind(ch, 0, pos)
                if pos < 0:
                    return None
            return (pos + 1 if key == "T" else pos, False)
        return None

    def _motion( self, key, ch=None ):
        n = self._take_count() * (self._op_count if self._op else 1)
        target = self._target(key, n, ch)
        if target is None:
            return self._ring()
        pos, inclusive = target

        if not self._op:
            self.cursor = pos
            self._clamp()
            return None

        start, end = sorted((self.cursor, pos))
        if inclusive:
            end += 1
        self._apply(start, min(end, len(self.text)))
        return None

    def _apply( self, start, end ):
        op, self._op = self._op, None
        t = self.text
        self.register = t[start:end] or self.register
        if op == "y":
            self.cursor = start
            self._clamp()
            return
        self._save_undo()
        if op == "c":
            self.text = t[:start] + t[end:]
            self._enter_insert(start)
        else:
            self._set(t[:start] + t[end:], start)

    def _line_op( self ):
        self._count = ""
        self._op_count = 1
        self.cursor = 0
        self._apply(0, len(self.text))
        return None
