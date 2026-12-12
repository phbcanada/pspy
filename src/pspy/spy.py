# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

import errno, signal, os, json, shlex, subprocess, sys, shutil, time, curses, curses.ascii
from collections import OrderedDict

from .directory import *
from .listeditor import *
from .lineedit import LineEditor, complete_path, complete_shell_word, expand_history_ref
from .danger import is_destructive
from . import config as pspyconfig, paths, symbols

_dbg = None

def ENABLEDEBUG():
    global _dbg
    _dbg = open(".SPY.txt", "w")

def DEBUG(string):
    global _dbg
    if _dbg is not None: _dbg.write( string )

_maxHistoryLength = 100
# How many recently visited directories keep their picks and cursor.
_maxVisitedDirs = 100
# Where pspy keeps its history, taken files and trash: see paths.py.
_pspyDir  = paths.state_dir
_takeDir  = paths.take_dir
_trashDir = paths.trash_dir


def printnow(*args):
    for s in args:
        if s is not None:
            sys.stdout.write( str(s) )
    sys.stdout.flush()


# Old version subclassed the screen class but this was totally confusing.
# Now making the screen class an instance variable inside "spy".

def _moveLink( link, target ):
    """Move the symlink link (not what it points to) to target, replacing
    a file or link already there. Across filesystems, where rename can't
    work, the link is recreated at target and the original removed."""
    if os.path.islink(target) or os.path.isfile(target):
        os.unlink(target)
    try:
        os.rename(link, target)
    except OSError as e:
        if e.errno != errno.EXDEV:
            raise
        os.symlink(os.readlink(link), target)
        os.unlink(link)


def _defaultOpener():
    """The program that opens a file in its desktop app: macOS `open`,
    elsewhere `xdg-open`, but only inside a desktop session: without one
    (over ssh, say) it can't reach a desktop and may run a terminal
    program out of sight. With none, pspy says it can't display the file."""
    if sys.platform == "darwin":
        return "/usr/bin/open"
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return ""
    return shutil.which("xdg-open") or ""

def _defaultVisual():
    """Text files open in their desktop app on macOS; elsewhere Enter
    uses $EDITOR in the terminal, which works over ssh too."""
    return "/usr/bin/open" if sys.platform == "darwin" else ""

def _defaultEditor():
    for name in ("vim", "vi", "nano"):
        found = shutil.which(name)
        if found:
            return found
    return ""


class spy:
    def __init__( self, config=None ):
        # ENABLEDEBUG()

        self.__myScreen = None
        self.__myUser = "Unknown"
        self.__myStarted = False
        self.__myJumpHistory = []
        self.__myCommandHistory = []
        # Directories visited by any means (Enter, "..", jump), most recent
        # last, so coming back to one finds its picks where they were.
        self.__myVisited = OrderedDict()
        self.__mySearchString = None
        self.__myRowLayout = False      # "C": the sectioned layout (layout.py)

        printnow( 'Maps...' )
        self.__initMaps( config )

        # Before any directory is listed, so the first listing obeys it.
        self.__loadSettings()

        printnow( 'Load Jumps...' )
        jumps = self.__loadHistory( "jump" )
        self.__myJumpHistory = [ directory(d) for d in jumps ]

        printnow( 'Load Commands...' )
        self.__myCommandHistory = self.__loadHistory( "cmd" )

        printnow( 'Start\n' )
        time.sleep(1)


    def __del__( self ):
        pass


    def __initMaps( self, config ):
        # What the key asked for, for "Can't display/edit ..." messages:
        # Enter falls back to displaying files it can't edit.
        self.__myAction = "display"

        self.__myDisplayMap = { \
            'directory'     : self.enterDirectory,
            'image'         : self.displayImage,
            'text'          : self.displayText,
            'application'   : self.application } 

        self.__myEditMap = { \
            # same as display: 'directory'  : self.enter,
            'text'      : self.openEditor } 

        self.__initBindings( config )


    def __initBindings( self, config ):
        # Key bindings: built-in defaults (config.DEFAULT_KEYS and
        # DEFAULT_SHELL) with the user's config.toml applied on top.
        # A key is a one-character string, or a curses.KEY_* int.
        keys, shell = pspyconfig.merged( config or pspyconfig.Config() )

        self.__myBindings = { curses.KEY_RESIZE : self.handleResize }
        self.__myAfterPauseKeys = set()

        for key, action in keys.items():
            self.__myBindings[key] = getattr(self, pspyconfig.ACTIONS[action])
            if action in pspyconfig.AFTER_PAUSE_ACTIONS:
                self.__myAfterPauseKeys.add(key)

        for key, binding in shell.items():
            self.__myBindings[key] = (lambda b=binding: self.runShellBinding(b))
            if binding.after_pause:
                self.__myAfterPauseKeys.add(key)


    def setScreen( self, window ):
        self.__myScreen = window
        window.rowLayout = self.__myRowLayout
        self.__readEnvironment()


    def __makePspyDir( self ):
        target = _pspyDir()
        try:
            os.makedirs(target)
        except:
            pass


    def __makeTrashDir( self ):
        target = _trashDir()
        try:
            os.makedirs(target)
        except:
            pass


    def __makeTakeDir( self ):
        target = _takeDir()
        try:
            os.makedirs(target)
        except:
            pass


    def __saveHistory( self, what, name ):
        assert( isinstance( name, str ) )
        self.__makePspyDir()

        target = os.path.join(_pspyDir(), name)
        try:
            tempname = target + '_temp'
            save = open( tempname, "w" )
            if save:
                ok = True
                try:
                    # print( "Saving %s to %s" % (name, target) )
                    json.dump(what, save, indent=2)
                except:
                    print( "Error saving %s history" % name )
                    self.__myScreen.traceback()
                    ok = False
                    return
                save.close()

                if ok:
                    os.rename( tempname, target )

        except IOError:
            print( "Can't save history file: %s" % target )


    # View settings kept between runs, in the state directory's
    # "settings" file (JSON). Missing or unreadable means the defaults.
    __kSettingsFile = "settings"

    def __loadSettings( self ):
        try:
            with open(os.path.join(_pspyDir(), self.__kSettingsFile)) as f:
                settings = json.load(f)
        except (OSError, ValueError):
            return
        if not isinstance(settings, dict):
            return
        if isinstance(settings.get("showHidden"), bool):
            directory.showHidden = settings["showHidden"]
        if isinstance(settings.get("rowLayout"), bool):
            self.__myRowLayout = settings["rowLayout"]


    def __saveSettings( self ):
        """Write the settings now, so they're kept even if pspy is killed.
        Returns an error string, or None."""
        self.__makePspyDir()
        target = os.path.join(_pspyDir(), self.__kSettingsFile)
        try:
            with open(target + "_temp", "w") as f:
                json.dump({ "showHidden": directory.showHidden,
                            "rowLayout": self.__myRowLayout }, f, indent=2)
            os.replace(target + "_temp", target)
        except OSError as e:
            return e.strerror or str(e)
        return None


    def __loadHistory( self, name ):
        assert( isinstance( name, str ) )
        target = os.path.join(_pspyDir(), name)

        result = []
        try:
            history = open( target, "r" )
            if history:
                try:
                    result = json.load(history);
                except:
                    printnow( "Error loading %s history\n" % name )
                    time.sleep(2)
                history.close()
        except IOError:
            pass

        return result


    def runExternalArgv( self, cmd, argv, hint="" ):
        # To do: set environment variables: CURRENT, PICKED
        # The program takes over the terminal and the screen is redrawn
        # after, so any complaint is deferred to show once that's done.
        result = None
        if cmd:
            if not shutil.which( cmd ):
                self.__myScreen.defermsg("Cannot run %s: not found%s" % (cmd, hint))
                self.__myScreen.damaged()
                return 127
            result = self.__myScreen.spawnArgv( [cmd] + argv )
            self.checkContent()
            self.__myScreen.damaged()
            if result == 127:
                self.__myScreen.defermsg("Cannot run %s%s" % (cmd, hint))
            elif result:
                self.__myScreen.defermsg("%s exited with status %d"
                        % (os.path.basename(cmd), result))

        return result


    def runExternalCommand( self, cmd, echo, env=None ):
        # To do: set environment variables: CURRENT, PICKED
        result = None
        if cmd:
            result = self.__myScreen.spawnCommand( cmd, True, echo, env )
            self.checkContent()
            self.__myScreen.damaged()

        return result


    #=========================================================================
    # File classification methods. These method names match the classification
    # strings returned by the directory entries:

    def displayImage( self, args ):
        if not self.IMAGEVIEW:
            return self.application( args )

        self.__myScreen.tobottomline()
        self.__myScreen.refresh()
        # Quoted args:
        # self.runExternalArgv( self.IMAGEVIEW, [x.arg() for x in args] )
        self.runExternalArgv( self.IMAGEVIEW, [x.gettext() for x in args],
                " (set $IMAGEVIEW)" )
        return True


    def displayText( self, args ):
        DEBUG(f'displayText: {str(args)}')
        if not self.PAGER:
            return self.unknown( args )

        self.__myScreen.tobottomline()
        self.__myScreen.refresh()
        # Quoted args:
        # self.runExternalArgv( self.PAGER, [x.arg() for x in args] )
        self.runExternalArgv( self.PAGER, [x.gettext() for x in args],
                " (set $PAGER)" )
        return True


    def directory( self, args ):
        return self.setDirectory( args )


    def unknown( self, args ):
        # Key handlers return False only to quit pspy.
        name = args[0].gettext() + (" ..." if len(args) > 1 else "")
        self.__myScreen.putmsg("Can't %s %s" % (self.__myAction, name))
        self.__myScreen.reposition()
        return True


    def notfile( self, args ):
        return self.unknown( args )


    def application( self, args ):
        name = args[0].gettext() + (" ..." if len(args) > 1 else "")
        if not self.LAUNCHER:
            return self.unknown( args )

        # The launcher (macOS `open`) hands the file to a desktop app and
        # returns at once, so run it without leaving curses and show any
        # complaint, e.g. no app knows how to open the file.
        argv = [self.LAUNCHER] + [x.gettext() for x in args]
        try:
            result = subprocess.run( argv, stdin=subprocess.DEVNULL,
                    capture_output=True, text=True, errors="replace" )
        except OSError as e:
            self.__myScreen.putmsg("Cannot run %s: %s" % (self.LAUNCHER, e.strerror))
            self.__myScreen.reposition()
            return True
        if result.returncode != 0:
            lines = (result.stderr or result.stdout).strip().splitlines()
            why = lines[0] if lines else "exit status %d" % result.returncode
            if why.startswith("No application knows how to open"):
                why = "No application knows how to open %s" % args[0].gettext()
            self.__myScreen.putmsg("%s: %s" % (os.path.basename(self.LAUNCHER), why))
            self.__myScreen.reposition()
            return True
        self.checkContent()
        self.__myScreen.putmsg("Opened %s with %s" % (name, os.path.basename(self.LAUNCHER)))
        self.__myScreen.reposition()
        return True


    #=========================================================================

    def __getenv( self, envname, default = None ):
        result = os.environ.get(envname)
        if  result is None:
            result = default
        return result


    def __readEnvironment( self ):
        try:
            self.__myUser = os.getlogin()
        except OSError:
            pass    # No controlling terminal; keep the default

        vars = [ \
            ("USER",        os.getenv('LOGNAME')),
            ("SHELL",       "/bin/sh"),
            ("HOME",        "/"),
            ("TERM",        "xterm"),
            ("COPY",        "/bin/cp"),
            ("MOVE",        "/bin/mv"),
            ("EDITOR",      _defaultEditor()),
            ("VISUAL",      _defaultVisual()),
            ("PAGER",       "/usr/bin/less"),
            ("IMAGEVIEW",   _defaultOpener()),
            ("LAUNCHER",    _defaultOpener()) ]

        for v, d in vars:
            env = self.__getenv(v, d)
            setattr(self, v, env)
            setattr(self.__myScreen, v, env)


    def __logicalPath( self, path ):
        # Resolve path the way the shell's cd does: against the path we
        # navigated by, not the physical one getcwd() reports, so ".."
        # out of a symlinked directory goes back where we came from.
        if not os.path.isabs(path):
            content = self.__myScreen and self.__myScreen.getContent()
            if content and content.path:
                base = content.path
            else:
                base = os.getcwd()
                pwd = os.environ.get("PWD")
                try:
                    if pwd and os.path.isabs(pwd) and os.path.samefile(pwd, base):
                        base = pwd
                except OSError:
                    pass
            path = os.path.join(base, path)
        return os.path.normpath(path)


    def getDirectory( self, path ):

        # Check for stupid windows drive letter:
        if len(path) > 1  and  path[1] == ':':
            drive = path[0]
            path = '/' + drive + path[2:]

        # Reuse the directory object from a recent visit or the jump
        # history, so its picks survive; otherwise make a new one.
        abspath = self.__logicalPath(path)
        found = self.__myVisited.pop(abspath, None)
        if found is None:
            for d in self.__myJumpHistory:
                if d.path == abspath:
                    found = d
                    break
        if found is None:
            found = directory(abspath)

        self.__myVisited[abspath] = found
        while len(self.__myVisited) > _maxVisitedDirs:
            self.__myVisited.popitem(last=False)

        return found


    def setDirectory( self, target, lookfor=None ):
        # Not "if not target": a directory object is false when its path
        # isn't a directory, and that case needs the error message below.
        if target is None or target == "":
            return False

        fromdir = self.__myScreen.getContent()
        if  fromdir:
            fromdir.setClient(None)

        error = "no status"
        if isinstance( target, str ):
            dirObject = self.getDirectory(target)
            dirObject.setClient( self )
            DEBUG( "1 setDirectory(%s) client=%s type=%s\n" % (dirObject, dirObject.getClient(), type(dirObject)) )
            return self.setDirectory( dirObject, lookfor )

        if isinstance( target, directory ):

            if target.valid():
                if target.enterDirectory():
                    DEBUG( "Calling setContent(%s : %s)\n" % (target, target.name()) )
                    self.__myScreen.setContent(target)
                    if lookfor:
                        self.__myScreen.find(lookfor)
                    return True

            DEBUG( "target not valid(%s : %s) %s\n" % (target, target.name(), target.getError()) )
            error = target.getError()

        if hasattr(target, "name"):
            target = target.name()

        # Deferred so it shows once the screen is redrawn: written now it
        # can land on the bottom row (after a prompt) and be overwritten.
        self.__myScreen.defermsg("Cannot enter %s: %s" % (target, error))
        return False


    def jumpHistoryPush( self, dir ):
        # DEBUG( "jumpHistoryPush(%s) client=%s\n" % (dir, dir.getClient()) )
        assert( isinstance( dir, directory ) )
        dir.setClient(None)
        self.addToHistory( self.__myJumpHistory, dir )


    def jumpHistoryClean( self, dir = None ):
        if dir is not None:
            self.removeFromHistory( self.__myJumpHistory, dir )
        else:
            badOnes = []
            for entry in self.__myJumpHistory:
                if not entry:
                    badOnes.append(entry)
            for entry in badOnes:
                self.removeFromHistory( self.__myJumpHistory, entry )


    def commandHistoryPush( self, what ):
        self.addToHistory( self.__myCommandHistory, what )


    def cmdHistoryClean( self, what ):
        self.removeFromHistory( self.__myCommandHistory, what )


    def historyChoose( self, stringlist, title, editor=None, completer=None ):
        # The "?" list. editor is the prompt's LineEditor when opened from
        # a prompt, so the list starts where it was and keeps its edits,
        # and Tab completes as it did there. Otherwise completer does.
        choice = ListEditor( title ).run(self.__myScreen, stringlist, editor, completer)
        # Put the listing back now: the list covered it, and a command run
        # from it starts under the listing (see screen.shellRow), which has
        # to be on screen, not the list.
        self.__myScreen.damaged()
        self.__myScreen.redraw()
        return choice


    def historyJumpDefault( self ):
        if len(self.__myJumpHistory) > 0:
            return self.__myJumpHistory[-1].path

        return None


    def jump( self, where, lookfor=None, feedback=None, history=False ):
        fromdir = self.__myScreen.getContent()
        # Provide some feedback in case this directory is large:
        if feedback:
            self.__myScreen.puthead(feedback)
            self.__myScreen.refresh()

        if self.setDirectory(where, lookfor):
            if history:
                self.jumpHistoryPush( fromdir )
        else:
            # setDirectory has queued the error message; redraw to show it
            # and to put back the title line the feedback replaced.
            self.__myScreen.damaged()


    def enterDirectory( self, these ):
        # We don't really know how to enter a list of things so we
        # really just use the current object for this operation even
        # though we've been passed a list of selected objects...
        self.__myScreen.put(symbols.S.enter)
        self.__myScreen.refresh()
        self.setDirectory( self.getCurrent().name() )
        return True


    def openEditor( self, args ):
        editor = self.VISUAL or self.EDITOR
        if not editor:
            self.__myScreen.putmsg("Can't edit %s" % args[0].gettext())
            self.__myScreen.reposition()
            return True
        self.__myScreen.tobottomline()
        self.__myScreen.refresh()
        self.runExternalArgv( editor, [x.gettext() for x in args],
                " (set $VISUAL or $EDITOR)" )
        return True


    def expandFiles( self, string ):
        # expand % 
        index = string.find('%')
        if index >= 0:
            expanded = ''
            selected = self.__myScreen.getContent().getPicked()
            if len(selected) > 0:
                for i in selected:
                    expanded += "%s " % i.arg()

                expanded = expanded[:-1]    # Strip trailing space
            else:
                current = self.getCurrent()
                if current is None:
                    return None

                expanded = "%s" % self.getCurrent().arg()

            temp1  = string.replace('\\%', '<&045>')
            temp2  =  temp1.replace('%', expanded)
            string =  temp2.replace('<&045>', '%')

        return string


    def splitArgv( self, string ):
        argv = []
        if string:
            temp1 = string.replace('\\ ', '<&040>')
            temp2 = temp1.split()
            argv  = [ x.replace('<&040>', ' ') for x in temp2 ]

        return argv


    def getCurrent( self ):
        return self.__myScreen.getCurrent()


    def getSelected( self ):
        selected = self.__myScreen.getContent().getPicked()
        if len(selected) == 0:
            selected = [ self.getCurrent() ]

        return selected


    #====================================================================
    # Misc action methods:

    def quit( self ):
        # DEBUG( "quit...\n" )
        dir = self.__myScreen.getContent()
        dir.setClient(None)
        self.jumpHistoryPush(dir)

        self.__myScreen.putmsg2("Quit...")
        self.__myScreen.refresh()

        # Put the current directory onto the history list as the most
        # recent entry.
        return False


    def saveState( self ):
        printnow( 'Save Jumps...' )
        DEBUG("saveState jumps\n")
        jumps = [ str(d) for d in self.__myJumpHistory ]
        self.__saveHistory( jumps, "jump" )
        printnow( '\n' )

        printnow( 'Save Commands...' )
        DEBUG("saveState commands\n")
        self.__saveHistory( self.__myCommandHistory, "cmd" )
        printnow( '\n' )
        time.sleep(1)


    def addToHistory( self, history, what ):
        # If it's alrady in the list remove it and then append it so
        # that it becomes the most recent entry:
        if what in history:
            history.remove(what)
        history.append(what)

        while len(history) > _maxHistoryLength:
            history.pop(0)


    def removeFromHistory( self, history, what ):
        if what in history:
            history.remove(what)


    def jumpUp( self ):
        self.jump( '..', self.__myScreen.getContent().getName(), "^", False )
        return True


    def jumpUpReal( self ):
        # Like jumpUp, but from where the directory really is: up out of
        # a symlinked directory lands beside its target, not its link.
        real = os.path.realpath( self.__myScreen.getContent().path )
        self.jump( os.path.dirname(real), os.path.basename(real), "^", False )
        return True


    def jumpInput( self ):
        defaultInput = self.historyJumpDefault()
        history = [ d.path for d in self.__myJumpHistory ]
        where = self.getInputExpanded("Jump:", defaultInput, history, "Directories:",
                lambda text: complete_path(text, dirs_only=True))

        if where is not None:
            self.jump(where, None, "Jump", True)
        return True


    def shellChoose( self ):
        return self.shellExecute( self.historyChoose(self.__myCommandHistory, "Commands:",
                completer=complete_shell_word), True )


    def shellInput( self ):
        history = self.__myCommandHistory
        what = self.getInput("!", None, False, history, "Commands:",
                completer=complete_shell_word, row=self.__myScreen.shellRow())
        if not what or not what.strip():
            return True

        # !!, !N and !text refer to earlier commands:
        try:
            what = expand_history_ref( what, history )
        except ValueError as e:
            self.__myScreen.defermsg( str(e) )
            return True

        return self.shellExecute( what, True )


    def shellString( self, cmd, echo, env=None ):
        fullcmd = self.expandFiles(cmd)

        # if echo:
        #   self.__myScreen.putmsg('!%s' % fullcmd)

        # Under the listing when it all fits (see screen.shellRow),
        # otherwise at the bottom as before.
        if self.__myScreen.toShellLine('!' if echo else ''):
            pass
        elif echo:
            self.__myScreen.putmsg('!')
        else:
            self.__myScreen.tobottomline()

        self.__myScreen.refresh()
        self.runExternalCommand( fullcmd, echo, env )


    def runShellBinding( self, binding ):
        # A [shell] binding from the config. With a prompt, ask first and
        # pass the answer to the command as $INPUT (Escape/Ctrl-C cancels).
        env = None
        if binding.prompt:
            answer = self.getInput(binding.prompt, None, False,
                    completer=complete_path)
            if answer is None:
                self.__myScreen.cmdline()
                return True
            env = dict(os.environ, INPUT=answer)

        self.shellString( binding.run, False, env )
        return True


    def redraw( self ):
        self.__myScreen.damaged()
        return True


    def toggleHidden( self ):
        directory.showHidden = not directory.showHidden
        self.checkContent()
        msg = "%s dot files" % ("Showing" if directory.showHidden else "Hiding")
        return self.__savedSetting(msg)


    def toggleLayout( self ):
        self.__myRowLayout = not self.__myRowLayout
        self.__myScreen.rowLayout = self.__myRowLayout
        self.__myScreen.update()        # refit to the new layout
        if self.__myRowLayout:
            msg = "Directories above files"
        else:
            msg = "Columns"
        return self.__savedSetting(msg)


    def __savedSetting( self, msg ):
        error = self.__saveSettings()
        if error:
            msg += " (couldn't save the setting: %s)" % error
        self.__myScreen.defermsg(msg)
        return True


    def shellExecute( self, cmd, echo ):
        if cmd:
            self.commandHistoryPush( cmd )
            self.shellString( cmd, echo )
        return True


    def shellRepeat( self ):
        if len(self.__myCommandHistory) > 0:
            last = self.__myCommandHistory[-1]

            # % may now mean different files than last time, so show what
            # a destructive command would really run and ask first.
            if is_destructive( last ):
                expanded = self.expandFiles( last ) or last
                if len(expanded) > 60:
                    expanded = expanded[:57] + "..."
                if not self.confirm( "Repeat %s? " % expanded ):
                    self.__myScreen.cmdline()
                    return True

            self.shellString( last, True )
        return True


    def findInput( self ):
        what = self.getInput("/", None, False)
        self.__myScreen.reposition()
        if what:
            self.__mySearchString = what
            self.findString(what, False)
        return True


    def findString( self, what, reverse ):
        if what and not self.__myScreen.findPattern(what, reverse):
            self.__myScreen.putmsg("%s not found!" % what, True)
        return True


    def findRepeat( self ):
        return self.findString(self.__mySearchString, False)


    def findReverse( self ):
        return self.findString(self.__mySearchString, True)


    def moveLeft( self ):
        self.__myScreen.moveLeft()
        return True


    def moveRight( self ):
        self.__myScreen.moveRight()
        return True


    def moveUp( self ):
        self.__myScreen.moveUp()
        return True


    def moveDown( self ):
        self.__myScreen.moveDown()
        return True


    def pageUp( self ):
        self.__myScreen.pageUp()
        return True


    def pageDown( self ):
        self.__myScreen.pageDown()
        return True


    def first( self ):
        self.__myScreen.first()
        return True


    def last( self ):
        self.__myScreen.last()
        return True


    def handleResize( self ):
        self.__myScreen.handleResize()
        return True


    def goHome( self ):
        self.jump( self.HOME, None, "Home", True )
        return True


    def update( self ):
        self.__myScreen.update()


    def display( self, these = None ):
        if  these is None:
            # If anything is picked this becomes the subject of this operation.
            # Otherwise we use the current entry.
            return self.display( self.getSelected() )

        if  these is not None and  these[0] is not None:
            type = these[0].classify()
            if type in self.__myDisplayMap.keys():
                method = self.__myDisplayMap[type]
                return method( these )

            return self.unknown( these )
        return True


    def edit( self, what = None ):
        # It's not clear that asking to edit multiple picks is what the user would want.
        # They could use the '%' character for that. So maybe "edit" should always operate
        # on the current item.
        # 
        if what is None:
            what = self.getCurrent()

        type = what.classify()
        if type in self.__myEditMap.keys():
            method = self.__myEditMap[type]
            return method( [what] )

        # If we can't edit it then at least try to display it:
        self.__myAction = "edit"
        try:
            return self.display( [what] )
        finally:
            self.__myAction = "display"


    def pick( self ):
        current = self.getCurrent()
        if current != None:
            current.toggle()
        return True


    def pickAll( self ):
        picked = self.__myScreen.getContent().getPicked()
        if len(picked) > 0:
            for x in self.__myScreen.getContent().getPicked():
                x.pick(False)
        else:
            for x in self.__myScreen.getContent():
                x.pick(True)
        return True


    def pickSection( self ):
        current = self.getCurrent()
        content = self.__myScreen.getContent()
        if current is None or not hasattr(content, 'pickSection'):
            return True
        (n, picked) = content.pickSection(current)
        what = "directory" if current.isdir() else "file"
        if n != 1:
            what = "directories" if current.isdir() else "files"
        self.__myScreen.defermsg("%s %d %s" % ("Picked" if picked else "Unpicked", n, what))
        return True


    def pickPattern( self ):
        what = self.getInput("Pick? ", None, False)
        self.__myScreen.reposition()
        if what:
            content = self.__myScreen.getContent()
            for x in content:
                if content.match( x, what ):
                    x.pick(True)
        return True


    def __targetCompleter( self, n ):
        # Tab completion for a move or copy target. Several files can only
        # go into a directory, so offer just directories then.
        return lambda text: complete_path(text, dirs_only=(n > 1))


    def move( self ):
        picked = self.getSelected()
        n = len(picked)

        if n > 1:
            prompt = 'Move %d picked files where? ' % n
        else:
            prompt = 'Move %s where? ' % picked[0].gettext()

        target = self.getInput(prompt, None, False,
                completer=self.__targetCompleter(n))
        if target:
            # Expand ~ and $VARS ourselves, then quote, so any target name is safe:
            target = shlex.quote( self.__myScreen.expand(target) )
            cmd = '%s %% %s' % (self.MOVE, target)
            cmd = self.expandFiles(cmd)

            self.__myScreen.tobottomline()
            self.__myScreen.refresh()
            result = self.__myScreen.spawnCommand( cmd, False )
            self.checkContent()

            if result != 0:
                self.__myScreen.pause()

        return True


    def copy( self ):
        picked = self.getSelected()
        n = len(picked)

        if n > 1:
            prompt = 'Copy %d picked files where? ' % n
        else:
            prompt = 'Copy %s where? ' % picked[0].gettext()

        target = self.getInput(prompt, None, False,
                completer=self.__targetCompleter(n))
        if target:
            # Expand ~ and $VARS ourselves, then quote, so any target name is safe:
            target = shlex.quote( self.__myScreen.expand(target) )
            cmd = '%s %% %s' % (self.COPY, target)
            cmd = self.expandFiles(cmd)

            self.__myScreen.tobottomline()
            self.__myScreen.refresh()
            result = self.__myScreen.spawnCommand( cmd, False )
            self.checkContent()

            if result != 0:
                self.__myScreen.pause()

        return True


    def confirm( self, prompt ):
        yn = self.getInput(prompt, None, False)
        return  (yn is not None and len(yn) > 0 and \
                (yn.lower() == 'y' or yn.lower() == 'yes'))


    def remove( self ):
        self.__makeTrashDir()
        picked = self.getSelected()
        n = len(picked)

        if n > 1:
            prompt = 'OK to remove %d picked files? ' % n
        else:
            prompt = 'OK to remove %s? ' % picked[0].gettext()

        if self.confirm(prompt):
            self.__myScreen.tobottomline()
            ok = True
            count = 0
            for x in picked:
                if self.trashEntry(x):
                    count += 1
                else:
                    ok = False

            if not ok:
                self.__myScreen.pause()

            self.checkContent()
            self.__myScreen.defermsg("%d %s trashed" % (count, ["Files", "File"][int(count==1)]))
        else:
            self.__myScreen.defermsg('No files removed.')

        self.__myScreen.refresh()
        return True


    def emptyTrash( self ):
        ok = True
        count = 0
        left = 0
        trashdir = _trashDir()

        if not os.path.isdir(trashdir):
            return True

        files = sorted(os.listdir(trashdir))
        if len(files) == 0:
            return True

        print(f"\r\nTrash ({trashdir}):")
        for filename in files:
            path = os.path.join(trashdir, filename)
            mark = "@" if os.path.islink(path) else "/" if os.path.isdir(path) else ""
            print(f"\r    {filename}{mark}")
        printnow("\rOK to empty trash? ")
        yn = sys.stdin.readline().rstrip("\r\n")
        yes = yn is not None and len(yn) > 0 and (yn.lower() == 'y' or yn.lower() == 'yes')

        if not yes:
            print(f"\r\n{len(files)} files left in trash directory: {trashdir}")
            return False

        for filename in files:
            path = os.path.join(trashdir, filename)
            try:
                if os.path.islink(path) or os.path.isfile(path):
                    os.unlink(path)
                    count += 1
                elif os.path.isdir(path):
                    os.rmdir(path)
                    count += 1
            except Exception as e:
                left += 1
                print( f"\r\nCould not remove from trash: {filename} ({e})" )
                ok = False

        print( "\r\n%d %s emptied from trash" % (count, ["Files", "File"][int(count == 1)]) )
        if left > 0:
            print(f"\r\n {left} files remain in trash directory: {trashdir}")

        return ok


    def take( self ):
        self.__makeTakeDir()
        picked = self.getSelected()
        
        ok = True
        count = 0
        self.__myScreen.tobottomline()
        for x in picked:
            if self.takeEntry(x):
                count += 1
            else:
                ok = False

        if not ok:
            self.__myScreen.pause()

        self.__myScreen.putmsg("%d %s taken" % (count, ["Files", "File"][int(count==1)]))
        self.__myScreen.refresh()
        return True


    def trashEntry( self, which ):
        filename = which.name()
        trashcan = _trashDir()
        keeptrash = not os.path.samefile(trashcan, '.')

        target = os.path.join(trashcan, filename)
        ok = True
        try:
            # A symlink is checked first: isfile/isdir look through it,
            # and rmdir on a link to a directory fails with "Not a
            # directory". The link itself goes to the trash, never what
            # it points to; a dangling link is trashed the same way.
            if os.path.islink(filename):
                if keeptrash:
                    _moveLink(filename, target)
                else:
                    os.unlink(filename)
            elif os.path.isfile(filename):
                if keeptrash:
                    shutil.move(filename, target)
                else:
                    os.unlink(filename)
            elif os.path.isdir(filename):
                os.rmdir(filename)
            else:
                printnow("\r\nCannot remove: %s (not a file or directory)" % filename)
                ok = False
        except Exception as e:
            # self.__myScreen.ouch()
            printnow("\r\nCould not trash %s: %s" % (filename, e))
            ok = False

        return ok
            

    def takeEntry( self, which ):
        filename = which.name()
        target = os.path.join(_takeDir(), filename)
        ok = True
        try:
            if os.path.isfile(filename):
                shutil.copy2(filename, target)
            else:
                ok = False
        except:
            # self.__myScreen.ouch()

            # Need a way to concatenate messages (multiple failures?)...
            printnow("\r\nCould not take %s" % filename)
            ok = False

        return ok
            

    def drop( self ):
        ok = True
        count = 0
        takedir = _takeDir()
        files = os.listdir(takedir)
        self.__myScreen.tobottomline()
        for filename in files:
            path = os.path.join(takedir, filename)
            try:
                if os.path.isfile(path):
                    shutil.move( path, filename )
                    count += 1
            except:
                printnow("\r\nCould not drop %s" % filename)
                ok = False

        if not ok:
            self.__myScreen.pause()

        self.checkContent()
        self.__myScreen.defermsg("%d %s dropped" % (count, ["Files", "File"][int(count == 1)]))
        self.__myScreen.refresh()
        return True


    def inventoryCount( self ):
        takedir = _takeDir()
        if not os.path.isdir(takedir):
            return False

        return len(os.listdir(takedir))


    def inventory( self ):
        takedir = _takeDir()

        if not os.path.isdir(takedir) or not next(os.scandir(takedir), None):
            self.__myScreen.putmsg("No files taken")
            return True

        try:
            self.__myScreen.putmsg('Inventory:')
            self.__myScreen.tobottomline()
            self.__myScreen.refresh()
            self.runExternalCommand( "(cd %s; /bin/ls -lA)" % shlex.quote(takedir), False )
        except:
            self.__myScreen.ouch()
            self.__myScreen.pause()
        return True


    def empty( self ):
        self.__myScreen.cmdline()
        ok = True
        count = 0
        takedir = _takeDir()
        files = os.listdir(takedir)
        for filename in files:
            path = os.path.join(takedir, filename)
            try:
                os.unlink(path)
                count += 1
            except:
                self.__myScreen.putmsg("Could not empty %s" % filename)
                ok = False
        if not ok:
            self.__myScreen.pause()

        self.checkContent()
        self.__myScreen.defermsg("%d %s emptied" % (count, ["Files", "File"][int(count == 1)]))
        self.__myScreen.refresh()
        return True


    #====================================================================

    def getInput( self, prompt, defaultInput, bold=True, history=None, listTitle=None,
                  completer=None, row=None ):
        # Read a line on the command line with the line editor (see
        # lineedit.py). With a history list (oldest first), Up/Down and
        # vi k/j recall entries, and "?" opens the history list.
        # completer, if given, handles Tab (see LineEditor).
        # Returns None if cancelled; an empty line gives defaultInput.
        screen = self.__myScreen

        def drawPrompt():
            if bold:
                screen.bold( prompt )
            else:
                screen.put( prompt )
            if defaultInput:
                screen.put(" (%s): " % defaultInput)

        editor = LineEditor( "", history or (), completer=completer )
        onList = None
        if history:
            onList = lambda ed: self.historyChoose(history, listTitle, ed)

        input = screen.editLine( drawPrompt, editor, onList, row )

        if input == "?" and history:
            input = self.historyChoose( history, listTitle, completer=completer )

        if input is None:
            screen.cmdline()
            if row is not None:
                screen.damaged()    # erase the prompt left at row
            return None

        if not input:
            input = defaultInput

        screen.nowhere()
        screen.damaged()
        return input


    def getInputExpanded( self, prompt, defaultInput, history=None, listTitle=None,
                          completer=None ):
        input = self.getInput( prompt, defaultInput, True, history, listTitle, completer )
        return self.__myScreen.expand( input )


    def __handleQuit( self, sig, trace ):
        self.quit()


    # This virtual method is called when the app first starts...
    def onStart( self ):
        DEBUG( "onStart...\n" )
        if not self.__myStarted:
            self.setDirectory(".")
            self.__myStarted = True


    def checkContent( self ):
        content = self.__myScreen.getContent()
        if  content:
            content.update()


    def isNoRedrawCommand(self, key):
        return key in self.__myAfterPauseKeys


    def handleSpecialKeys( self, key, report=True ):
        if isinstance(key, int):
            special = self.__myBindings.get(key)
            if callable(special):
                try:
                    return (special(), True)
                except:
                    self.__myScreen.ouch()
                    return (True, True)

            # Special keys (arrows, function keys...) stop here.
            # I18n??
            if key <= 0 or key > 255:
                if report:
                    self.unboundKey( key )
                return (True, True)

        return (False, False)


    def unboundKey( self, key ):
        name = pspyconfig.key_name( key )
        self.__myScreen.putmsg("Key %s is not bound to anything (see [keys] in config.toml)" % name)
        self.__myScreen.reposition()


    def inputNoRedraw( self, key ):
        # Any key dismisses the pause, so don't complain about unbound ones.
        (status, handled) = self.handleSpecialKeys( key, report=False )
        if handled:
            return status

        if isinstance(key, int):
            key = chr(key)

        if self.isNoRedrawCommand(key):
            return self.inputNormal( key )

        return True


    def inputNormal( self, key ):
        (status, handled) = self.handleSpecialKeys( key )
        if handled:
            return status

        if isinstance(key, int):
            key = chr(key)

        if isinstance(key, str) and len(key) > 0:
            # First see if we have a method to handle this key:
            method = self.__myBindings.get(key)
            if callable(method):
                try:
                    return method()
                except:
                    self.__myScreen.ouch()
            else:
                self.unboundKey( key )
                if ord(key[0]) == curses.ascii.FF:
                    self.__myScreen.damaged()

        # Failsafe:
        if key == 'q' or key == ord('q'):
            return self.quit()

        return True
    

    def input( self, key, noredraw ):
        self.checkContent()

        if noredraw:
            return self.inputNoRedraw( key )

        return self.inputNormal(key)


    def run( self, display ):
        self.setScreen( display )
        display.onStart()
        self.onStart()
        display.runInputLoop( self.input )

    # def run( self, display ):
    #   display.wraprun( self, self.input )



#============================================================

from . import screen

_spy = None

def _startspy( window, config ):
    global _spy
    display = screen.screen()
    display.setWindow(window)

    _spy = spy( config )
    _spy.run(display)


def _loadConfig():
    # Before curses starts, so any problems are readable in the terminal.
    config = pspyconfig.load()
    if config.problems:
        print(f"Problems in {config.path} (using defaults for these):")
        for problem in config.problems:
            print(f"  {problem}")
        try:
            input("Press Return to continue...")
        except EOFError:
            pass
    return config


def bootstrap():
    global _spy
    config = _loadConfig()
    symbols.use(config.symbols)
    try:
        screen.wrapper( _startspy, config )
    except screen.TerminalGone:
        # No terminal to report to: send output nowhere, save state
        # quietly, and exit with the usual status for death by SIGHUP.
        devnull = os.open(os.devnull, os.O_RDWR)
        for fd in (0, 1, 2):
            os.dup2(devnull, fd)
        for cleanup in ("saveState", "emptyTrash"):
            try:
                if _spy is not None:
                    getattr(_spy, cleanup)()
            except Exception:
                pass
        sys.exit(128 + signal.SIGHUP)

    # Outside the wrapper function so any output will now remain on screen...
    try:
        _spy.saveState()
    except Exception as e:
        print(f'\nSave state failed: {e}\n')

    try:
        _spy.emptyTrash()
    except Exception as e:
        print(f'\nEmpty trash failed: {e}\n')

    inventory = _spy.inventoryCount()
    if inventory > 0:
        print(f'{inventory} files still in the take directory.\n')
    

if __name__ == '__main__':
    bootstrap()
