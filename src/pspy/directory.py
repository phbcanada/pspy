# Copyright (c) 2026 Paul Breslin
# SPDX-License-Identifier: MIT

import  fnmatch, os, shlex, stat, subprocess, sys, traceback
from . import symbols

_extensionMap = { \
    '.jpg'      : "image",
    '.jpeg'     : "image",
    '.gif'      : "image",
    '.tif'      : "image",
    '.tiff'     : "image",
    '.png'      : "image",
    '.txt'      : "text",
    '.cpp'      : "text",
    '.h'        : "text",
    '.c'        : "text",
    '.html'     : "text",
    '.php'      : "text",
    '.css'      : "text",
    '.pl'       : "text",
    '.py'       : "text",
    '.bat'      : "text",
    '.json'     : "text",
    '.jsonl'    : "text",
    '.xml'      : "text",
    '.yaml'     : "text",
    '.yml'      : "text",
    '.toml'     : "text",
    '.ini'      : "text",
    '.cfg'      : "text",
    '.conf'     : "text",
    '.csv'      : "text",
    '.tsv'      : "text",
    '.md'       : "text",
    '.rst'      : "text",
    '.log'      : "text",
    '.sh'       : "text",
    '.zsh'      : "text",
    '.js'       : "text",
    '.ts'       : "text",
    '.java'     : "text",
    '.go'       : "text",
    '.rs'       : "text",
    '.rb'       : "text",
    '.sql'      : "text",
    '.mk'       : "text" }

# application/* subtypes that are really text and belong in the pager,
# not the desktop launcher.
_textApplicationTypes = {
    "json", "xml", "javascript", "x-javascript", "ecmascript", "x-sh",
    "x-shellscript", "x-csh", "x-perl", "x-python", "x-ruby", "x-php",
    "x-awk", "sql", "x-empty", "x-yaml", "yaml", "toml", "x-tex",
    "x-ndjson", "ld+json", "csv" }

_executableTypes = {
    "x-mach-binary", "x-executable", "x-pie-executable", "x-sharedlib",
    "x-dosexec", "x-msdownload" }


def classify_mime( mime ):
    """Turn the output of `file -b --mime` (e.g. "application/json;
    charset=us-ascii") into a display class: text, image, application,
    or unknown."""
    mime = mime.strip().split('\n')[0]   # universal binaries give several lines
    if '/' not in mime:
        return "unknown"
    (kind, _, params) = mime.partition(';')
    (major, _, minor) = kind.strip().lower().partition('/')
    params = params.lower()
    if major in ("text", "image"):
        return major
    if kind.strip().lower() == "inode/x-empty":
        return "text"
    # Displaying a program shouldn't run it, which is what `open` does.
    if minor in _executableTypes:
        return "unknown"
    if minor in _textApplicationTypes or minor.endswith(("+json", "+xml")):
        return "text"
    # Anything else that `file` found to be text (it reports a charset
    # for those, and charset=binary for everything else).
    if "charset=" in params and "charset=binary" not in params:
        return "text"
    if major in ("application", "audio", "video", "font", "model"):
        return "application"
    return "unknown"

def ouch():
    (etype, evalue, tb) = sys.exc_info()[:3]
    print( "\nException: ", etype, evalue )
    traceback.print_tb(tb)


class direntry:
    def __init__( self, text, isdir, pick=False ):
        self.text = str(text)
        self.__myIsDir = bool(isdir)
        self.__myPick = bool(pick)
        self.__myCurr = False

    def current( self, state=None ):
        if isinstance(state, bool):
            self.__myCurr = state
        return self.__myCurr

    def pick( self, state ):
        self.__myPick = bool(state)

    def toggle( self ):
        return self.pick(not self.picked())

    def picked( self ):
        return self.__myPick

    def isdir( self ):
        return self.__myIsDir

    def flag( self ):
        return symbols.S.dir if self.__myIsDir else ' '

    def gettext( self ):
        return self.text

    def arg( self ):
        # Quoted for use in a shell command line. shlex.quote handles names
        # containing quotes, spaces, $ and other shell metacharacters.
        return shlex.quote(self.text)

    def prefix( self ):
        return self.flag() + (symbols.S.pick if self.__myPick else ' ')

    name = gettext      # Synonym

    def __str__( self ):
        return self.prefix() + self.text

    def display( self ):
        return str(self)

    def classify( self ):
        # First look at the file extension:
        myname = self.name()
        (base, ext) = os.path.splitext( myname )
        if ext:
            type = _extensionMap.get( ext.lower() )
            if type is not None:
                return type

        # Next stat the file (note this assumes we are chdir'ed to 
        # the containing directory):
        if os.path.isdir( myname ):
            return "directory"

        # If it's not a file we can give up now.
        if not os.path.isfile( myname ):
            return "notfile"

        # Finally use the "file" command:
        # (no shell, so any filename is safe; "--" stops names starting
        # with "-" being read as options):
        try:
            result = subprocess.run( ["file", "-b", "--mime", "--", myname],
                    capture_output=True, text=True )
            if result.returncode == 0:
                return classify_mime( result.stdout.strip() )
        except OSError:
            pass
        return "unknown"

#======================================================================

class directory:
    # Whether names starting with "." are listed. Shared by every
    # directory, so the "A" toggle applies wherever you go.
    showHidden = True

    def __init__( self, path=None ):
        self.__myContents = [[], []]
        self.__myClient   = None
        self.__myInUpdate = False
        self.__myShowHidden = directory.showHidden
        self.__myError = "No Error"
        self.setDir(path)


    def __bool__( self ):
        return bool(self.__myPath) and os.path.isdir( self.__myPath )

    def setClient( self, whom ):
        self.__myClient = whom


    def getClient( self ):
        return self.__myClient


    def setDir( self, path ):
        if path:
            path = os.path.abspath(path)

        self.__myPath = path
        self.__myModTime = -1
        self.__myDirSize = -1
        self.__myContents[0] = []
        self.__myContents[1] = []
        self.__myStats = None
        self.__myError = "Not updated"
        self.__myCurrent = None


    def setCurrent( self, newcurrent ):
        if newcurrent != self.__myCurrent:
            if self.__myCurrent:
                self.__myCurrent.current(False)

            self.__myCurrent = newcurrent

        if newcurrent in self:
            self.__myCurrent.current(True)
        

    def findCurrentIndex( self, index ):
        while index >= 0:
            try:
                self.setCurrent( self[index] )
                break
            except:
                index -= 1

        if index < 0:
            self.setCurrent( None )


    def setCurrentIndex( self, index ):
        try:
            self.setCurrent( self[index] )
        except:
            #ouch()
            self.setCurrent( None )


    def getCurrent( self ):
        return self.__myCurrent


    def getCurrentIndex( self ):
        try:
            return self.index( self.__myCurrent )
        except:
            pass
        return -1


    def getError( self ):
        return self.__myError


    def find( self, key ):
        for entry in self:
            if entry.name() == key:
                self.setCurrent(entry)
                return True

        # Strict compare failed... try case insensitive...
        key = key.lower()
        for entry in self:
            if entry.name().lower() == key:
                self.setCurrent(entry)
                return True

        return False


    def match( self, entry, pattern ):
        return fnmatch.fnmatch( entry.name(), pattern )


    def findPattern( self, pattern, reverse ):
        if pattern:
            # We want to be able to find entries that start with the
            # given string so if there's no wildcard add one:
            if not '*' in pattern:
                pattern = pattern + '*'

            if not reverse:
                # We want to start the search at the item after the current one...
                start = self.getCurrentIndex() + 1
                reordered = self[start:] + self[:start]
            else:
                # We want to start the search at the item before the current one...
                start = self.getCurrentIndex() - 1
                reordered = self[start::-1] + self[:start:-1]

            for entry in reordered:
                if self.match( entry, pattern ):
                    self.setCurrent(entry)
                    return True
        return False

    

    def modified( self ):
        self.__myStats = None
        try:
            stats = os.stat( self.__myPath )
            if stat.S_ISDIR( stats.st_mode ):
                self.__myStats = stats
                self.__myError = "No Error"

                return (stats.st_mtime > self.__myModTime) \
                    or (stats.st_size != self.__myDirSize)

            self.__myError = "Not a directory"

        except OSError as e:
            self.__myError = e.strerror or "Stat %s failed" % self.__myPath
        except TypeError:
            self.__myError = "Stat %s failed" % self.__myPath

        # Can't stat so make it empty:
        self.__myContents[0] = []
        self.__myContents[1] = []
        return False


    def update( self ):
        # Many methods call update to ensure that the directory is up to date.
        # This includes some indirect methods invoked from here so we have to
        # avoid recursive entry:
        if self.__myInUpdate:
            return
        changed = self.modified()
        # A flip of showHidden relists even an unchanged directory, and
        # keeps the picks on names still listed.
        toggled = self.__myStats is not None \
                and self.__myShowHidden != directory.showHidden
        if changed or toggled:
            self.__myInUpdate = True
            self.__myShowHidden = directory.showHidden
            self.__myModTime = self.__myStats.st_mtime
            self.__myDirSize = self.__myStats.st_size
            try:
                contents = os.listdir( self.__myPath )
            except:
                self.__myError = "Could not list contents of %s" % self.__myPath
                contents = []

            oldcurrent = self.getCurrent()
            if oldcurrent:
                oldname  = oldcurrent.name()
                oldindex = self.getCurrentIndex()

            picked = { x.name() for x in self.getPicked() } if toggled else set()
            if not directory.showHidden:
                contents = [ e for e in contents if not e.startswith(".") ]

            self.__myContents[0] = []
            self.__myContents[1] = []
            for e in contents:
                fullpath = os.path.join(self.__myPath, e)
                isdir = os.path.isdir(fullpath)
                self.__myContents[isdir].append(direntry(e, isdir, e in picked))

            self.__myContents[0].sort( key=lambda x: getattr(x, 'text') )
            self.__myContents[1].sort( key=lambda x: getattr(x, 'text') )

            if oldcurrent is not None:
                if not self.find( oldname ):
                    self.findCurrentIndex( oldindex )
            else:
                self.setCurrentIndex( 0 )
                
            if  self.__myClient:
                self.__myClient.update()

            self.__myInUpdate = False


    def getPath( self ):
        return self.__myPath

    name = getPath  # Synonym


    def getName( self ):
        return os.path.basename(self.__myPath)


    path    = property( getPath, setDir )
    title   = path      # Synonyms
    __str__ = getPath


    def valid( self ):
        self.update()
        return self.__myStats != None

    """
    enter means chdir
    """
    def enterDirectory( self ):
        ok = True
        try:
            os.chdir( self.path )
            # Commands we run then see the logical path too, as after cd.
            os.environ["PWD"] = self.path
            self.update()
        except Exception as e:
            self.__myError = str(e)
            ok = False

        return ok

        
    def dirs( self ):
        self.update()
        return map(direntry.display, self.__myContents[1])


    def files( self ):
        self.update()
        return map(direntry.display, self.__myContents[0])

    
    def __len__( self ):
        self.update()
        return len(self.__myContents[0]) + len(self.__myContents[1])


    def __setitem__( self, key, value ):
        raise TypeError("directory contents are read-only")


    def __getitem__( self, key ):
        if isinstance(key, slice):
            (b, e, i) = key.indices(len(self))
            return [self[i] for i in range(b, e, i)]

        i = int(key)
        ndirs  = len(self.__myContents[1])
        nfiles = len(self.__myContents[0])
        max = ndirs + nfiles

        # An index of -1 is special. This returns a null directory entry.
        if i == -1:
            return direntry('', False);

        # print( "i=%d (%d, %d)" % (i, ndirs, nfiles) )
        if i < -1  or  i >= max:
            raise IndexError

        if i < ndirs:
            return self.__myContents[1][i]

        return self.__myContents[0][i - ndirs]


    def __iter__( self ):
        for i in range( len(self) ):
            yield self[i]


    def index( self, member ):
        for i in range(len(self)):
            if self[i] is member:
                return i
        raise IndexError


    def picked( self, i ):
        return self[i].picked()


    def pick( self, i, state ):
        return self[i].pick(state)


    def toggle( self, i ):
        return self[i].toggle()


    def getPicked( self ):
        return [ x for x in self if x.picked() ]


    def pickSection( self, current ):
        """Pick every name in current's section: all the directories if
        it's a directory, else all the files. If any of them are picked
        already, unpick them instead, as "x" does for the whole listing.
        Picks in the other section stay as they are. Returns (how many
        changed, picked or not)."""
        section = [ x for x in self if x.isdir() == current.isdir() ]
        pick = not any(x.picked() for x in section)
        changed = [ x for x in section if x.picked() != pick ]
        for x in changed:
            x.pick(pick)
        return (len(changed), pick)


#============================================================

if __name__ == '__main__':
    testit = directory(".")

    if len(sys.argv) > 1:
        testit.setDir(sys.argv[1])
    print( testit.dirs() )
    print( '--------------------------' )
    print( testit.files() )
    print( '--------------------------' )
    print( testit.path )
    i=0
    for d in testit:
        d.pick( bool(i%2) )
        i += 1

    print( "String:", str(testit) )
    print( "Length:", len(testit) )

    for d in testit:
        print( d )

    print( [ x.name() for x in testit.getPicked() ] )

    for x in testit.getPicked():
        testit.setCurrent( x )
        assert( testit.getCurrent() == x )
        assert( testit.getCurrentIndex() >= 0 )
        print( testit.getCurrentIndex() )

    print( "dir[-1] = %s" % testit[-1].text )
