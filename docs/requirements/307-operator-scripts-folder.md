# 307 - Operator Scripts Folder

## User Story

As the operator, I want one folder of operator-card scripts that every
agent references by name, so that I can trigger every operator card from
the GUI with my passkey, sudo ones included, and no command waits for me
in a terminal any more.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **One folder as SPOT**: every script an operator card runs lives in one
   folder with one `manifest.json`; an agent names a script and its
   parameters, never a free command. Rejected: scripts scattered in agent
   state dirs (today: `~/.local/state/agents-shared/tools/`,
   `~/.local/state/agents-shared/stage2/`, `/tmp/claude-1000/`), which no
   one reviews and the GUI cannot trust.
2. **Location**: the source lives in the skills repo as the top-level
   folder `operator-scripts/` beside `scripts/` (whose `runner-root/`
   already holds the root steps of 282). It is not under
   `skills/kvb-org-operator/`, because `scripts/install.sh` copies the
   whole `skills/` tree into the agents' skill dirs, which would leave a
   second, agent-writable copy of every script. `manifest.json` holds per
   script: `name`, `description`, `params` (JSON schema), `needs_root`,
   `sha256`. One signed install copies the folder root-owned and
   read-only to `/usr/local/lib/kvb-operator-scripts`. Rejected: a
   user-owned folder with a hash pin (a sandboxed agent can write it, only
   the pin protects); a pkgmgr package (slowest to change).
3. **sudo from the GUI**: `/etc/sudoers.d/kvb-operator-scripts` lets the
   hub runner user run only the installed scripts without a password:
   exact paths, no shell, no wildcard that matches another file. The
   runner checks the params against the manifest schema and the file
   against its `sha256` before `sudo -n`; the operator's passkey on the
   card is the authorisation. Rejected: a polkit/pkexec desktop dialog
   (needs the operator at the machine); sudo stays CLI-only (the status
   quo the operator wants gone).
4. **New scripts**: an agent adds the script and its manifest entry in the
   skills repo; the operator approves the commit card (diff and MEDUSA);
   one install card then copies it. Until installed, the agent's card
   shows "not installed yet". Rejected: a staging dir promoted in the GUI
   (skips the repo review).
5. **Migration**: `swap_relief.sh`, `set_epp.sh`, Main's `slow-diag.sh`
   and Stage's `fetch-job-log.sh` move into the folder. `operator.py add`
   takes `--script NAME --param KEY=VALUE` instead of `--command`; the
   `CLI ONLY` rows for these scripts disappear.
6. **Root wrapper checks the passkey proof (security)** (card f41c8d15):
   the hub runner is a systemd user unit of the operator's uid, the uid
   every agent runs as, so a sudoers entry for that uid alone would let an
   unsandboxed agent command call the scripts without a passkey. The
   sudoers file names one root-owned entry point, `kvb-opscript`, which
   verifies the passkey proof (approvers and replay store root-owned under
   `/etc/kvb-operator-scripts/`), the schema and the `sha256` itself before
   it runs the named script. The runner's own checks stay as the first
   line. Rejected: a dedicated system user like `kvb-runner` of 282
   (depends on 282, larger change), both together (most work for no gain
   over the proof check).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📁 A · Folder and manifest"]
        A1["🧩 operator-scripts/ + manifest.json"] --> A2["🔁 Move the four scripts, drop inner sudo"]
        A2 --> A3{"🧪 Manifest + schema unit tests green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🔐 B · Root install and sudoers"]
        B1["📦 Signed install to /usr/local/lib"] --> B2["🛡️ sudoers file, kvb-opscript entry"]
        B2 --> B3{"🧪 visudo -cf + hash/param refusals green?"}
        B3 -- "🔴 no: fix" --> B1
    end
    B3 -- "🟢 yes" --> C1
    subgraph C["🖱️ C · Cards from the GUI"]
        C1["🧩 operator.py add --script"] --> C2["🏃 Runner: schema, sha256, sudo -n"]
        C2 --> C3["🏷️ Not installed yet state"]
        C3 --> C4{"🧪 Integration + E2E green?"}
        C4 -- "🔴 no: fix" --> C1
        C4 -- "🟢 yes" --> CF{"💬 Operator runs set_epp from a card?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Folder and manifest

- [x] `operator-scripts/manifest.json` exists in the skills repo and lists
      `swap_relief`, `set_epp`, `slow_diag` and `fetch_job_log`, each with
      `name`, `description`, `params`, `needs_root` and `sha256`.
- [x] For every entry, `sha256sum operator-scripts/<file>` equals its
      `sha256` (a unit test recomputes all of them).
- [x] The params schemas use only the supported subset (`type` string or
      integer, `enum`, `pattern`, `minimum`, `maximum`, `required`); a
      manifest with any other keyword is refused at load.
- [x] `set_epp` takes `epp` with `enum` [default, performance,
      balance_performance, balance_power, power]; `swap_relief` takes
      `headroom_mb` as an integer from 256 to 16384.
- [x] No script contains `sudo` (`grep -n sudo operator-scripts/*.sh`
      prints nothing): a `needs_root` script already runs as root.
- [x] No `needs_root` script takes a path parameter; `slow_diag` and
      `fetch_job_log` write to stdout, and the runner keeps the output in
      the job log of 112.
- [x] `scripts/install.sh` does not copy `operator-scripts/` anywhere
      (grep for `operator-scripts` in it finds nothing).

### Root install and sudoers

- [ ] After the install card, `stat -c '%U:%G %a'` on
      `/usr/local/lib/kvb-operator-scripts` and every file in it prints
      `root:root` with no group or other write bit.
- [ ] No file in the installed folder is writable by the agents' uid
      (`find /usr/local/lib/kvb-operator-scripts -writable` run as that uid
      prints nothing).
- [x] The install copies only files whose `sha256` matches the list the
      operator's passkey signed on the install card; one changed byte
      aborts the install and leaves the old folder in place.
- [x] `visudo -cf /etc/sudoers.d/kvb-operator-scripts` exits 0, and the
      install runs that check before it moves the file into place.
- [x] The sudoers file names only absolute paths inside
      `/usr/local/lib/kvb-operator-scripts`, contains no `*`, `ALL` command
      spec, shell, `sudoedit` or `SETENV`, and is mode 0440 root:root.
- [ ] `sudo -n -l` as the runner user lists exactly the entries of the
      sudoers file and nothing else.
- [x] The first install is one terminal step, the row that
      `make operator-scripts-install` prints: it compares the installer, its
      library and the digest of the tree before root works; every later
      install runs as a card.

### Runner

- [x] The runner refuses a script whose installed `sha256` differs from
      the installed manifest; the card shows the refusal and nothing runs.
- [x] The runner refuses params outside the schema (unknown key, wrong
      type, value outside `enum`, `pattern` or range, a missing required
      key) before `sudo -n`.
- [x] The runner builds the argv itself (`sudo -n <installed path>
      <params in manifest order>`, or without `sudo -n` for
      `needs_root: false`) and never passes it through a shell.
- [x] A `needs_root` script runs only with a valid passkey proof over the
      script name, params, `sha256` and a fresh nonce; a replayed proof is
      refused.
- [x] With decision 6 confirmed: `sudo -n kvb-opscript` called by the
      agents' uid without a valid proof exits non-zero and runs nothing.

### Cards and migration

- [x] `operator.py add --script set_epp --param epp=power` adds a row with
      `script` and `params` fields, `terminal` unset, and a shown command
      equal to the argv the runner will run.
- [x] `register.runnable()` returns True for an installed script row
      although its shown command holds `sudo`; `PROMPTED` no longer marks
      such a row terminal.
- [x] `operator.py add --script <name>` for a name absent from the
      installed manifest but present in the repo manifest adds the row,
      and `jobs.row_blocked()` returns "not installed yet"; the hub card
      shows it and offers no run button.
- [x] `operator.py add --script <unknown>` fails with the list of known
      names.
- [x] `operator.py add --command 'sudo …'` for a command a manifest script
      covers fails and names that script.
- [ ] `~/.local/state/agents-shared/tools/swap_relief.sh`,
      `~/.local/state/agents-shared/tools/set_epp.sh`,
      `~/.local/state/agents-shared/stage2/fetch-job-log.sh` and
      `/tmp/claude-1000/slow-diag.sh` are gone after the migration, and no
      open operator row references them.
- [ ] `operator.py list` shows no open `CLI ONLY` row for the four
      migrated scripts.

### Tests

- **Unit**: manifest load (valid, unknown keyword, wrong `sha256`, missing
  field), schema checks per type with negative controls, argv building
  (no shell, manifest order), the sudoers renderer (no wildcard, only
  installed paths, `visudo -cf` on the output where `visudo` exists),
  `operator.py add --script` (known, unknown, not installed, covered free
  command refused), `runnable()` and `row_blocked()` for script rows.
- **Integration**: the runner against a temporary installed folder and a
  fake `sudo` on `PATH`: a tampered file, a param outside the schema and a
  replayed proof each run nothing; a valid card runs the script once and
  posts its output.
- **E2E**: a `set_epp` card in Match shows the EPP dropdown values from the
  schema, the passkey signs once, and the job log shows the run; a card
  for a not-installed script shows "not installed yet" and no run button.
