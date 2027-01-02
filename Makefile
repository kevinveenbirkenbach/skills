space := $(subst ,, )

.PHONY: install install-python-dev project portable plugin cloud security lint vendor unit test e2e check update budget orchestrator-install orchestrator-check orchestrator-profile orchestrator-pin orchestrator-runner orchestrator-hook runner-check operator-scripts-install watch-check mode-setup mode-check

# Install the skills globally into $HOME (.agents/skills + .claude/skills).
install:
	@TARGET="$(HOME)" bash scripts/install.sh

install-python-dev:
	@python3 -m pip install --require-hashes --requirement requirements-ci.txt
	@python3 -m pip install --require-hashes --requirement orchestrator/requirements.txt
	@npm ci --ignore-scripts --prefix tools

# Param: SECONDS how long to watch the running Orchestrator before it names its most expensive requests.
orchestrator-profile:
	@bash scripts/hub/profile.sh "$(SECONDS)"

# Param: TAG the release vX.Y.Z the Claude Code plugin of the portable skills is; run it before that release is cut.
plugin:
	@test -n "$(TAG)" || { echo "usage: make plugin TAG=vX.Y.Z"; exit 2; }
	@python3 -I cloud/plugin/build.py --root . write --tag "$(TAG)"

# Copy only the portable skills into TARGET (default $HOME) for a harness without plugins.
portable:
	@TARGET="$(or $(TARGET),$(HOME))" bash scripts/install.sh --portable

# Copy the skills into a project: make project TARGET=/path/to/repo
project:
	@test -n "$(TARGET)" || { echo "usage: make project TARGET=/path/to/repo"; exit 2; }
	@TARGET="$(TARGET)" bash scripts/install.sh

# Param: REPO a checkout whose Makefile's agent-setup target runs after the skills. A cloud environment takes the text cloud/setup.sh prints instead.
cloud:
	@test -n "$(REPO)" || { echo "usage: make cloud REPO=/path/to/checkout"; exit 2; }
	@tools/skills-cli.sh experimental_install --frozen-lockfile
	@python3 -I cloud/install.py --skills skills --third .agents/skills --config cloud/cloud.json --contract cloud/CLAUDE.md --home "$(HOME)"
	@if grep -qE '^agent-setup[[:space:]]*:([^=]|$$)' "$(REPO)/Makefile" 2>/dev/null; then $(MAKE) --no-print-directory -C "$(REPO)" agent-setup; else echo "cloud: $(REPO)/Makefile has no agent-setup target; skipped"; fi

# Param: BASE the git ref the MEDUSA scan compares the working tree with (default HEAD: the uncommitted change).
SECURITY = python3 skills/kvb-check-security/scripts/security.py --repo . --base $(or $(BASE),HEAD)

security:
	@$(SECURITY)

# Lint Python (ruff), scripts (shellcheck) and markdown: seconds, so it runs before every test.
lint:
	@if command -v ruff >/dev/null; then ruff check .; else echo "ruff not installed - skipped"; fi
	@if command -v shellcheck >/dev/null; then shellcheck scripts/*.sh scripts/hub/*.sh; else echo "shellcheck not installed - skipped"; fi
	@if command -v markdownlint-cli2 >/dev/null; then markdownlint-cli2 "**/*.md"; else echo "markdownlint-cli2 not installed - skipped"; fi

vendor:
	@python3 -I orchestrator/vendor/fetch.py

# Param: JOBS parallel unit workers with pytest-xdist (default 8); without xdist the suite runs serially.
# Param: HANG seconds before a stuck test is named with the stack of every thread and ends as failed (default 300, for e2e 900).
# Param: FORCE=1 reruns the suite on a tree whose fingerprint build/unit.stamp already holds from a green run.
unit: vendor
	@fingerprint=$$(python3 scripts/unit_stamp.py fingerprint) || exit 2; \
	if [ -z "$(FORCE)" ] && python3 scripts/unit_stamp.py matches "$$fingerprint"; then echo "unit: skipped, the last green run saw this exact tree (build/unit.stamp); FORCE=1 reruns"; exit 0; fi; \
	if python3 -c "import xdist" 2>/dev/null; then python3 -m pytest -q -p no:cacheprovider -n $(or $(JOBS),8) --dist worksteal -o faulthandler_timeout=$(or $(HANG),300) --durations=25 tests --ignore=tests/e2e; else python3 -m unittest discover -s tests -q; fi && python3 scripts/unit_stamp.py record "$$fingerprint"

# The fast gate: lint first, then the unit suite.
test: lint unit

# Param: ONLY test-name substrings to run, e.g. make e2e ONLY="test_match_ test_home_"; E2E_JOBS parallel spec files (default 3).
# Param: SHARD n/m runs only the n-th of m even parts of the spec files, e.g. make e2e SHARD=2/8 (default: all).
E2E_SPECS = $(if $(SHARD),$(shell ls tests/e2e/test_*_e2e.py | awk -v shard=$(SHARD) 'BEGIN { split(shard, part, "/") } NR % part[2] == part[1] % part[2]'),tests/e2e)

e2e: vendor
	@if python3 -c "import xdist" 2>/dev/null; then python3 -m pytest -q -p no:cacheprovider -n $(or $(E2E_JOBS),3) --dist loadfile -o faulthandler_timeout=$(or $(HANG),900) $(E2E_SPECS) $(if $(ONLY),-k "$(subst $(space), or ,$(strip $(ONLY)))"); elif [ -n "$(SHARD)" ]; then echo "e2e: SHARD=$(SHARD) needs pytest-xdist, which this python3 does not have; install requirements-ci.txt or leave SHARD out" >&2; exit 2; else python3 -m unittest discover -s tests/e2e -p "test_*_e2e.py" $(addprefix -k ,$(ONLY)); fi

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

# Param: CREDENTIAL the blob "Register passkey" shows: make orchestrator-pin CREDENTIAL=<blob>
orchestrator-pin:
	@bash scripts/orchestrator.sh pin "$(CREDENTIAL)"

# Install, enable and restart the Orchestrator runner user service.
orchestrator-runner:
	@bash scripts/orchestrator.sh runner

# Register the Orchestrator PermissionRequest hook in ~/.claude/settings.json.
orchestrator-hook:
	@bash scripts/orchestrator.sh hook

runner-check:
	@bash scripts/runner-check.sh

HUB_PORT = $(shell sed -n 's/^KVB_ORCHESTRATOR_PORT=//p' "$(HOME)/.local/share/kvb-orchestrator/.env" 2>/dev/null | tail -n 1)

# Print the terminal row of the first operator-scripts install; it runs nothing.
operator-scripts-install:
	@test -n "$(HUB_PORT)" || { echo "operator-scripts-install: run make orchestrator-install first"; exit 2; }
	@bash tools/operator-scripts-row.sh "$(HUB_PORT)"

# Show whether the agents-council watch hook is stuck.
watch-check:
	@bash scripts/watch-check.sh

# Param: MODE guarded or free, the agent mode every skill's configure step is set up for (kvb-mode setup).
# Param: REPO owner/name a script step such as the gh-agents check reads.
KVB_MODE_CLI = python3 skills/kvb-org-organize/scripts/kvb_mode.py

mode-setup:
	@test -n "$(MODE)" || { echo "usage: make mode-setup MODE=guarded|free [REPO=owner/name]"; exit 2; }
	@KVB_SKILLS="$(CURDIR)/skills" $(KVB_MODE_CLI) setup "$(MODE)" $(if $(REPO),--repo "$(REPO)")

# Param: MODE guarded (default) or free; one OK/WARN/FAIL line per declared step, exit 1 on any FAIL.
mode-check:
	@KVB_SKILLS="$(CURDIR)/skills" $(KVB_MODE_CLI) check "$(or $(MODE),guarded)" $(if $(REPO),--repo "$(REPO)")
