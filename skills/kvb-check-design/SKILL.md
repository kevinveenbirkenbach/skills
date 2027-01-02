---
name: kvb-check-design
metadata:
  cloud: false
description: >
  Skeptic of a changed page's look and use.
---

The stance: a page is ugly and hard to use until a fresh reader, who sees its
pictures and never its code, finds otherwise. It is the `design` lens of
`kvb-code-review` and runs when a change touches a page, a style or a script of
a page. What a program can measure, such as contrast, is the value `ux` of
Quality.

Every step below is `python3 ${CLAUDE_SKILL_DIR}/scripts/design.py <step>
--repo <root> --base <commit> [--head <commit>]`; without `--head` it reads the
staged change.

**Camera**: a repository names the browser test that takes its pictures in
`.design.json`: `{"camera": ["npm", "run", "pictures"]}`. From then on a missing
picture keeps the review pending. Without one, and for foreign work, the review
only says that nobody looked.

1. **`pages`** names each touched page and what it needs. `no page to look at`:
   done. For a changed file without a known page, look at a screen that shows
   it. A page a program writes as text, or one below
   `dist`, `build` or `vendor`, is not found; say so when the change holds one.
2. **`take --own --state before`**, then `after`; `-- <command>` names another
   camera. `--own` says: I or my agents wrote this change, and I read it; `take`
   runs its code here. The author check behind it can be fooled, so the switch is
   the real decision. The camera reads the pages from `DESIGN_PAGES`, one per
   line, and writes `wide-light.png`, `wide-dark.png`, `narrow-light.png` and
   `narrow-dark.png` of each into `DESIGN_OUT/<page>`: the whole page, with
   made-up data, never real names or sign-in data. `before` runs in a copy of the
   base, with the camera of now and links to `node_modules` and `.venv`, never to
   be changed; when it fails, the page is new. `after` runs in the
   repository, which must hold nothing but the change. Never draw, retouch or
   commit a picture, only what `take` saw counts.
3. **`brief`** prints what the reader gets, or `no reader needed`; the same
   pictures are judged once. Give the output unchanged to one fresh subagent
   that can see pictures. Add nothing: not what changed, which set is new or
   what an earlier reader said.
4. **`record --marks <file>`** keeps the answer and refuses a mark without a
   place. `a second reader has to look`: the total is near the limit. Repeat
   step 3 with another fresh subagent; of each mark the lower one counts.
5. **Run `kvb-code-review`.** A total below 70, a mark below 50 or a loss of
   more than 5 is a high finding and stops the change; a moved page is compared
   with its old place.
6. **Repair and look again** from step 2 until it passes. Repair the
   page, never the picture, the answer or `limits.json`.
7. **Old faults**: a page that was below a limit before and lost at most 5
   passes. `issue` prints its faults; open one issue with them.

The limits and weights lie in `limits.json`, and only the operator changes them;
a change that does is a high finding. No skeptic can refute a finding of this
lens: only the operator waves it through, by the waiver of `kvb-code-review`.

**Calibration**: `calibrate --judged <file>` compares the marks with pages the
operator praised or refused; `brief --judged <file>` prints the unread sets. When the marks do not fit, change the questions in `reader.md`, never the
limits: each mark given to the older questions is void.

Close with a table of the pages, their totals before and after and the worst
sentence of each, then what nobody looked at.
