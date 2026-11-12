SHELL   = /bin/tcsh
FILES   =  \
	__init__.py \
	directory.py \
	listeditor.py \
	mytty.py \
	screen.py \
	spy.py

OTHERS = \
	Makefile \
	TO_DO.txt \
	pspy

MODULE = pspy
SCRIPT = pspy
PYTHONLIB = /opt/homebrew/lib/python3.12/site-packages
BINDIR	  = /opt/homebrew/bin

default:	what

what: 
	-@echo "Try: make install"
	-@echo " or: make backup"

install:
	if ( -d $(PYTHONLIB)/$(MODULE) ) rm -rf $(PYTHONLIB)/$(MODULE)
	echo "$(MODULE)" >$(PYTHONLIB)/$(MODULE).pth
	mkdir $(PYTHONLIB)/$(MODULE)
	cp $(FILES) $(PYTHONLIB)/$(MODULE)
	@rm -f $(BINDIR)/$(SCRIPT)
	cp $(SCRIPT) $(BINDIR)
	chmod 555 $(BINDIR)/$(SCRIPT)


backup:
	-mkdir Backups
	(set file=`date '+Backups/pspy_%Y_%m_%d.tar.gz'`; tar cvzf $$file $(FILES) $(OTHERS))
