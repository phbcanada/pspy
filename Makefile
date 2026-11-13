# pipx gives pspy its own virtualenv and puts the `pspy` command in
# ~/.local/bin. The install is editable, so source changes take effect
# without reinstalling, and Homebrew Python upgrades no longer break it.
# `make install` always replaces any existing install, so rerun it after
# changing pyproject.toml or if pipx complains about a missing interpreter.

# Needs Python 3.11+. Override with e.g. `make run PYTHON=python3.15`.
PYTHON  ?= python3

OLD_BIN = /opt/homebrew/bin/pspy
OLD_LIB = /opt/homebrew/lib/python3.12/site-packages

.PHONY: default run test install uninstall uninstall-old

default:
	@echo "Try: make run          (run from source, no install)"
	@echo "     make test         (run the tests)"
	@echo "     make install      (install the pspy command with pipx)"
	@echo "     make uninstall-old (remove the old 2024 Homebrew install)"

run:
	PYTHONPATH=src $(PYTHON) -m pspy

# pipx fetches pytest into a cached environment on first use.
test:
	pipx run pytest

install:
	pipx install --force --editable .

uninstall:
	pipx uninstall pspy

# The previous Makefile copied files into Python 3.12's site-packages
# and /opt/homebrew/bin. That copy no longer runs and shadows the new one.
uninstall-old:
	rm -f $(OLD_BIN)
	rm -rf $(OLD_LIB)/pspy $(OLD_LIB)/pspy.pth
