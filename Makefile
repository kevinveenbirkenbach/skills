space := $(subst ,, )

.PHONY: install project security lint unit test e2e check update budget orchestrator-install orchestrator-check orchestrator-pin orchestrator-runner orchestrator-hook watch-check

# Install the skills globally into $HOME (.agents/skills + .claude/skills).
install:
	@TARGET="$(HOME)" bash scripts/install.sh

# Copy the skills into a project: make project TARGET=/path/to/repo
project:
	@test -n "$(TARGET)" || { echo "usage: make project TARGET=/path/to/repo"; exit 2; }
	@TARGET="$(TARGET)" bash scripts/install.sh

# Param: BASE the git ref the MEDUSA scan compares the working tree with (default HEAD: the uncommitted change).
SECURITY = python3 skills/kvb-check-security/scripts/security.py --repo . --base $(or $(BASE),HEAD)

security:
	@$(SECURITY)

# Lint Python (ruff), scripts (shellcheck) and markdown: seconds, so it runs before every test.
lint:
	@if command -v ruff >/dev/null; then ruff check .; else echo "ruff not installed - skipped"; fi
	@if command -v shellcheck >/dev/null; then shellcheck scripts/*.sh; else echo "shellcheck not installed - skipped"; fi
	@if command -v markdownlint-cli2 >/dev/null; then markdownlint-cli2 "**/*.md"; else echo "markdownlint-cli2 not installed - skipped"; fi

# Param: JOBS parallel unit workers with pytest-xdist (default 8); without xdist the suite runs serially.
unit:
	@if python3 -c "import xdist" 2>/dev/null; then python3 -m pytest -q -p no:cacheprovider -n $(or $(JOBS),8) tests --ignore=tests/e2e; else python3 -m unittest discover -s tests -q; fi

# The fast gate: lint first, then the unit suite.
test: lint unit

# Param: ONLY test-name substrings to run, e.g. make e2e ONLY="test_match_ test_home_"; E2E_JOBS parallel spec files (default 3).
e2e:
	@if python3 -c "import xdist" 2>/dev/null; then python3 -m pytest -q -p no:cacheprovider -n $(or $(E2E_JOBS),3) --dist loadfile tests/e2e $(if $(ONLY),-k "$(subst $(space), or ,$(strip $(ONLY)))"); else python3 -m unittest discover -s tests/e2e -p "test_*_e2e.py" $(addprefix -k ,$(ONLY)); fi

# The whole gate in order: MEDUSA, then the fast tests, then E2E. It stops at a critical finding (security.py exit 1)
# or any other red step; a score below 100 without a critical (exit 3) goes on, the commit's score gate asks then.
check:
	@$(SECURITY) || [ $$? -eq 3 ]
	@$(MAKE) --no-print-directory test
	@$(MAKE) --no-print-directory e2e

# Update all skills to their latest versions and refresh skills-lock.json.
update:
	@bash scripts/update.sh

# Count skill description words against the listing budget: make budget [INDEX=1]
budget:
	@python3 scripts/budget.py --repo . --top 5 $(if $(INDEX),--index)

# Migrate, install, build and start only the Orchestrator, without touching the installed skills.
orchestrator-install:
	@bash scripts/orchestrator.sh install

# Check the installed Orchestrator: image, container, logs, HTTP, pinned keys, hook, runner, disk.
orchestrator-check:
	@bash scripts/orchestrator.sh check

# Param: CREDENTIAL the blob "Passkey registrieren" shows: make orchestrator-pin CREDENTIAL=<blob>
orchestrator-pin:
	@bash scripts/orchestrator.sh pin "$(CREDENTIAL)"

# Install, enable and restart the Orchestrator runner user service.
orchestrator-runner:
	@bash scripts/orchestrator.sh runner

# Register the Orchestrator PermissionRequest hook in ~/.claude/settings.json.
orchestrator-hook:
	@bash scripts/orchestrator.sh hook

# Show whether the agents-council watch hook is stuck.
watch-check:
	@bash scripts/watch-check.sh
