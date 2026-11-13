# pipx gives pspy its own virtualenv and puts the `pspy` command in
# ~/.local/bin. The install is editable, so source changes take effect
# without reinstalling, and Homebrew Python upgrades no longer break it.
# `make install` always replaces any existing install, so rerun it after
# changing pyproject.toml or if pipx complains about a missing interpreter.

# Needs Python 3.11+. Override with e.g. `make run PYTHON=python3.15`.
PYTHON  ?= python3

CONFIG_DIR = $(HOME)/.pspy

OLD_BIN = /opt/homebrew/bin/pspy
OLD_LIB = /opt/homebrew/lib/python3.12/site-packages

.PHONY: default run test install install-config uninstall uninstall-old

default:
	@echo "Try: make run          (run from source, no install)"
	@echo "     make test         (run the tests)"
	@echo "     make install      (install the pspy command with pipx, and"
	@echo "                        default key bindings if you have none)"
	@echo "     make uninstall-old (remove the old 2024 Homebrew install)"

run:
	PYTHONPATH=src $(PYTHON) -m pspy

# pipx fetches pytest into a cached environment on first use.
test:
	pipx run pytest

install: install-config
	pipx install --force --editable .

# Copies the default key bindings to ~/.pspy/config.toml, but never
# overwrites an existing one (it may have your edits). Delete or rename
# yours first to get a fresh copy of the defaults.
install-config:
	@mkdir -p $(CONFIG_DIR)
	@if [ -e $(CONFIG_DIR)/config.toml ]; then \
		echo "Keeping your existing $(CONFIG_DIR)/config.toml"; \
	else \
		cp config.default.toml $(CONFIG_DIR)/config.toml && \
		echo "Installed default key bindings in $(CONFIG_DIR)/config.toml"; \
	fi

uninstall:
	pipx uninstall pspy

# The previous Makefile copied files into Python 3.12's site-packages
# and /opt/homebrew/bin. That copy no longer runs and shadows the new one.
uninstall-old:
	rm -f $(OLD_BIN)
	rm -rf $(OLD_LIB)/pspy $(OLD_LIB)/pspy.pth
