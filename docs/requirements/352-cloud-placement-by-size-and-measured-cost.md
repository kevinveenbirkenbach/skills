# 352 - Cloud Placement by Size and Measured Cost

## User Story

As the operator, I want to set on one scale how large a task package must be
before it runs in a cloud session, and to see per package what it cost in
tokens and what it saved on the laptop, so that work moves to the cloud only
where it pays off and I can tune that from measured numbers.

## Decisions (operator-confirmed 2026-12-14; do not re-litigate)

1. **Builds on 340, 347, 348, 349 and 350** (pick 145c150f): their
   foundation comes first (router place check, bootstrap, round row, brief
   and hand-back); this requirement adds the size scale, the cost rule, the
   metrics and the release and review use only.
2. **Within the subscription** (pick be3de4ae, answer 1cb44650): cloud means
   a remote Claude Code session of the operator's plan, started through the
   harness. No API key, no GitHub Actions token, no extra usage credits.
   Rejected: GitHub Actions with a `CLAUDE_CODE_OAUTH_TOKEN` secret (a new
   credential outside the harness).
3. **Delegate only where it pays** (pick be3de4ae): a package goes to the
   cloud only when it does not cost far more tokens than locally and it
   saves local resources (RAM, CPU minutes). Until a class has measured runs
   in both places, the size scale of decision 4 decides.
4. **Size scale, configurable** (pick 46d06ebe): every workflow the inventory
   rated fitting may go to the cloud; one scale on the Controls › Routing
   page of 350 (the former Rules › Routing tab) sets from which package size
   on. A class or repository level of 350 decision 3 overrides it.
5. **Metrics per package** (pick be3de4ae): every package records place,
   harness, class, tokens, wall minutes, local peak RAM, local CPU minutes
   and its result; the Routing page shows them per class and place, and
   decision 3 reads them.
6. **Reuse, no new repository** (pick 3f1587c6): KISS and SRP; results return
   only through what exists (the `cloud/<topic>` branch on the fork and the
   hand-back of 349); kvb-code-clean and kvb-code-refactor run on every lane.
   Rejected: a private exchange repository; sealed findings on the fork.
7. **Releases** (picks be3de4ae and a3a7fe01): the release itself stays
   local, and its skeptics run locally by default. Only on the operator's
   approval of a round can a release send its skeptics through the skills
   cloud lane; that lane returns verdict lines only (finding id: confirmed,
   refuted or unsure) on `cloud/audit-<tree>`, and every confirmed or unsure
   id gets a local skeptic with evidence before `cut.py attest`.
8. **ultrareview on demand** (picks cd99568a and 1cb44650): never automatic;
   offered as an operator row for a major release while the account's free
   runs last, never with paid credits.
9. **Harness-agnostic** (340 decision 11): a harness without a smoked cloud
   path runs the same brief locally; scale, metrics and rules apply
   unchanged, only the place is local.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📏 A · Metrics"]
        A1["🧾 One record per package, local and cloud"] --> A2{"🧪 Unit green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🎚️ B · Scale and cost rule"]
        B1["🎚️ Scale on Controls › Routing"] --> B2["⚖️ auto: tokens factor and local saving"]
        B2 --> B3{"🧪 Unit, integration, E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback with screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["🚀 C · Releases and reviews"]
        C1["🕵️ Optional cloud skeptic round, verdicts only"] --> C2["🔎 ultrareview row for major releases"]
        C2 --> C3{"🧪 Tests green?"}
        C3 -- "🔴 no: fix" --> C1
    end
    C3 -- "🟢 yes" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Size scale

- [ ] Controls › Routing shows one scale "Cloud from size" with the steps S
      (under 5 expected minutes), M (under 20), L (under 60) and XL (60 and
      more), measured from a class's median wall minutes or, without runs,
      its expected minutes of 350 decision 4; moving it changes the next
      `route.py resolve` without a release.
- [ ] A class or repository override on a 350 level wins over the scale, and
      its cell names that level.

### Cost rule

- [ ] With at least 5 measured runs in both places, auto places a class in
      the cloud only while its median cloud tokens stay at most 1.5 times its
      median local tokens (the factor is set next to the scale) and its local
      runs booked RAM or CPU minutes; the reason line names both numbers.
- [ ] With fewer runs, the scale decides and the reason line says
      "unmeasured".

### Metrics

- [ ] Every package of `route.py resolve --package` gets one record with
      place, harness, class, tokens, wall minutes, local peak RAM, local CPU
      minutes and result, for local and cloud runs alike (cloud tokens and
      minutes from the 349 hand-back).
- [ ] The Routing page shows, per class and place, the median of each metric
      and the run count.

### Releases and reviews

- [ ] kvb-release-cut runs its skeptics locally unless the operator approved
      a cloud round; with the approval, brief.py sends the hunters' findings,
      the lane returns verdict lines only, and every confirmed or unsure id
      gets a local skeptic before `cut.py attest`.
- [ ] A `cloud/audit-<tree>` hand-back holding code, a path, a line number or
      finding text is refused before anything reads it.
- [ ] An ultrareview row is offered only for a major release and only while
      the recorded free runs are fewer than 3.

### Harness-agnostic

- [ ] With the harness codex, hermes or openclaw, every class resolves to
      local, and its packages still record metrics.

### Tests

- Unit:
  - [ ] Scale steps, the cost rule with and without data, the package
        record, the verdict-only hand-back check.
- Integration:
  - [ ] A scale change saved through the hub API is what `route.py` reads; a
        local and a cloud package record both reach the page data.
- E2E:
  - [ ] On Controls › Routing the scale moves, survives a reload, and its
        label names the step.
