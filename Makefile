# Conveniences for working on pspy. To just install it, see README.md.
#
# pipx gives pspy its own virtualenv and puts the `pspy` command in
# ~/.local/bin. The install is editable, so source changes take effect
# without reinstalling, and Homebrew Python upgrades no longer break it.
# `make install` always replaces any existing install, so rerun it after
# changing pyproject.toml or if pipx complains about a missing interpreter.

# Needs Python 3.11+. Override with e.g. `make run PYTHON=python3.15`.
PYTHON  ?= python3

.PHONY: default run test install install-config uninstall

default:
	@echo "Try: make run          (run from source, no install)"
	@echo "     make test         (run the tests)"
	@echo "     make install      (install the pspy command with pipx, editable,"
	@echo "                        and a starter config if you have none)"
	@echo "     make uninstall    (remove the pipx install; keeps your config)"

run:
	PYTHONPATH=src $(PYTHON) -m pspy

# pipx fetches pytest into a cached environment on first use.
test:
	pipx run pytest

install:
	pipx install --force --editable .
	@$(MAKE) --no-print-directory install-config

# Writes the default key bindings to ~/.config/pspy/config.toml, but
# never overwrites an existing config (it may have your edits). Runs the
# installed pspy, which has a Python new enough whatever python3 is here.
install-config:
	@"$$(pipx environment --value PIPX_BIN_DIR)/pspy" --init-config

uninstall:
	pipx uninstall pspy
