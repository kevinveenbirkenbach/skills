---
name: kvb-git-diff
metadata:
  cloud: false
description: >
  Approve staged commits in the Orchestrator; commit skills run it.
---

A hub approval whose pinned passkey signature verifies here is the
operator's word for one commit's exact tree. Placeholders, fallbacks,
lifetime: `${CLAUDE_SKILL_DIR}/reference.md`; commit table:
`${CLAUDE_SKILL_DIR}/../kvb-check-confidence/chain.md`.

1. Render the page:

   ```bash
   pkgmgr review --out <pages>/<repo>-<branch>.html --max-file-lines 400 --base <base> --note <table>
   ```

2. Check staged tests first:

   ```bash
   python3 ${CLAUDE_SKILL_DIR}/../kvb-code-review/scripts/waivers.py --repo . --staged
   ```

   Exit 1 lists each added text-presence or value-pinning waiver: delete
   its test (`../kvb-code-review/tests.md`), restage; no card before
   exit 0. Then prepare in the worktree (`<gate>`: `pass` if
   every gate of the calling skill is green, else `fail`; `<agent>`: the
   name your session carries):

   ```bash
   python3 ~/.local/share/kvb-orchestrator/client/approval.py request --port 8737 --title "<subject>" --page <pages>/<repo>-<branch>.html --notes <table> --message <message> --gate <gate> --score "<score line>" --agent "<agent>"
   ```

   It posts nothing and prints `{"call", "path", "sha256"}`; send it with
   the MCP tool `call_prepared` (`path`, `sha256` as printed), which signs
   it with your session key. Its answer holds `id`, `url` and
   `withdraw_token`; tell the operator the `url` as plain text.
   `<message>`: a `<logs>` file with the full commit message the card shows,
   the signature binds and step 4 commits verbatim. Terminal and `--row`
   requests: `reference.md`.

3. About 30 s after sending, call `match_visible(id)`: radio the operator
   only when `listed` is true and `operator_polled_s_ago` is null or above
   60, and never ask whether the card arrived. Then call `review_wait` with
   its `id` and `timeout_seconds` 50 (the hub's cap) until it leaves
   `pending`.
4. `approved`: verify and commit in the worktree in one step:

   ```bash
   python3 ~/.local/share/kvb-orchestrator/client/approval.py commit --port 8737 --approvers ~/.config/kvb-orchestrator/approvers.json --replay <approvals>/commit.json --review <id> --gate <gate>
   ```

   It commits the verified tree and signed message onto the parent the
   card showed; never chain `verify` with `git commit`. Any exit but 0
   (report why), `rejected` or a changed tree: no commit. `superseded`:
   wait on its `superseded_by`.
5. Withdraw a card found wrong before the operator decided with its
   `withdraw_token` (`reference.md`, Withdraw).

No kvb-orchestrator tools, or verify refused: ask the calling skill's
approval question in chat.
