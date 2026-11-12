# pipx gives pspy its own virtualenv and puts the `pspy` command in
# ~/.local/bin. The install is editable, so source changes take effect
# without reinstalling, and Homebrew Python upgrades no longer break it
# (run `make reinstall` if pipx ever complains about a missing interpreter).

OLD_BIN = /opt/homebrew/bin/pspy
OLD_LIB = /opt/homebrew/lib/python3.12/site-packages

.PHONY: default run install reinstall uninstall uninstall-old

default:
	@echo "Try: make run          (run from source, no install)"
	@echo "     make install      (install the pspy command with pipx)"
	@echo "     make uninstall-old (remove the old 2024 Homebrew install)"

run:
	PYTHONPATH=src python3 -m pspy

install:
	pipx install --editable .

reinstall:
	pipx reinstall pspy

uninstall:
	pipx uninstall pspy

# The previous Makefile copied files into Python 3.12's site-packages
# and /opt/homebrew/bin. That copy no longer runs and shadows the new one.
uninstall-old:
	rm -f $(OLD_BIN)
	rm -rf $(OLD_LIB)/pspy $(OLD_LIB)/pspy.pth
