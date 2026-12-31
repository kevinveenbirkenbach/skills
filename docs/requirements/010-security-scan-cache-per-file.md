# 010 - Security Scan Cache per File

## User Story

As an agent running `kvb-check-security` on many branches and sessions, I
want the MEDUSA findings of every unchanged file reused under an exact
per-file key, so that one changed file rescans only that file and the same
file is never scanned twice across branches and sessions.

## Decisions (operator-confirmed 2026-11-14; do not re-litigate)

1. **Depends on**: quality 003 (the result store). Independent of 009 and
   011.
2. **Timing**: implementation starts once the running agent lanes are done
   and quality 003 has shipped its store.
3. **Today, measured**: `keyed()` in `scripts/security.py` hashes the script,
   the medusa binary's path, mtime and size, `PATH`, the files not covered,
   every `MEDUSA_*` variable and, per copied file, its tree path, repository
   path, mode and content; one entry per whole diff lives in
   `<council root>/security-cache/` for `CACHE_SECONDS` (24 h), and medusa
   runs with `--no-cache`. One changed file therefore rescans the whole diff,
   and an unchanged file on another branch or in another session is scanned
   again; the ModelAttackScanner needs 71.8 s for one 2949-line file.
4. **Key per file**: the sha256 of the file content, the medusa version
   (2026.7.0 today, from its dist-info), a digest of medusa's rule set (its
   `rules/` tree and the RULES that `security.py` reads from medusa's
   source) and the digest of `security.py`. No time expiry: the key changes
   whenever anything relevant changes. Rejected: the whole-diff key (today's
   behaviour); a 24 h expiry (a key that changes with every input needs
   none).
5. **What selects and runs a scanner joins the key (proposed)**: medusa
   picks scanners by extension, exact name, prefix and parent folder name
   (`ai_context_scanner`, `rag_security_scanner`, `mcp_config_scanner` and
   `agent_memory_scanner` read `file_path.parent.name`), and most scanners
   call external tools found on `PATH` (shellcheck, semgrep, gitleaks, trivy
   and more). The key therefore also holds the scanned tree path, the file
   mode, every `MEDUSA_*` variable and the resolved path, size and mtime of
   each external tool, as today's key holds `PATH`. Without them a moved file
   or a newly installed tool would reuse findings it never produced.
6. **Cross-file check first**: before any per-file entry is written, prove
   that medusa's findings for a file do not depend on other files of the
   scan tree; where a cross-file rule exists, the files it reads stay per
   diff. Found while drafting, medusa 2026.7.0: `trivy_scanner` runs `trivy
   fs` on the file's parent folder, `rust_scanner` walks up to `Cargo.toml`,
   `_find_config_file` in `scanners/base.py` walks up for tool
   configuration past the scratch tree into `/tmp`, and
   `docker_compose_scanner` runs in the file's folder. `medusa scan` has no
   flag that selects scanners, so a file that `FILE_SCANNERS` routes to a
   cross-file scanner stays in a per-diff group, keyed like today minus the
   expiry. The check is an acceptance criterion. Operator 2026-11-17:
   semgrep and gitleaks run over the whole tree but match within one file,
   so they count as file-local once `test_findings_file_local` shows it;
   their configuration files (`.semgrepignore`, `.gitleaks.toml`,
   `.gitleaksignore`) join `CROSS_FILE`. Rejected: semgrep and gitleaks as
   cross-file routes, which would leave nearly every code file per diff.
7. **Through the quality store**: entries are written and read with
   `quality store put` and `get` (quality 003) under tool `medusa`;
   `<council root>/security-cache/` goes away. A payload holds per finding
   only `rule`, `line` and `severity`, as quality decision 23 allows. `sha1`
   and `context` are line hashes, which decision 23 keeps out of stored
   data, so `security.py` recomputes them from the file after a hit; the file
   content is part of the key, so they come out identical.
8. **Incomplete scans are never cached**: a run with a non-zero exit, a FAULT
   or SKIP line, a `files_scanned` or `lines_scanned` shortfall, an
   unreadable report or a file never covered writes no entry for any of its
   files, as `scan()` does today.
9. **Accepted findings unchanged**: `security-accepted.jsonl`, `accept`, the
   rule, path, sha1 and context match and the score formula stay as they
   are.
10. **A store failure costs time only**: a missing quality binary or a store
    miss on error runs medusa as today; it never yields a score without a
    scan.
11. **Rejected: radio digest**. The operator rejected it on 2026-11-14:
    every radio message stays in full in the hooks, because each one is sent
    for a reason.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔬 A · Cross-file check"]
        A1["🧪 Scan fixtures alone and together"]
        A1 --> A2["📋 List cross-file routes"]
        A2 --> AF{"💬 Operator agrees with the list?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> B0
    subgraph B["🗝️ B · Per-file key and store"]
        B0{"📦 quality 003 store shipped?"}
        B0 -- "⏳ no: wait" --> B0
        B0 -- "✅ yes" --> B1["🧩 Key, payload, store calls"]
        B1 --> B2{"🧪 Unit and integration green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> B3{"⏱️ Unchanged diff under 2 s?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Cross-file check

- [ ] ~~`test_findings_file_local`: for a fixture set covering every
      `FILE_SCANNERS` route, each file's findings scanned alone equal its
      findings scanned inside the full fixture tree; every route where they
      differ is listed in `CROSS_FILE` in `security.py`.~~
      superseded by SOLE in shelf.py: only Python, JavaScript, Markdown
      and shell files are read alone. Measured with MEDUSA 2026.7.0 for
      these four: each file alone and all together gave the same 32
      findings (Python 16, JavaScript 13, Markdown 2, shell 1)
- [ ] ~~`CROSS_FILE` holds the routes of `trivy_scanner`, `rust_scanner` and
      `docker_compose_scanner`, the configuration names that
      `_find_config_file` looks up and `.semgrepignore`, `.gitleaks.toml` and
      `.gitleaksignore`, unless `test_findings_file_local` proves one of them
      file-local; the semgrep and gitleaks routes themselves are not in it.~~
      superseded by SOLE and SETTINGS in shelf.py: only Python,
      JavaScript, Markdown and shell files are read alone, every other
      kind and every settings file is read together, so no route has to
      be listed
- [x] `test_cross_file_group_rescans`: changing a sibling of a file in the
      per-diff group (a `Cargo.toml` next to a `.rs` file) rescans the group.
      (tests/test_security_shelf.py,
      test_files_that_are_read_together_are_scanned_together and
      test_a_settings_file_makes_every_file_count_as_changed)
      Proof: `tests/test_security_shelf.py`,
      `test_a_changed_cargo_file_scans_the_file_that_is_read_with_it_again`,
      `test_files_that_are_read_together_are_scanned_together` and
      `test_one_lost_record_of_files_read_together_scans_all_of_them`.

### Key

- [x] `test_key_per_file`: with 10 scanned files of which 1 changed, medusa's
      scratch tree holds that 1 file and the other 9 come from the store.
      (tests/test_security_shelf_branches.py,
      test_one_changed_file_of_ten_is_scanned_alone)
      Proof: `tests/test_security_shelf.py`,
      `test_an_edit_scans_the_edited_file_alone_and_answers_like_a_whole_scan`,
      with one edited file of three.
- [x] `test_key_across_branches`: an unchanged file on a second branch,
      scanned by a second process, hits without running medusa.
      (tests/test_security_shelf_branches.py,
      test_a_second_branch_scans_only_what_it_changed_and_scores_as_without_memory)
      Proof: `tests/test_security_shelf.py`,
      `test_a_file_a_second_branch_shares_answers_from_the_scan_of_the_first`.
- [ ] `test_key_parts`: each of content, medusa version, rule set digest,
      `security.py` digest, tree path, mode, a `MEDUSA_*` variable and an
      external tool's mtime changes the key.
- [ ] `rg -n CACHE_SECONDS scripts/security.py` finds nothing.
- [x] The medusa command line still carries `--no-cache`.

### Store

- [ ] ~~`test_store_payload_fields`: every stored finding holds exactly `rule`,
      `line` and `severity`.~~
      superseded by requirement 178, decision 2: the memory is
      review.sqlite3 of the council, not the quality store, so its rule
      about stored fields does not hold here
- [x] `test_hit_fingerprints_match`: `sha1` and `context` of a hit equal those
      of a fresh scan of the same file.
      (tests/test_security_shelf_branches.py, the same test: the answer
      from memory equals the whole scan, sha1 and context included)
      Proof: `tests/test_security_shelf.py`,
      `test_an_edit_scans_the_edited_file_alone_and_answers_like_a_whole_scan`,
      and `tests/test_security_runs.py`,
      `test_a_rescan_of_unchanged_files_reads_the_cache_and_any_edit_runs_medusa_again`.
- [x] `test_no_legacy_cache_dir`: a scan writes nothing under
      `<council root>/security-cache/`.
      (tests/test_security_shelf_branches.py,
      test_one_changed_file_of_ten_is_scanned_alone)
      Proof: `tests/test_security_shelf.py`,
      `test_a_scan_keeps_its_findings_in_the_review_store_and_in_no_folder`.
- [x] `test_store_missing_runs_scan`: without the quality binary, or with a
      store that errors, the scan runs and its output equals today's.
      (tests/test_security_shelf_branches.py,
      test_a_memory_that_is_gone_or_broken_starts_the_scanner_and_says_the_same;
      the memory is review.sqlite3 since requirement 178)
      Proof: `tests/test_security_shelf.py`,
      `test_a_store_that_errors_costs_a_scan_and_changes_no_word_of_the_answer`;
      since 178 decision 2 the store is a file of this repository and no
      quality binary takes part.

### Incomplete scans and accepted findings

- [x] `test_incomplete_caches_nothing`: a FAULT line, a non-zero exit, a
      `lines_scanned` shortfall, a SKIP line and an unreadable report each
      leave zero store entries for every file of that run.
      Proof: `tests/test_security_runs.py`,
      `test_an_incomplete_run_is_never_cached_and_never_scored`,
      `tests/test_security_coverage.py`,
      `test_a_file_medusa_never_covers_is_named_with_its_limit_and_never_cached`,
      and `tests/test_security_shelf.py`,
      `test_an_incomplete_partial_run_scores_nothing_and_keeps_nothing_of_it`.
- [x] The existing accepted-findings tests in `tests/test_security.py` pass
      unchanged, and `test_hit_accepts_like_scan`: a hit with an accepted
      finding leaves the score as a fresh scan does.
      (tests/test_security_shelf_branches.py,
      test_an_accepted_finding_counts_the_same_on_a_hit_as_on_a_scan)
      Proof: `tests/test_security.py` unchanged, and
      `tests/test_security_shelf.py`,
      `test_an_accepted_finding_from_the_store_leaves_the_score_as_a_fresh_scan_does`.
- [x] `test_hit_output_identical`: output line, `--json` and exit code of a
      hit equal those of a fresh scan of the same diff.
      (tests/test_security_shelf_branches.py, the same test)
      Proof: `tests/test_security_runs.py`,
      `test_a_rescan_of_unchanged_files_reads_the_cache_and_any_edit_runs_medusa_again`
      for `--json` and the exit code,
      `test_an_incomplete_run_is_never_cached_and_never_scored` for the output
      line, and `tests/test_security_shelf.py`,
      `test_an_edit_scans_the_edited_file_alone_and_answers_like_a_whole_scan`
      for the order of several findings.

### Speed and scope

- [x] A second `security.py` run over an unchanged diff holding the
      2949-line file that took 71.8 s finishes in under 2 s (`time`).
      (measured with MEDUSA 2026.7.0 and the first 2949 lines of
      `watch.py`: first run 208.6 s, second 0.98 s, same result)
- [ ] ~~The implementation's diff touches no file of `kvb-org-radio`.~~
      superseded by the wave that brought it (6aa69842) and repaired the
      radio beside it; shelf.py and security.py name no file of the
      radio

### Tests

- **Unit**
  - [ ] `test_key_parts`, `test_store_payload_fields` and the `CROSS_FILE`
        routing of `taken()` results.
- **Integration**
  - [ ] Real medusa on fixture trees with a temporary `XDG_CACHE_HOME`:
        `test_findings_file_local`, `test_key_per_file`,
        `test_key_across_branches`, `test_cross_file_group_rescans`,
        `test_incomplete_caches_nothing`, `test_hit_fingerprints_match`.
- **E2E**
  - [ ] ~~`tests/e2e/test_security_cache_e2e.py`: two worktrees of skills on
        branches sharing unchanged files; after the second `security.py` run,
        `quality store stats --tool medusa` counts new rows only for the
        files the second branch changed, and its score equals a run with the
        store removed.~~
        superseded by requirement 178: no quality store counts the rows
        any more. The same two worktrees, with the scan script and the
        memory as they are and a stand-in for medusa, are in
        tests/test_security_shelf_branches.py,
        test_a_second_branch_scans_only_what_it_changed_and_scores_as_without_memory
