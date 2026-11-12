import  os, sys, time

_dbg = None

def ENABLEDEBUG():
    global _dbg
    _dbg = open(".LIST.txt", "w")

def DEBUG(string):
    global _dbg
    if _dbg: _dbg.write( string )


class ListEditor:
    def __init__( self, title=None ):
        # ENABLEDEBUG()

        self.__myStrings = []
        self.__myScreen  = None
        self.__myCurrent = 0
        self.__myTitle   = title
        self.__myDamage  = False
        self.__myRunning = False
        self.__mySelection = None
        self.__initKeyMap()

    def __initKeyMap( self ):
        # Eventually load from config file?

        # Map from input key to method:
        self.__myKeyMap = { \
            ''  : self.quit,
            'j'     : self.moveDown,
            '\x03'  : self.quit,        # Ctrl-C
            'k'     : self.moveUp,
            "\n"    : self.select,
            ''  : self.refresh }


    def setScreen( self, window ):
        self.__myScreen = window


    def setList( self, strings ):
        DEBUG(f'setList: {str(strings)}')
        self.__myStrings = strings

        # Startup with the last entry current (most recent)
        self.__myCurrent = self.getLast()
        self.__mySelection = None

        self.__damaged()


    def input( self, key ):
        if isinstance(key, int):
            if key <= 0 or key > 255:
                return True;
            key = chr(key)

        # First see if we have a method to handle this key:
        method = self.__myKeyMap.get(key)
        if callable(method):
            try:
                return method()
            except:
                self.__myScreen.ouch()
        else:
            self.__myScreen.putmsg("Hunh? %s" % key)

            self.__myScreen.cmdline()
            self.__myScreen.clrtoeol()
            self.__myScreen.put('%s [%s] [%d]' % (type(key), key, ord(key[0])))
    
            if ord(key[0]) == ord(''[0]):
                self.__damaged()

        # Failsafe:
        if key == 'q' or key == ord('q'):
            return False

        return True

    
    def refresh( self ):
        self.__damaged()
        return True


    def quit( self ):
        return False


    def select( self ):
        self.__mySelection = self.__myStrings[self.__myCurrent]
        return False


    def getViewport( self ):
        dim = self.__myScreen.getmaxyx()
        rows = dim[0] * 3 / 4
        cols = dim[1] - 4
        if rows < 4:
            rows = dim[0] - 1

        return (int(rows), int(cols))


    def getCurrent( self ):
        return self.__myCurrent


    def getRows( self ):
        return self.getViewport()[0]


    def getCols( self ):
        return self.getViewport()[1]


    def getFirst( self ):
        # zero is the oldest index...
        return max(len(self.__myStrings) - self.getRows(), 0)


    def getLast( self ):
        # The end of the list contains the newest entries...
        return len(self.__myStrings) - 1


    def moveDown( self ):
        # Moving down means moving towards the newer entries which are at
        # the end of the list:
        self.__myCurrent += 1
        if self.__myCurrent > self.getLast():
            self.__myCurrent = self.getFirst()
        return True


    def moveUp( self ):
        # Moving up means moving towards the older entries which are at
        # the beginning of the list:
        self.__myCurrent -= 1
        if self.__myCurrent < self.getFirst():
            self.__myCurrent = self.getLast()
        return True


    def drawTop( self ):
        if self.__myTitle:
            self.__myScreen.putyx(0, 0, self.__myTitle)
        else:
            self.__myScreen.putyx(0, 0, "%d: (%d:%d) [%d]" % (self.getRows(), self.getFirst(), self.getLast(), self.getCurrent()))


    def redraw( self ):
        if self.__myDamage:
            self.__myScreen.clear()
            self.__myDamage = False

        (rows, cols) = self.getViewport()

        self.drawTop()
        n = len(self.__myStrings)
        if n < rows:
            rows = n

        maxlength = cols
        cursorcol = 0

        currow = 0
        start = self.getFirst()
        end   = self.getLast()

        DEBUG(f'redraw, first={start}, last={end}\n')

        for i in range(start, end+1):
            string = self.__myStrings[i]
            zeroindex = i - start
            showindex = rows - zeroindex
            outrow    = zeroindex + 1
            iscurrent = (self.__myCurrent == i)
            showcurrent = ' >'[int(iscurrent)]
            if iscurrent:
                currow = outrow

            # For indexed list use:
            # self.__myScreen.putyx( outrow, 0, "%2d: %.*s" % (showindex, maxlength, string) )
            self.__myScreen.putyx( outrow, 0, " %c %.*s" % (showcurrent, maxlength, string) )

        self.__myScreen.moveXY( currow, cursorcol )
        self.__myScreen.refresh()
        

    def run( self, display, strings ):
        self.setScreen( display )
        self.setList( strings )

        if self.__myStrings is None or len(self.__myStrings) == 0:
            return None

        self.__damaged()
        self.__myRunning = True
        self.__run()

        return self.__mySelection


    def __run( self ):
        while self.__myRunning:
            self.redraw()
            ch = self.__myScreen.read()
            if ch:
                self.__myRunning = self.input( ch )


    def __damaged( self ):
        self.__myDamage = True


#============================================================

if __name__ == '__main__':
    from . import screen

    result = None

    def test_rig( window ):
        display = screen.screen()
        display.setWindow(window)

        lines = [str(x) for x in range(111, 99999, 100)]

        print(lines); sys.stdout.flush();
        time.sleep(3)

        global result
        go = ListEditor()
        result = go.run(display, lines)
        display.setWindow(None)


    screen.wrapper( test_rig )
    print(result)
    
