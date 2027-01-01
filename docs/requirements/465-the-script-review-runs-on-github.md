# 465 - The Script Review Runs on GitHub

## User Story

As the operator, I want the slow scan of a change to run on GitHub instead of on my
laptop, so that finished work goes up within minutes and the laptop stays cool.

Evidence: on 2026-12-23 at 21:25 UTC four reviews held all four slots of the queue and
others had waited up to 236 minutes. The scan alone took 511 seconds for 49 files. The
same evening many runners of GitHub stood idle.

## Decisions (operator-confirmed 2026-12-23; do not re-litigate)

1. **The scan moves** (card 8971e53776dede80, verified message 6312a81b894ea2a9): the
   scripts that read a change run on GitHub's runners after the upload.
2. **Public logs say green or red** and nothing else: no rule, no path, no count.
3. **Two things stay on the laptop**: the search for secrets, before every upload, and
   the skeptics, who judge what was found.

## Decisions of the agent (not confirmed)

1. **Green means the scan ran to its end**, not that it found nothing. A light that
   turns red on a finding would tell the public that there is one before it is
   repaired. What was found decides on the laptop, before the merge row.
2. **The answer travels locked**: the job encrypts it with `openssl cms` for a
   certificate in the repository and puts it up as an artifact, filled up to whole
   MiB so that its size tells nothing. The key lies only on the laptop, and GitHub
   needs no secret. A scan that breaks off locks its log the same way, or nobody could
   tell why. Rejected: a private repository for answers, which needs a token in
   a public workflow; code scanning alerts, which the login of the agents cannot read.
3. **The upload of a branch starts the scan**, not its pull request. For a pull request
   GitHub runs the workflow of the merge with the branch it goes into, so a second pull
   request into another branch, with a changed workflow, could answer for the same
   commit. A run of an upload holds the files of exactly the commit it names.
4. **An answer counts only when all of this holds**: the run belongs to the repository,
   not to a fork; an upload started it; it ended green for exactly this commit; the
   workflow, its scripts, the certificate and the scanner in this commit are the ones
   the default branch or a release branch holds, which only the operator changes; the
   answer names this commit and the digest of the scanner the laptop expects, and it
   holds every file of the change; what it holds beside them is not kept. Anything
   else counts as no answer, and the laptop scans by itself, so a change of the
   scanner is always scanned here. The job takes only these files along from the
   commit, as Python would otherwise load any module that lies beside them.
5. **The answers go into the memory per file** that the scan has today. The list of
   accepted findings, the skeptics and the stamp stay as they are. For that the key of
   a file holds the digest of the scanner and its scripts and the names of the linters
   it finds, no longer its path, its time or `PATH`, so both machines compute the same
   key. One file of the scanner is left out, `core/parallel.py`: it only deals the
   work out to the processors and cuts a scan off at the time cap, the laptop carries
   a faster version of it, and a scan that was cut off is never kept. Rejected: the
   same patch on GitHub, a second copy of foreign code to look after. The versions of
   the linters are not in the key.
6. **The outside programs stay**: the scanner starts linters it finds, and GitHub gets
   exactly the ones the laptop has, each pinned, in a folder that is its whole `PATH`.
   Leaving them out saved a quarter of the time and lost nothing on files that were
   reviewed before, but it lost findings on files of `infinito-nexus/core` and on
   planted faults, and no other check has them. One is hidden from the scanner on every
   machine, `ansible-lint`: it loads a playbook to judge it and so runs what stands in
   it. `infinito-nexus/core` runs it by itself. A settings file of a linter in the
   change, such as `.bandit` or `.gitleaks.toml`, is scanned under another name, as a
   change could switch off its own scan with it.
7. **Private repositories stay on the laptop**, because their minutes cost money.
8. **A lens that broke off is no answer**, as requirement 443 decides. The scanner takes
   a linter that got no rules or no database from the network for one that found
   nothing, so both of these linters have to find a planted fault before the scan and
   once more after it.
9. **One job first.** The change is split over several jobs once a scan takes more
   than 30 minutes on GitHub.
10. **The merge gate asks for the scan** of every pull request in this repository,
    whatever the branch is called, but one of Dependabot whose last commit GitHub
    signed for it: without a stamp, with a stamp of a review that had no scan, or with
    one that left it to GitHub, the merge waits. A push leaves the scan to GitHub only
    from a branch the workflow runs for. A waiver of the operator passes. When the
    review before it, or the one of a commit it follows or replaces, had left the scan
    to GitHub, the question has to say so, since nobody has seen that answer yet. That
    is also the way out for a file over the limits of the scanner, which no run can end.

## Approach

```mermaid
flowchart TD
    subgraph L["💻 0 · Laptop, before the upload"]
        L1["🔑 Search for secrets"] --> L2["👓 Lenses that read, short tests"]
        L2 --> L3["🖱️ Upload row"]
    end
    L3 --> G1
    subgraph G["☁️ 1 · GitHub"]
        G1["🧰 Upload starts the scan of its own commit"] --> G2["🔎 Scan of the changed files"]
        G2 --> G3{"🏁 Ran to its end?"}
        G3 -- "🔴 no" --> G5["🔴 Red, without a reason"]
        G3 -- "🟢 yes" --> G4["🔒 Locked answer, green"]
    end
    G4 --> P1
    G5 --> P5
    subgraph P["🧑‍⚖️ 2 · Laptop, before the merge"]
        P1{"🪪 Right commit, and scanner as on a locked branch?"}
        P1 -- "🔴 no" --> P5["💻 Scan here"]
        P1 -- "🟢 yes" --> P2["🗂️ Memory per file"]
        P5 --> P2
        P2 --> P3{"🧐 Skeptics: is it real?"}
        P3 -- "🔴 yes: repair" --> L1
        P3 -- "🟢 no" --> P4["🖱️ Merge row"]
    end
```

## Acceptance Criteria

### On GitHub

- [x] The upload of a working branch starts the scan without a click, and its log holds only the word green or red beside the steps.
      (`tests/test_scan_workflow.py`)
- [x] A test change with a known finding is green, and neither its log nor its summary names the rule, the file or a number.
      (`tests/test_security_answer.py`; `tests/test_scan_workflow.py`)
- [x] A scan that breaks off hands in its log, and only the key on the laptop opens it.
      (`tests/test_scan_workflow.py`)
- [x] A scan that stops early, times out or leaves out a file it reads is red; a file no scanner reads is named in the review on the laptop.
      (`tests/test_security_answer.py`;
      `tests/test_code_review_parts.py`)
- [x] The job has only `contents: read` and keeps no sign-in in the checkout.
      (`tests/test_scan_workflow.py`)
- [x] The artifact opens only with the key of the laptop, and two answers of different length have the same size below one MiB.
      (`tests/test_security_answer.py`; `tests/test_scan_workflow.py`)
- [x] No run of a fork and none that a pull request started gives an answer the laptop takes.
      (`tests/test_review_answer.py`)

### On the Laptop

- [x] A push leaves the scan to GitHub only where the pinned workflow runs it; the stamp says so, as it does for the quality check.
      (`tests/test_code_review_scan.py`; `tests/test_scan_workflow.py`)
- [x] The search for secrets runs before each upload, also when the scan is left to GitHub.
      (`tests/test_code_review_github.py`;
      `tests/test_code_review_scan.py`)
- [x] A merge row for such a change is refused until the answers are there and every finding is judged.
      (`tests/test_merge_gate.py`; `tests/test_cloud_duty.py`)
- [x] An answer for another commit, from another repository, or of a commit whose workflow, certificate or scanner differs from every locked branch is refused and named, and the laptop scans by itself.
      (`tests/test_review_answer.py`; `tests/test_security_answer.py`)
- [x] A lens that broke off leaves the verdict pending and ends the run red; one that has nothing to do does not.
      (`tests/test_code_review_parts.py`)
- [x] The same file gets the same key on both machines, also when a change is scanned in parts, and another key once a linter is missing.
      (`tests/test_security_answer.py`)
- [x] After the answers are loaded, a scan on the laptop starts no scanner for these files.
      (`tests/test_security_answer.py`)
- [x] The key of the laptop is never printed, committed or put into a request.
      (`tests/test_review_answer.py`; `tests/test_security_answer.py`)

### Tests

- [x] Unit: the key of a file with another `PATH`, another place and another time of the scanner, and with another linter; each reason to refuse an answer, each with a counter-check; the padding.
      (`tests/test_security_answer.py`; `tests/test_review_answer.py`)
- [x] Integration: lock an answer with a test certificate, open it, load it, and see a scan that starts no scanner.
      (`tests/test_security_answer.py`)
- [ ] E2E: one real pull request of this repository with a planted finding, from the upload to the refused merge row, measured in minutes against the laptop.
