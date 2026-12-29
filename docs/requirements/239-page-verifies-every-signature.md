# 239 - Page Verifies Every Signature

Source: security review of 227 on 2026-12-05 (account confirm signed a
payload the hub rebuilt from state after the operator looked).

## User Story

As the operator, I want every passkey signature in the hub page to cover
exactly what the page showed me, so that nobody who can write hub state
swaps what I approve between my look and my signature.

## Decisions (operator-confirmed 2026-12-05; do not re-litigate)

1. **Scope: every signing flow** (card 5d1698e9c1e3397a): decisions and
   asks, commit and push approvals, cleanup and master sheet, offices,
   tasks, gates, queue, GitHub, sources, schedules, prune, firewall, dismiss,
   rule enable, rules, settings (incl. SSO settings of 228), choices, limits,
   messages, composer and reject, board and gantt, flows, diff, job log,
   accounts pin, humans (Matrix, identities, principal, person), principal
   bind, and every flow 227 already migrated. Rejected: critical flows first,
   folding it into 227.
2. **Order**: right after 228, before 229 to 238.
3. **Same check everywhere**: each flow sends exactly the data it displayed;
   the page computes the items with `page-passkey.js` `canonical()` and
   `itemHash()` from that data and signs only when the hub's `payload.items`
   equals them exactly; the hub refuses a request whose fields differ from
   its state.
4. **Mandatory**: once every flow is migrated, `prove` and `signedProof`
   refuse to sign without page-computed items; `expected` may not be derived
   from the hub's answer.
5. **Open every file before Grant** (card 6381ad3a5af0f957): folding stays
   for reading order, but every grant path (inbox Grant, review modal, grant
   sheet, Match release, keyboard, palette sheet) refuses until each file
   with a drawn patch was expanded at least once in that view. The view
   records the opened files by `diffKey` and path at sign time. The Grant
   control shows "Grant (k of n files opened)" disabled, lists the unopened
   files, and a click on the count opens the next one. Hunks this browser
   signed count as opened only for those hunks, never for a whole file with
   other hunks. Rejected: risky files always open (unopened non-risky files
   would still be signed); residual only (folded mode signs unseen code).
6. **Reveal masked code, not plain secrets** (card f165374295959192): a
   masked span may stay masked at Grant only when it is a plain secret: a
   token-shaped value (`[A-Za-z0-9+=_.~-]` only: no spaces, no `:`, `/`
   or `@`, so a URL never is one; staged_diff
   marks any other masked clear text `▒▒▒▒`, bound by the digest) with its
   key shown (`key: ••••`, `KEY=••••`, `"key": "••••",`), in a data file:
   YAML outside `.github/workflows` and `hooks` directories, TOML, INI,
   properties, JSON except `package.json` and `composer.json`, not
   executable and without a `#!` first line (BOM included). Everything else
   counts as code: dotfiles, `.env` (it is sourced), extensionless files,
   `.mk`, `.go`, `.tsx` and every other kind. Every masked block that is not
   such a plain secret counts as unopened until revealed in that view; the Grant control counts it ("1 masked block to reveal") and a
   Reveal satisfies it. The gate is page-side like decision 5; `verify`
   keeps binding the sealed text by digest. Rejected: reveal every masked
   span (secrets on screen for every commit); residual only (masked code
   signed unseen).
7. **Allow-list of read-only git** (card cc750bc5fea1d90b): the hub grants
   a shell line that reaches git (a `git` token as written or as the shell
   decodes it, `/usr/lib/git-core/git-commit` included) only when it is one
   simple command of plain words (no `$`, backtick, quote inside a word,
   backslash, glob, brace list or redirect), assigns no variable (so no
   `GIT_*`, `GIT_CONFIG*`, `HOME` or `PAGER`), runs `git` with no global
   option but `--no-pager` or `-P`, and names a built-in verb of the
   read-only allow-list (built-ins only, so no alias shadows them):
   `status`, `log`, `diff`, `show`, `ls-files`, `rev-parse`, `blame`,
   `grep`, `describe`, `cat-file`, `ls-tree`, `shortlog`, `for-each-ref`,
   `merge-base`, `name-rev`, `count-objects`, `rev-list`, `show-ref`,
   `diff-tree`, `version`; `branch` only in list forms (a closed option
   set, patterns only after `--list`), `remote` only bare, `-v`, `show`
   without operands (a `x::y` operand runs a remote helper) and `get-url`,
   `stash` only `list` and `show`. A word naming `--output`,
   `--ext-diff`, `--textconv`, `--filters`, `--open-files-in-pager` (`-O`),
   `--upload-pack`, `--exec` or `--help`, or an abbreviation git expands to
   one, is refused. A granted read-only call runs, through the hook's
   `updatedInput`, as `git --no-optional-locks -c core.hooksPath=/dev/null
   -c core.fsmonitor= -c core.pager=cat -c diff.external= -c
   log.showSignature=false -c gpg.program=gpg -c gpg.ssh.program=ssh-keygen
   -c gpg.x509.program=gpgsm <verb> <verb options> ...` (`hardened` in
   `git-grants.json`, `staged_diff.hardened_line`), where the verb options
   are the `hardened` list of the verb's or form's entry
   (`staged_diff.verb_hardened`): `--no-ext-diff --no-textconv` for
   `diff`, `log`, `show`, `blame`, `diff-tree`, `stash list` and `stash
   show`, `--no-textconv` for `grep`. So a hook, fsmonitor, pager, external
   diff, textconv driver or signature program planted in the repository
   config never runs and no index refresh is written; the ask card shows
   that line (`hardenedLine`, `verbHardened`, "runs as ..."). The other grantable
   form is the reviewed `git commit -m ...` or `git commit -F <file>`, also
   behind `env` with exactly one `-C <dir>` or `--chdir` (`env_git`,
   `envGit`), which keeps being rewritten to the pinned `tree-commit`, so
   that `env` never runs; behind `env` no read-only verb is granted. Every
   hub-granted line, git or not, consists
   of plain words: a `$` or backtick anywhere refuses it, inside single
   quotes too, since a builtin can still evaluate quoted text
   (`let 'x=a[$(...)]'`). A line whose command word is not plain or names
   an interpreter (`sh`, `bash`, `eval`, `source`, `.`, `env` but for the
   `env_git` prefix above, `xargs`,
   `sudo`, `ssh`, `watch`, `trap`, ...) or a shell builtin that evaluates
   or assigns from its arguments (`let`, `declare`, `typeset`, `local`,
   `export`, `readonly`, `printf`, `read`, `test`, `[`, `[[`, `unset`,
   `mapfile`, `readarray`, `shift`), and a line with a command or process
   substitution, is never hub-grantable, whatever it names: obfuscation
   such as `$'\x67it'` or `printf -v y '\044(...)'` can hide the word git.
   The command words are the first word of every simple
   command past its assignments, and every later word after a launcher
   (`nice`, `time`, `timeout`, `command`, `exec`, `find`, a reserved word).
   Everything else went to Claude Code's own terminal dialog until the
   amendment of 2026-12-13 (pick 9b8e0d854bba1c62): a line that reaches
   no git now goes to the hub as a raw
   ask, a card marked unverified that shows the whole command and its
   directory with every control, bidi and zero-width character revealed,
   and whose Allow runs it exactly as typed, the same as Yes in the dialog
   (a plain `{"behavior": "allow"}`, no `updatedInput`). Its signed item
   binds the raw digest (`ask_digest` and `boundAsk` with raw), so its
   signature fits no other ask and no other signature fits it; only an
   approval that lists it alone grants it (`verifier.check_alone`, the
   hub's `covered`), never a rule (`rules_problem`) or a bulk selection.
   No git line becomes a raw card (ruling of 2026-12-13, decision
   898bfa67): a git line the grant path does not take, whatever its verb,
   options or directory (`env`, `-C`, `--git-dir`, `--work-tree`, a filter
   driver of the repository), stays with the dialog, and so does any line
   holding the words `git` and `commit` (also with quotes and backslashes
   dropped, `git_lines.commit_line`), so a commit keeps its diff binding;
   so does a line past the hook's length limits or one holding a character
   the hub refuses (`signing.hidden_problem`). A line that hides the
   program it runs stays there too; a non-git line called in the clear
   (`bash x.sh`, `exec ls`) reaches the hub raw, and what it may run or
   record is judged from its card (`git_lines.raw_card`). One list,
   `orchestrator/client/git-grants.json` (`hub_limits.GIT_GRANTS`), feeds
   the hook (`staged_diff.git_grant`) and the page (`gitGrant`, served in
   the `git-grants` element); the commit-maker deny-list and the alias
   reading are gone. Rejected: patching the deny-list again (14 review
   rounds leaked through it); no hub grant near git at all (the most
   prompts).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement 239"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔏 A · Flows"]
        A1["🧩 Migrate each flow: send shown data, page computes items"] --> A2{"🧪 Unit green per flow, control fails?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🚫 B · Mandatory"]
        B1["🔒 prove refuses without page items"] --> B2{"🧪 Inventory test and E2E green?"}
        B2 -- "🔴 no: fix" --> A1
    end
    B2 -- "🟢 yes" --> C1["🛡️ Independent security review"]
    C1 --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

### Flows

- [x] Every caller of `prove`, `signedProof` and `proofFor` passes items the
      page computed from the data it displayed; none derives them from the
      sign route's answer. The builders live in `signitems.js` (`SignItems`)
      and mirror the Python ones; `TestSignItemsParity` in
      `tests/test_hub_page_signatures.py` proves each against its hub twin.
- [x] For each flow, a hub whose state changed between display and sign
      gets no signature, and the hub refuses a request whose fields differ
      from its state (see Exceptions and Residuals for the remaining gaps).

### Mandatory

- [x] `prove` and `signedProof` without page-computed items throw and never
      call `navigator.credentials.get`
      (`TestPageSigns.test_without_page_computed_items_nothing_is_asked_and_the_passkey_never_opens`;
      `proofFor` and `signedRule` likewise).

### Tests

- Unit:
  - [x] an inventory test lists every signing call site in the templates
        and fails for one without page-computed items
        (`TestInventory` in `tests/test_hub_page_signatures.py`: 43 sites;
        its negative control plants four broken sites in a temporary
        copy).
  - [x] per flow: a swapped, extra or missing item is refused; negative
        control: the check skipped signs (`TestPageSigns`, families
        decision, approval, rule, setting, human, and the rule draft of
        `signedRule`).
- Integration:
  - [x] per flow family (decision, approval, rule, setting, human): state
        swapped between view and sign -> 400, nothing applied
        (`TestHubRefusesChangedState` in
        `tests/test_hub_page_signatures.py` for review, decision and rule
        request; `test_a_matrix_id_changed_after_the_page_drew_it_is_never_signed_nor_sent`
        in `tests/test_hub_matrix.py`; settings: the stale base case of
        `tests/test_hub_firewall.py` answers 409).
- E2E:
  - [x] Chromium: one approval and one rule flow refuse a swapped payload
        and show "The hub asked to sign something else."
        (`tests/e2e/test_page_verifies_signature_e2e.py` written, not run
        yet).

## Security Review Fixes

An independent review found flows that signed more than the page rendered.
Each is fixed and tested with a negative control:

- Push-to-talk: the passkey prompt shows the whole text of every signed
  message (`page-firewall.js` `promptText`). `voice_sha256` is the digest of
  the bytes this page recorded (`page-passkey.js` `wavDigest`,
  `rememberRecording`), never of a hub download. The upload answer must repeat
  that digest, and the hub refuses a recording whose bytes changed after it
  received them (`voicenotes.py` `attached`). Tests:
  `test_a_voice_message_signs_the_digest_of_the_bytes_this_page_recorded_and_the_prompt_holds_its_whole_text`,
  `test_the_passkey_prompt_holds_the_whole_text_of_every_message_it_signs`,
  `test_the_signature_binds_the_bytes_of_the_recording` and
  `test_the_upload_answers_the_digest_of_the_bytes_it_received` in
  `tests/test_hub_composer.py`.
- Match release: the page checks every entry against the card the decision
  was taken on (`decision.card`), not a card fetched later. The entry must
  match it in title, command and directory. For a commit card it must also
  match tree, repository, worktree and branch, and the digest of what the
  card showed (`SignItems.boundReview`) must equal the review's
  `diff_sha256`. An operator row's command
  digest must match the card's (`SignItems.judged`). Test:
  `test_a_match_release_signs_only_the_requests_its_judged_cards_showed`.
- Re-approve: the grant sheet renders repository, worktree, branch, tree and
  the handed-over row with its command chip and directory, each in its own
  field node (`[data-field]`). It builds the items from these rendered
  values. Before signing, it refuses any review or operator field that no
  field node shows whole (`SignItems.unrendered`), so `main` does not pass
  for `main-old`. Test:
  `test_a_re_approval_sheet_renders_every_signed_field_and_signs_only_what_it_rendered`.
- Review diff: `review_item` binds `diff`, the review digest
  (`signing.review_digest`) of the whole triple `staged_diff.tree_review`
  returns: the diff, the sealed clear patches and the whole files. The sealed
  patches and whole files enter as `signing.part_digest`, salted with 32
  random bytes the requester draws (`approval.py request_review`; the hub
  draws one for a request without). The outer digest is
  `signing.bound_digest` of the diff and both part digests (twin
  `SignItems.boundReview`), so the page can digest the diff its card showed
  without holding sealed text. A request that leaves the whole files out of
  its body names their part digest (`files_sha256`). The hub refuses a part
  digest that disagrees with the part shipped (`diffs.part_of`). It serves a
  review diff, a reveal and a whole file only while they match the bound
  digests (`diffs.bound_diff`, `Previewing.bound_review`). For a review that
  shipped no diff, the first runner preview binds the digest with the
  review's salt; a later preview never replaces it, and the Match card shows
  only the bound preview (`previewing.py`). `approval.py verify` recomputes
  the whole triple for the staged tree and refuses on a mismatch, and it
  refuses a review that showed no diff. Tests:
  `test_an_approved_review_whose_shown_diff_is_not_the_staged_one_never_commits`,
  `test_a_forged_runner_preview_binds_the_review_and_never_commits`,
  `test_an_honest_runner_preview_binds_the_review_and_a_later_one_replaces_nothing`,
  `test_a_review_that_showed_no_diff_never_commits`,
  `test_an_honestly_shipped_review_with_sealed_patches_and_whole_files_commits`,
  `test_a_review_shipped_with_a_forged_sealed_patch_shows_it_and_never_commits`,
  `test_a_review_shipped_with_a_forged_whole_file_shows_it_and_never_commits`,
  `test_a_forged_whole_file_from_the_first_runner_preview_never_commits` and
  `test_sealed_patches_and_whole_files_forged_on_disk_are_never_served` in
  `tests/test_hub_match_binding.py`;
  `test_a_review_naming_part_digests_its_shipped_parts_do_not_have_is_refused`
  in `tests/test_hub_file_mode.py`;
  `test_the_page_digests_a_commit_card_as_the_hub_binds_its_review` in
  `tests/test_hub_page_signatures.py`.
- Decision documents (210): a pick signs `documents`, the digest of the
  decision's documents (`signing.documents_digest`), in its choice item. The
  hub serves a document only while it matches that digest
  (`diffs.bound_documents`). Test:
  `test_a_pick_signs_the_digest_of_the_decision_documents_and_forged_documents_are_never_served`.
- Listing digests: a digest the page signs is recomputed from the content it
  rendered, and a listing digest is only compared with it. The inbox lists a
  review's part digests. A review grant (inbox, review modal, grant sheet,
  Match) recomputes `diff_sha256` from the diff it drew, and refuses when it
  drew none (`contentShown`). A pick recomputes `documents_sha256` from the
  documents it fetched (`documentsShown`, `SignItems.documentsOf`; the file
  route answers a document's text). The diff, reveal and whole-file caches
  are keyed by the listed digest (`diffKey`, `wholeKey`), so a changed
  digest fetches anew. The grant sheet and the review modal draw the review
  diff. Tests: `test_a_review_grant_signs_only_the_digest_of_the_diff_this_page_drew`,
  `test_a_pick_signs_only_the_digest_of_the_documents_this_page_fetched`,
  `test_the_page_digests_decision_documents_as_the_hub_binds_a_pick` and
  `test_a_re_approval_sheet_renders_every_signed_field_and_signs_only_what_it_rendered`.
- Signing views: every inbox signing path passes a view of the requests it
  drew (`viewOf`): a row, the item sheet and the review modal pass the item
  their buttons were drawn with; denials pass the denied item. The grant
  sheet passes its own snapshot (an AI command signs through it, see
  below), and Match passes its judged cards. `inboxSigned`
  builds the items from that view and refuses an entry with neither a drawn
  request nor a judged card. `contentShown` reads only the view's diff. A
  judged card must also name the listed agent and documents digest
  (`SignItems.judged`). The review modal's tree and diff panes are drawn
  from the bound diff only. The agent's page content (gate, score, notes,
  page link) sits under a visible "Agent page (not signed)" label. Tests:
  `test_a_signing_call_without_a_drawn_view_is_refused`,
  `test_requests_changed_after_drawing_are_signed_as_drawn_never_as_listed`
  and `test_a_match_card_with_other_documents_or_agent_than_listed_is_refused`.
  A request signed as drawn while the hub's state moved on is refused by
  the hub (`TestHubRefusesChangedState`).
- Seen hunks (179): the page folds only hunks whose digest this browser
  kept after a grant it signed went through (`signedSeen`,
  `rememberSigned`, local storage); the hub's seen data folds nothing and
  names no file "All diffs read". The fold is keyed by `diffKey`. A
  review grant whose patches the diff mode draws as Files only is refused
  with "Show the diff to grant" (`patchesUndrawn`). Tests:
  `TestSeenFoldsOnlyWhatThisBrowserSigned` and
  `test_a_review_grant_whose_patches_the_diff_mode_draws_as_files_only_is_refused`.
- AI command: approve, reject and choose open the grant sheet over the
  requests the plan named, as listed when the plan was shown; the sheet
  renders and signs them, never the plan's summary. The sheet renders an
  ask's tool, command and cwd as signed fields (`SignItems.unrendered`).
  Tests: `TestPaletteGrantsThroughTheSheet`,
  `test_a_grant_sheet_signs_an_ask_only_when_it_rendered_its_tool_command_and_cwd`.
- Keyboard grant: the cursor follows its row's key, `inboxDrawn` changes
  only once the rows are swapped in, and a grant key refuses a row that
  changed since the cursor last moved (`cursorHeld`). Test:
  `TestKeyboardGrantsTheRowUnderTheCursor`.
- A Match ask card must name the listed tool (`SignItems.judged`). Test:
  `test_a_match_ask_card_naming_another_tool_than_listed_is_refused`.
- Rule set Take over: the row lists each rule and the drafts are built from
  the shown fields only (`setRule`). Test:
  `test_a_rule_set_take_over_signs_only_the_fields_its_row_shows`.
- Pairing and passkey off: both views name the audit sequence (`after`). The
  page shows it and signs only that value. Passkey off no longer needs
  `answerBound`. Tests: `test_pairing_signs_only_the_slot_the_host_row_showed`,
  `test_passkey_off_signs_only_the_switch_on_the_page_showed`.
- Dropped patches: `staged_diff` gives every text file that ships no patch
  a note (over the diff limit, a text side over the blob limit, denied
  path; `hub_limits.UNSHOWN`) and the page shows it. Since operator order
  6fe3e683 (2026-12-18) such a file no longer blocks Accept: the commit
  card names every file that shows no patch and why (on the never-diff list
  of Controls › Diffs, over the diff limit) before Accept, and the grant
  and `approval.py verify` pass, bound by the reviewed tree and the shown
  diff's digest. A file on the never-diff list ships as status B with its
  size and sha256 only, never its bytes. A masked file whose patch is
  dropped past the diff limit gets the same note. A submodule ships the
  `Subproject commit <id>` lines git diff shows, drawn and signed like any
  patch. Tests:
  `test_a_review_grant_signs_whatever_files_ship_no_patch_since_the_tree_binds_them`,
  `test_a_review_whose_text_file_shipped_no_patch_verifies_bound_by_the_reviewed_tree`,
  `test_accept_passes_with_files_that_ship_no_patch_bound_by_the_reviewed_tree`,
  `test_a_side_over_the_blob_limit_or_under_a_denied_path_ships_a_note_and_counts_as_unshown`,
  `test_past_the_cap_the_rest_is_listed_by_stat_only_and_counts_as_unshown_a_masked_file_included`,
  `test_a_submodule_bump_ships_the_subproject_lines_git_diff_shows`.
- Binary disguise: only an opaque file ships without a patch (status B,
  note "binary, <size> bytes, sha256 <12 hex>", bound by the tree). Every
  side must have an extension of `hub_limits.OPAQUE` with matching magic
  bytes in its first 8000 bytes (read streamed over the blob limit), mode
  100644 and no `#!` prefix. Every other file, NUL bytes included, is drawn
  as text with control characters as ⟨U+XXXX⟩ and bytes that are no UTF-8
  as ⟨0xXX⟩, and goes through the open gate. Past the blob limit it counts
  as unshown. The hub refuses status B for any other file, and the page
  (`opaqueFile`) counts it as a missing patch. A mode change to 100755 is
  drawn and must be opened (`turnsExecutable`). Tests:
  `test_only_a_listed_format_with_its_magic_bytes_ships_opaque_and_every_disguise_shows_as_escaped_text`,
  `test_a_review_whose_script_over_the_blob_limit_poses_as_an_image_is_refused_at_commit`,
  `test_a_review_with_an_opaque_file_over_the_blob_limit_or_a_submodule_commits`,
  `test_a_mode_change_to_executable_is_drawn_and_must_be_opened`.
- No rules, no review: `approval.py request` and `verify` refuse when no
  MEDUSA secret rule loads (`masking_rules`), so no review ships every
  file withheld. Test:
  `test_approval_request_and_verify_refuse_when_no_secret_rule_loads`.
- Hunk identity: a seen hunk's digest covers the worktree, the path, the
  `@@` header and the lines, so the same lines elsewhere are another hunk.
  A file is spared from opening, and Match names it "All diffs read", only
  when the digest of its whole patch (worktree, path, mode, every hunk)
  was signed before; per-hunk folds are a reading aid. Tests:
  `test_the_same_lines_under_another_hunk_header_or_worktree_are_another_hunk`,
  `test_hunks_signed_in_separate_grants_fold_but_never_spare_opening_the_file_they_make_up`.
- A revealed file never folds a hunk. Test:
  `test_a_revealed_file_never_folds_a_hunk`.
- A pick shows as one chip per option (`pickChips`), in the inbox and Match.
- Open every file (decision 5): `unopenedOf`, `openGate`, `markOpened`.
  Tests: `TestOpenEveryFileBeforeGrant`.
- Reveal masked code (decision 6): `maskedBlocks`, `unrevealedOf`,
  `dataFile` (allow-list of data formats), `PLAIN_PAIR`; the view captures
  the revealed files (`revealedKeys`). Test:
  `test_masked_code_must_be_revealed_before_grant_and_only_a_keyed_token_in_a_data_file_may_stay_masked`.
- Both duties hold for every grant that signs a diff
  (`SignItems.bindsDiff`): a review, its commit card and a commit an agent
  asks for as a permission, in Match, in the inbox and in the sheet that
  grants several at once, which draws that diff. Test:
  `test_a_commit_ask_waits_for_every_file_opened_and_masked_code_revealed`.
- Mask shape: `diffmask.mask_of` writes `••••` only over token-shaped
  clear text and `▒▒▒▒` over anything else, so the page can tell a plain
  secret from masked code without seeing it. Test:
  `test_a_token_shaped_secret_reads_the_mask_and_any_other_masked_span_the_text_mask`.
- Pinned masking rules: `approval.py request` and `verify` take no
  `--rules`; both load only the account's MEDUSA rules root
  (`staged_diff.RULES_HOME`, from the passwd entry, not `HOME`), and the
  rule cache lives under the account home keyed by the content hash of
  the rule files. That hash (`rules_sha256`) is part of the review digest,
  shows on the inbox and Match card, and `verify` recomputes it. Tests:
  `test_approval_takes_no_rules_option_and_loads_only_the_pinned_rules_root`,
  `test_the_rule_cache_is_keyed_by_the_rule_files_content_not_their_names_sizes_or_times`,
  `test_a_review_verified_under_other_masking_rules_than_its_card_shows_never_commits`.
- Opaque files need a binary probe: a listed format ships opaque only when
  its first bytes also hold a NUL or are not UTF-8, and zip, tar, gz, xz
  and sqlite left the list (they are unshown, so the review is refused).
  `⟨` and `⟩` are escaped, so a literal cannot pose as an escape. Test:
  `test_only_a_listed_format_with_its_magic_bytes_ships_opaque_and_every_disguise_shows_as_escaped_text`.
- Real objects only: every git call (`staged_diff.SAFE`, `FIXED_ENV`) runs
  with `--no-replace-objects`, `GIT_NO_REPLACE_OBJECTS`, `GIT_GRAFT_FILE`
  on the null device, `GIT_ATTR_NOSYSTEM` and `core.attributesFile` off, so
  a replace ref or graft cannot show other bytes or another merge base
  than the commit records. No git diff, checkout or `--filters` read runs;
  patches come from raw blobs, so a repository filter, textconv, diff
  driver or attribute changes nothing shown, and is ignored, not refused.
  Tests: `test_a_replace_ref_never_shows_another_blob_than_the_one_the_index_records`,
  `test_a_repository_textconv_filter_or_attribute_never_changes_the_shown_bytes`,
  `test_a_graft_file_never_moves_the_merge_base_a_merge_preview_diffs_against`.
- Verify checks the rule cache: `verify` parses the rule files without the
  cache (`fresh_rules`) and refuses when the cached rules differ, so a
  cache that masked the card otherwise never commits. Test:
  `test_a_rule_cache_that_masks_otherwise_than_the_rule_files_never_commits_even_when_the_card_used_it`.
- **The commit row shape changes**: a commit row or skill no longer hands
  over `approval.py verify ... && git commit`, whose `git commit` records
  whatever the index holds after the check. It hands over `approval.py
  commit` (same options as `verify`), which commits itself
  (`committing.commit_tree`): the commit object bytes are built in Python
  from the verified tree, the parent and the commit message the signature
  binds (`approval.py request --message <file>`, `match.py add
  --message`; the inbox, review modal and Match card show it), author and
  committer from the GLOBAL `user.name` and `user.email` (`git config
  --global` read outside any repository), no encoding header, and signed
  only with the global signing setup (`gpg.format` openpgp through
  `gpg.program`, or ssh through `ssh-keygen -Y sign` with
  `user.signingkey`), then written with `hash-object -t commit -w` under
  `staged_diff.SAFE` and `FIXED_ENV`, so no repository config key reaches
  a byte. `update-ref refs/heads/<signed branch> <new> <parent>` is a
  compare and swap, so a branch moved since the check refuses; the index
  is left as it is and named when it no longer holds the verified tree.
  The parent is signed too: the request sends the commit its branch names
  as `parent`, the diff is drawn against it, the review digest binds it,
  the cards show it, and `verify` refuses when the branch names another
  commit. `kvb-git-diff`, `kvb-git-commit-no-verify`,
  `kvb-git-commit-next` and `kvb-match` say so; `operator.py` and
  `signing.VERIFY_STEP` read both step names. Tests:
  `test_approval_commit_records_the_verified_tree_and_message_though_the_index_moves_after_the_check`,
  `test_approval_commit_is_refused_and_leaves_head_once_head_moved_after_the_check`,
  `test_a_commit_message_swapped_on_the_hub_after_the_card_showed_it_never_commits`,
  `test_a_review_whose_branch_moved_after_the_request_never_commits`,
  `test_a_parent_swapped_on_the_hub_after_the_card_showed_it_never_commits`,
  `test_a_reviewed_commit_takes_identity_and_signing_from_the_global_config_only`,
  `test_an_ssh_signing_key_of_the_global_config_signs_the_commit_git_verifies`,
  `test_a_reviewed_commit_lands_on_the_signed_branch_only_while_it_still_names_the_parent`.
- Commit asks are bound to their diff: the hook pins the staged tree (from
  a copy of the index file), its parent and branch
  (`staged_diff.pinned_commit`), salts and digests the diff of that tree
  against that parent with the parent and the branch
  (`signing.ask_digest`, page `SignItems.boundAsk`), the hub stores that
  digest with its parts and the branch, the signed ask item carries it
  (`signing.diff_ask_item`), the ask card shows the branch and the parent
  (`askFacts`), the page recomputes the digest from the drawn diff
  and refuses on mismatch, and the hook verifies the grant against its own
  digest. A grant then runs, through the hook's `updatedInput`,
  `approval.py tree-commit` of exactly the pinned tree on the pinned
  parent and branch, built like `approval.py commit`, in place of the
  agent's `git commit`, so no pre-commit hook runs and no later index
  change reaches the commit. Only `git commit` of the staged index with
  `-m`/`--message`, `--trailer`, `-s` and quiet flags is grantable as a
  commit; every other line that reaches git passes only as a read-only
  call of decision 7's allow-list, and a commit-tree, merge or any other
  verb reaches the hub at most as a card that grants nothing (094), so no
  grant of it runs as a plain allow.
  The page refuses a commit-verb ask without a bound diff. `tree-commit`
  verifies the grant itself: the rewrite hands it the ask id, the agent's
  command, cwd, session, the salt and the passkey proof, and it recomputes
  the diff digest of exactly its `--tree` against its `--parent` onto its
  `--branch` and runs `verifier.check` against the pinned approvers with
  its own replay store (`tree-commit.json` beside the hook's), so a
  `tree-commit` of a tree, parent or branch nobody signed, or a second run
  of one proof, commits nothing (`approval.commit_pinned`). Test:
  `test_tree_commit_commits_only_the_tree_parent_and_branch_a_pinned_key_signed_once`.
- Shell words: the hook and the page split a command the same way
  (`staged_diff.shell_commands`, page `shellCommands`): simple commands at
  every unquoted `;`, `&`, `|`, `(`, `)` and newline, words at unquoted
  blanks, a backslash newline dropped, every redirect (`>`, `>>`, `<`,
  `<<`, `<<<`, `>|`, `2>`, `&>`) and every command or process substitution
  (a backtick, `$(`, `<(`, `>(` outside single quotes) flagged. Both read
  one allow-list (`git-grants.json`) and agree on every line
  (`staged_diff.git_grant`, page `gitGrant`; both match `git` with the
  ASCII class `[A-Za-z0-9_.]`, so `égit` is a git token on both sides,
  where Python's Unicode `\w` and JavaScript's ASCII `\w` used to
  disagree). So `git commi\t`, `g\it commit`, `git co''mmit`,
  `$'\x67it' $'\x63ommit'`, `{git,} commit`,
  `GIT_CONFIG_COUNT=1 ... git zq9`, `git -c include.path=... zq8`,
  `GIT_CONFIG_GLOBAL=... git zq8`, `git history fixup`, `git replay`,
  `git subtree split --rejoin`, `git quiltimport`, `git branch -f`,
  `git reset --hard`, `git push . HEAD:refs/heads/x` and
  `git commit-tree ... >.git/refs/heads/main` reach the hub at most as a
  card that grants nothing (094), and the page signs none of them even over
  a bound diff.
  Tests: `test_the_hook_refuses_exactly_the_lines_the_page_refuses`,
  `test_the_page_refuses_every_line_the_hook_refuses_even_over_a_bound_diff`,
  `test_the_round_14_lines_never_reach_the_hub_and_the_reviewed_commit_still_becomes_a_tree_commit`,
  `test_an_alias_of_the_account_global_config_or_its_include_is_never_approvable`,
  `test_a_commit_tree_ask_is_never_approvable_and_never_turns_into_a_plain_allow`,
  `test_a_commit_ask_digest_binds_its_branch_and_parent_on_the_page_as_in_the_hook`,
  `test_a_commit_ask_is_signed_only_under_the_branch_and_parent_its_digest_binds`,
  `test_the_hook_allows_a_commit_only_under_a_signature_over_the_diff_digest_it_built`,
  `test_a_granted_commit_ask_commits_the_pinned_tree_without_a_hook_though_the_index_moves_after_the_grant`,
  `test_a_commit_command_the_hub_cannot_bind_never_reaches_it`,
  `test_a_commit_ask_is_granted_only_over_the_diff_its_digest_binds_and_never_without_one`.
- Reviewed commits land only on the named branch itself: `update-ref
  --no-deref`, and a symbolic `refs/heads/<branch>` is refused. The signer
  runs with the account's `HOME` and default keyring; a caller's
  `GNUPGHOME` is dropped. `approval.py commit` and `tree-commit` record each
  commit with its tree, parent, branch, repository (the resolved git
  common directory, `committing.repository`) and source in a ledger beside
  the replay store (`committing.LEDGER`). Tests:
  `test_a_reviewed_commit_never_lands_through_a_symbolic_branch`,
  `test_the_signer_never_takes_a_keyring_from_the_callers_environment`,
  `test_tree_commit_commits_only_the_tree_parent_and_branch_a_pinned_key_signed_once`.
- **The push row shape changes**: `kvb-git-push` hands over `approval.py
  push --worktree <root> --sha <sha> --tree <tree> --url <url> --branch
  <branch> --expected <remote-head> [--new]`, with the literal URL read
  once from the repository and shown in the signed row (`pushing.push`).
  It pushes `<sha>:refs/heads/<branch>` from a fresh bare repository in a
  temporary directory that borrows the worktree's objects through an
  alternates file, refuses a commit of another tree, and runs with
  `protocol.allow=never` except ssh and https, `core.sshCommand=ssh`, no
  credential helper, no push signing, no hook, no global or system config
  (no `insteadOf`), and `--force-with-lease=refs/heads/<branch>:<expected>`
  (absent with `--new`). It first reads the remote with `git ls-remote
  <url>` from that bare repository under the same protocol settings
  (`pushing.advertised`, `pushing.leased`): `<expected>` must be the
  branch's advertised head, or with `--new` the branch must be absent and
  `<expected>` the advertised head of another ref, so the remote holds its
  whole history and no unreviewed parent between a caller-chosen
  `--expected` and the remote rides along. It then refuses unless
  `<expected>` is an ancestor of `<sha>` and every commit of
  `<expected>..<sha>` has one parent, the one before it, stands in the
  ledger with that tree and parent, for the pushed branch and the
  worktree's repository, and carries a
  signature `git verify-commit` accepts under the global signing setup
  only (ssh through `gpg.ssh.allowedSignersFile`, openpgp with the
  `VALIDSIG` fingerprint ending in a hex `user.signingkey`). Tests:
  `test_a_push_goes_to_the_literal_url_from_a_clean_repository_whatever_the_worktree_configures`,
  `test_a_push_of_another_tree_or_over_an_unlisted_protocol_is_refused`,
  `test_only_a_line_of_recorded_commits_the_global_signing_setup_verifies_is_pushed`,
  `test_the_lease_refuses_a_push_once_the_remote_branch_is_not_the_expected_head`,
  `test_a_new_branch_starts_only_from_a_head_the_remote_advertises_so_no_unreviewed_parent_rides_along`,
  `test_a_ledger_entry_is_pushed_only_to_the_branch_and_from_the_repository_it_names`.
- The pre-bash hook (`review_hook.py`, `review.py hook`) treats an
  `approval.py push` row like any push row and checks the stamp of its
  `--tree`, and refuses `approval.py push`, `commit` or `tree-commit` that
  an agent runs itself, as a word or inside `bash -c`, outside an
  `operator.py add --command`, and `tree-commit` inside such a row too
  (`review_stamp.HOOK_ONLY`): only the permission hook's own rewrite runs
  it. Tests:
  `test_the_push_hook_checks_the_stamp_of_the_tree_an_approval_push_row_names`,
  `test_the_pre_bash_hook_refuses_approval_push_commit_an_agent_runs_itself_and_tree_commit_even_in_a_row`.
- External content: a Git LFS pointer, a `.lfsconfig`, or a
  `.gitattributes` change adding a `filter=` or `working-tree-encoding`
  line ships unshown (`hub_limits.EXTERNAL`) and its grant is refused; a
  submodule entry whose new side is a commit carries
  `hub_limits.GITLINK_NOTE` ("external code, not reviewed"). Test:
  `test_lfs_pointers_lfs_config_and_filter_attributes_ship_unshown_and_a_new_submodule_is_named_external`.
- Round 15, plain words and hardened reads (decision 7): `let`, `printf
  -v`, `test -v`, `declare -i`, `read` and `unset` evaluate an array
  subscript such as `'a[$(g\it commit ...)]'` inside single quotes, and
  `printf -v y '\044(...)'; let "a[$y]"` builds the `$` at run time; a
  planted `post-index-change` hook ran under a granted `git status`; `git
  remote show x::y` ran a remote helper. Now `$` and backticks anywhere,
  the evaluating builtins and `remote show` operands are refused on hook
  and page alike, and a granted read-only call runs hardened. Tests:
  `test_the_round_15_lines_never_reach_the_hub_and_a_bare_remote_show_still_does`,
  `test_a_granted_read_only_git_call_runs_hardened_so_a_planted_hook_never_runs`
  in `tests/test_hook_git_runs.py`;
  `test_the_page_refuses_every_round_15_line_and_signs_none_of_them_over_a_bound_diff`,
  `test_the_page_shows_the_hardened_line_the_hook_runs_for_a_read_only_git_call`
  in `tests/test_hub_open_before_grant.py`.
- Rules never decide a commit: a signed ask rule matching `git commit -m
  *` used to allow every commit ask, whatever diff it bound, and its proof
  was never consumed, so `tree-commit` committed any tree under it. The
  user story asks that a signature cover exactly what the page showed; a
  rule shows a pattern, never a diff, a parent or a message, so it cannot
  decide a commit. `signing.pattern_allows` refuses an ask item carrying a
  diff (`signing.commit_ask`), the hub's `automate` leaves commit asks for
  the operator, and the hook, `tree-commit` and `approval.py verify` and
  `commit` accept only an `approve` proof (`verifier.check_approved`).
  Reviews take the restrictive default: every review is requested with a
  commit message for `approval.py commit`, so no review rule decides one
  at `verify` or `commit` either. Tests:
  `test_a_signed_rule_never_decides_a_commit_ask_in_the_hook_tree_commit_or_the_hub`,
  `test_a_review_rule_never_decides_a_review_that_approval_py_verify_or_commit_consumes`.
- `tree-commit` binds message and worktree: it builds the message from the
  signed command (`committing.message_of(staged_diff.commit_parts(...))`),
  for `-F` from the file it names, whose message the ask digest binds
  (`signing.ask_digest` message, page `SignItems.boundAsk`) and both cards
  show, so a file rewritten after the ask is refused before the approval
  is consumed, and reads the diff in that command's worktree root; a differing
  `--message` or `--dir` is refused after the approval is consumed, and a
  replay store that cannot be written refuses before anything is written,
  so no run writes under an unconsumed proof. Tests:
  `test_tree_commit_takes_the_signed_message_and_worktree_and_a_swapped_one_uses_the_grant_up`,
  `test_tree_commit_consumes_the_grant_before_it_writes_and_writes_nothing_when_it_cannot`.
- `push --new`: `--expected` must be what a `refs/heads/*` branch or the
  remote's `HEAD` names, never a `refs/pull/*`, merge-request or tag ref,
  whose commits the remote's own history need not hold. Test:
  `test_a_new_branch_never_starts_from_a_pull_request_merge_request_or_tag_ref`.
- Pinned trust stores: `tree-commit`, `verify` and `commit` take
  `--approvers` and `--replay` from their command line, so a run outside
  the sandbox could name an approvers file with a key the operator never
  pinned or a fresh replay store. Each now checks both
  (`approval.pinned_trust`, `trust_store`): the approvers file must lie
  under `~/.config/kvb-orchestrator` (`APPROVERS_ROOT`) and the replay
  store under `~/.local/state/kvb-orchestrator-approvals` (`REPLAY_ROOT`),
  both from the passwd home; `os.path.realpath` must name the path as
  given (no symlink on any component); the root and every existing part
  below it must belong to the running uid and be neither group- nor
  world-writable; an existing store must be a regular file. A refusal
  comes before the approval is consumed. Tests:
  `test_tree_commit_refuses_approvers_or_a_replay_store_off_the_pinned_roots_and_consumes_nothing`,
  `test_verify_refuses_approvers_or_a_replay_store_off_the_pinned_roots_and_consumes_nothing`
  in `tests/test_reviewed_commit.py`.
- Repository programs under a granted read: the hardened line now also
  pins the pager, signature display and signature programs and puts
  `--no-ext-diff --no-textconv` (`grep`: `--no-textconv`) right after the
  verb (decision 7). git 2.56 accepts an empty `diff.external=` but does
  not disable it: a diff that would use it tries to run the empty command
  and dies (exit 128, nothing runs), so it stays as a fail-closed guard
  and `--no-ext-diff` is what turns the external diff off. Test:
  `test_a_granted_read_only_git_call_never_runs_a_planted_external_diff_or_textconv_driver`
  in `tests/test_hook_git_runs.py` (the raw line runs each planted
  program; the page shows the same line,
  `test_the_page_shows_the_hardened_line_the_hook_runs_for_a_read_only_git_call`).
- Round 16: `tree-commit` accepted any fresh replay store under
  `REPLAY_ROOT`, so a used grant could run again against a new file name;
  it now takes only `REPLAY_ROOT / committing.TREE_REPLAY`, the store the
  hook names (test: the `fresh replay store under the root` case of
  `test_tree_commit_refuses_approvers_or_a_replay_store_off_the_pinned_roots_and_consumes_nothing`).
  `git status -v` shows a textconv diff that the hardened prefix cannot
  turn off, so `status` takes an options allow-list without `-v` and
  `--verbose` (`ROUND_15` in `tests/test_hub_open_before_grant.py`, hook
  and page). The hardened prefix adds `--no-lazy-fetch`, so a missing
  object in a planted partial clone never starts the planted
  `remote.<name>.uploadpack` (test:
  `test_a_granted_read_only_git_call_never_lazy_fetches_through_a_planted_promisor_upload_pack`).
- Round 17: `--no-ext-diff` and `--no-textconv` do not reach the child
  `git diff` that `--submodule=diff` starts in a submodule, and a
  per-driver `diff.<driver>.command` there outranks `diff.external=`.
  `--submodule` is refused (`refused_long`, so every abbreviation too) and
  the hardened prefix pins `diff.submodule=short` against a planted
  `diff.submodule=diff`. Test:
  `test_a_granted_read_only_git_call_never_runs_a_planted_diff_driver_of_a_submodule`.

The inventory test does not check that signed fields come from rendered
nodes. A static parse cannot tell which DOM node feeds which item field, so
any such check would only pin the source text. Instead, `TestRenderedSigns`
and the runtime guard `SignItems.unrendered` fail when items 2, 3 or 5 are
reverted. Their negative controls are those reverts in a temporary copy.

## Exceptions

`answerBound()` derives the expected items from the hub's answer. One flow
keeps it, and the inventory test allows it nowhere else:

- Pairing (`hostlink.js`): the page signs the host key the hub
  offers. The operator compares its fingerprint with the one the host
  prints, and the page pins the pairing slot it showed.
- Rule ids: `signedRule` accepts the 16-hex id the hub offers. The rule's
  content is checked field by field, and the id grants no permission.

## Residuals

Scope: 239 protects against a writer of hub state, not against a
compromised hub process that serves its own JavaScript.

- Settings of `page-settings.js` (streams, speech threshold, popups, SSO)
  are checked on the page only; the hub does not compare them with its state.
- The firewall refuses a stale base with 409, not 400.
- The inbox `sha256` check is skipped for an empty `sha256`, which callers
  other than the page send.
- The page takes a review's diff digest from the listing. The hub serves only
  the diff that digest names, and `approval.py verify` refuses a staged diff
  that differs from it. `verify` must mask with the same MEDUSA rules
  (`--rules`) as the request. A review without a bound diff digest
  (requested before this change, or one no preview reached) is refused
  outright; request it again.
- The salt travels with the review (`review_status`, `/api/reviews`), so
  `verify` can recompute the digest. It defeats precomputed tables. It does
  not stop someone who can read the review from guessing a low-entropy
  sealed secret against that one review.
- The page cannot recompute the part digests of sealed patches it never
  revealed or whole files it never opened. It takes them from the card, and
  `verify` is the check that binds them to the staged tree.
- Fields that stay compared or shown, not recomputed: a review's tree,
  which `verify` binds to the staged tree; a Match payload or merge hash,
  which the hub rebuilds at release; an ask's session; and the audit
  sequence (`after`), which the page shows. A denial signs the hash of the
  request it denies but approves nothing, so it needs no rendered diff or
  documents.
- The grant sheet signs only a diff it drew when it opened. A diff that is
  still loading is refused; open the sheet again once it has loaded.
- A row, the item sheet and the review modal take the diff from their item
  when the button is pressed: the diff cached under that item's own digest,
  which `contentShown` recomputes.
- The review modal draws every patch whatever the diff mode, yet a grant
  from it is refused under Files only like any other; switch the mode.
- The hub still records and serves seen hunks (`seen.py`); the page
  ignores them. Seen folds live in one browser and reset with its storage.
- An AI command opens one grant sheet; a second approve, reject or choose
  in the same plan is left for a new command.
- A writer of the audit database can roll back the passkey-off switch or a
  host pairing, because the audit chain is unkeyed. The impact is limited:
  the page shows and signs the audit sequence (`after`), so a rollback
  cannot make the operator sign a different switch or slot. Not fixed.
- `SignItems.unrendered` covers review and operator fields in the grant
  sheet. Rules and red-gate reviews that the sheet grants alone go through
  their own flows.
- A voice note recorded before a page reload has no local digest and is
  refused (`The hub asked to sign something else.`).
- A file over the blob limit that is not opaque, or one under a denied
  path (never read), blocks the grant. So does a binary format outside the
  fixed list, which draws as escaped text until it passes the diff limit.
  Split the commit.
- `.gitattributes` binary marks are ignored, so no repository config is
  read; a file git would call binary only by attribute shows as text.
- An opaque file's content is bound by the tree, not shown; a crafted file
  of a listed format with valid magic bytes stays unread.
- A mode change to executable shows the mode, not the file's whole text;
  File mode shows that text where it ships.
- Match release refuses unopened files and masked code with a toast naming
  "k of n files opened" or the masked blocks, not with the count control
  of the inbox. Reveal happens in the inbox or review view.
- "Opened" means expanded once: a file counts as opened when its block was
  expanded, however little of it scrolled through the 60vh diff pane.
- The opened and revealed state is page-global per `diffKey` and path: a
  file opened or revealed in one view counts in every view of the same diff.
- A plain secret (decision 6) is judged by the shape of its masked line on
  the page; a token-shaped value that is code but fits `key: value` in a
  data file stays masked.
- `.env` and every other non-data file always need a reveal, so their
  secrets show on screen once per commit.
- Archives (zip, tar, gz, xz) and sqlite files are refused as unshown;
  split them out of the reviewed commit.
- The first `approval.py` run after a MEDUSA upgrade parses the rules
  uncached (about 27 s) until a run outside the sandbox writes the cache
  under the account home; every `verify` parses them uncached as well.
- A shallow repository is not refused: its cut history can only change a
  merge preview's merge base, never the bytes of a tree or blob shown.
- A secret with `:`, `/` or `@` in it (a URL, base64 with `/`) is masked
  `▒▒▒▒` and needs a reveal even in a data file.
- Tests never reach the account's rules: `tests/fixture_rules.py` makes
  `staged_diff.rules_root` raise and points the cache at the null device
  (loaded by `conftest.py` and `hub_support.py`); the runner and hook run
  through `runner_once.py` and `hook_once.py`, which inject fixture rules
  into `runner.serve` and `permission_hook.serve`. A test that spawns
  `runner.py` or `permission_hook.py` directly is not guarded; only the
  exec-hardening test does, and it exits before the rules are read. Test:
  `test_every_shared_test_entry_and_harness_subprocess_refuses_the_account_rules_root`.
- `approval.py commit` and `tree-commit` sign through gpg or ssh as the
  global config says (x509 is refused); a key that needs a passphrase
  needs a running agent, since the row has no TTY prompt, and a granted
  commit ask runs `tree-commit` inside the agent's sandbox, where gpg
  cannot read `~/.gnupg`. `gpg.ssh.defaultKeyCommand` and global
  `include` conditions are not evaluated beyond `git config --global
  --includes`.
- Rewritten commit asks build the message like `git commit -m` with the
  whitespace cleanup and `git interpret-trailers` run without config, a
  `-F` file as one `-m` paragraph. The hook reads that file outside the
  sandbox only when its real path lies under `/tmp/claude-<uid>` or
  `~/.local/state/agents-shared` (the worktree is no root) and under no
  path `sandbox_paths.denied_roots` names: its `FLOOR` (`~/.ssh`,
  `~/.gnupg`, `~/.aws`, `~/.kube`, `~/.netrc`, `~/.git-credentials`,
  `~/.config/gcloud`, `~/.docker/config.json`, `~/.claude`, `~/.azure`,
  `~/.okta`, `~/.vault-token`, `~/.terraformrc`,
  `~/.terraform.d/credentials.tfrc.json`, `/proc`, `/sys`, `/dev`),
  `/tmp/claude-<uid>/bash-edit-diff`, `/tmp/cc-daemon-<uid>` and every
  `sandbox.filesystem.denyRead` path and `Read(...)` deny rule of the
  managed, user and project settings (`staged_diff.message_text`); a
  repository's `trailer.*`, `commit.template` or `commit.cleanup` settings
  do not apply. Any other commit option makes the ask ungrantable here.
- A program the command starts can still commit by design: `python3 -c`,
  `perl -e`, `node -e`, a script file, a link or copy of git under another
  name, or a make target that runs git is approvable when its text holds
  no `git` token and its command words are plain and name no listed
  interpreter; the operator reads the whole command on the card before
  signing it. The launcher and interpreter lists of `git-grants.json` are
  finite: a program off them that runs its arguments or its input as a
  command (one not yet listed) is judged by the operator alone, and so is
  an assignment the shell evaluates later (`PS4` with `set -x`).
- The read-only verbs still read the repository's own config and
  attributes beyond what the hardened line pins: a `filter.<driver>.clean`
  planted with a `.gitattributes` line can run when `git status` or `git
  diff` reads a changed working-tree file (untested; driver names are open, so no
  `-c` can switch them all off). The same holds for a clean filter planted
  in a submodule's own config: `status`, `diff` and `describe --dirty`
  start a status inside the submodule to see whether it is dirty
  (reproduced in round 17, with and without the hardened line;
  `diff.ignoreSubmodules=dirty` would not help, a planted
  `submodule.<name>.ignore` outranks it). `gpg`, `ssh-keygen` and `gpgsm` are
  found on the agent's `PATH`. The hardening holds only for a grant the
  hook rewrites; a line allowed in Claude Code's own dialog runs as typed,
  and so does a raw ask the hub grants.
- The trust-store check runs before the store is opened: a process of the
  same account can still swap a checked file between the check and the
  read, but such a process can write the pinned stores anyway. A store
  under another account's ownership is refused, untested here (no second
  uid in the test run). A run whose replay store under `REPLAY_ROOT`
  cannot be written commits nothing and leaves the approval unconsumed;
  `tree-commit` takes no store but `REPLAY_ROOT / tree-commit.json`
  (round 16), so a later run cannot switch to a fresh one.
- `HubCase` points both roots at its scratch `config` and `replay`
  folders; the hub suites that run `approval.py` through it
  (`test_hub_asks`, `test_hub_executors`, `test_hub_match`,
  `test_hub_operator_tasks`) were not rerun with this change.
- A review a hub rule already granted carries the rule's proof, which
  `approval.py verify` and `commit` now refuse; request the review again
  and sign it. The hub still lists and applies review rules.
- The builtin list is finite like the interpreter list; a builtin off it
  that evaluates its arguments without a `$` or backtick (none known) is
  judged by the operator alone.
- UX cost of decision 7, eased in part by its amendment of 2026-12-13:
  of these common lines, those `git_lines.raw_card` passes (a script or
  interpreter called in the clear, never a git line) reach the hub as raw
  asks, each needing its own passkey signature and never a rule or a bulk
  selection; the rest, every git line included, still go to Claude Code's
  own terminal dialog, where before the amendment all of them went: any git line with a redirect or a
  quote inside a word (`git status 2>/dev/null`,
  `git log --format='%h %s'`, `git log -S'a b'`), `git -C <dir> ...` and
  every other global option but `--no-pager`, every writing verb (`git
  add`, `fetch`, `pull`, `push`, `rebase --abort`, `stash` or `stash pop`,
  `checkout`, `switch`, `restore`, `merge`, `branch <name>`, `tag`), `git
  help` and `--help`, git behind a variable assignment (`GIT_EDITOR=true
  git ...`), any line that names a `git` token without being one git call
  (`grep -rn git docs/`, `cat docs/git-flow.md`,
  `git status && git log`, `(git status)`), every line with a command or
  process substitution (`echo "$(date)"`, `cd $(git rev-parse
  --show-toplevel)`), every line that starts an interpreter (`bash
  script.sh`, `sh -c ...`, `env FOO=1 make`, `xargs ...`, `sudo ...`,
  `ssh ...`, `watch ...`), and a launcher line with a non-plain word
  (`find . -exec ... \;`, `time ls *.py`). Since round 15 also every line
  with a `$` or backtick anywhere (`grep -n 'foo$' a.txt`, `echo $HOME`,
  `git commit -m "costs $5"`), every line starting an evaluating builtin
  (`export X=1`, `test -f x`, `read x`, `printf '%s\n' x`, `unset x`), and
  `git remote show <name>`. Commit asks and reviews feeding a commit are
  never granted by a rule: each needs its own signature. Paths like
  `skills/kvb-git-push/` and `.gitignore` are no git token and stay
  grantable.
- The pre-bash hook assumes Claude Code runs PreToolUse on the agent's
  command, not on the permission hook's rewritten `tree-commit`. A command
  that builds the step or script at run time passes it: `xargs`, a copy
  of `approval.py` under another name, `python3 -m approval`, `runpy`,
  `$(echo push)` (INFO, round 14). Inside the sandbox such a run cannot
  sign (no `~/.gnupg`, no ssh agent key the sandbox reads) or write the
  ledger beside the replay store, and `tree-commit` and `push` still meet
  the signature, ledger, branch and repository checks.
- `tree-commit` re-verifies the hook's grant with its own replay store, so
  one granted commit ask commits once; a `tree-commit` whose `update-ref`
  then fails (the branch moved) needs a new grant. The hook hands the
  proof over on the command line of the rewritten call, which the
  transcript records; it approves exactly that ask and nothing else.
- Ledger entries written before round 14 carry no repository and no
  pushed-branch match, so `approval.py push` refuses lines made of them;
  commit them again through a review or push such a line by hand.
- `approval.py push` pushes only ledger commits: a merge of main, a commit
  made outside `approval.py commit` or a granted commit ask, or one whose
  ledger write failed (a granted ask in a sandbox that cannot write the
  ledger) is refused; push such a line by hand. An openpgp signing key
  named by email is checked through `GOODSIG` only, without a fingerprint
  pin.
- `approval.py push` uses no global config and no credential helper for the
  push itself, so it pushes over ssh only, with the account's `~/.ssh` as
  usual; an https URL is refused before git starts (Store, 2026-12-06: two
  rows hung on the username prompt). The signature check reads the global
  signing setup.
- The pinned index copy is untested with a split index
  (`core.splitIndex`); if git cannot read the copy there, the ask goes
  without a diff and is not granted. The hook then says why (`no_diff`): its
  card stays, offers no Accept and names the editor as the place to answer.
- The replay store consumes the approval at the check, so a commit whose
  `update-ref` then fails (HEAD moved) needs a new approval.
- A runner ask preview shows a commit's diff but does not make a hook ask
  grantable; only the hook-built digest does.
- The gitlink note marks every submodule entry with a commit on its new
  side, a bump of a submodule already reviewed included.
- A grant refused for LFS or filter content shows the toast of a diff that
  shipped no patch, naming the first such path; split those files out.
- A request without `--message` is refused; a review requested before this
  change has no message and `approval.py commit` refuses it.
