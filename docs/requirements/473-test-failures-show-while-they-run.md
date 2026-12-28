# 473 - Test Failures Show While They Run

Proposal, not confirmed: written after the change it describes, from the order
of its topic.

## User Story

pytest gives the reasons of its failures last. A test that failed after 15 % of
a long run stayed unnamed for 48 minutes, and the agent waited for something it
could have repaired. After this change a run that is given a file writes every
failure into it the moment it happens; the jobs of the queue follow with
decision 6.

As an agent, I want to read a failure while the other tests still run, so that I
repair it before the run ends.

## Decisions (from the task, 2026-12-24)

1. **No link in the folder of a job**: "The linked plugin becomes a small real
   file that imports it inside try. Otherwise a test run during an install runs
   no test at all."
2. **With its test**: "A test for exactly this case."
3. **Nothing more**: "You finish exactly this change and add nothing new."

## Decisions of the agent (not confirmed)

1. **A pytest plugin, one file, one JSON line per failure**:
   `pytest_plugin/livefail.py` of `kvb-org-queue` appends to the file named in
   `KVB_LIVEFAIL`, also for errors in setup and teardown, for subtests and with
   pytest-xdist. An error while pytest collects a file is not written. Rejected:
   reading the output of the run, which names the test and not the reason, and
   the folder `scripts/`, whose `queue.py` hides the one of the standard library
   from every pytest that gets the folder on its path.
2. **The run stays as it is**: without the variable nothing is written, and a
   file that cannot be written costs one warning, never another exit code. Only
   a plain file is taken, no pipe and no device. Rejected: errors of a few named
   kinds only, because a test may patch in one of its own.
3. **A job gets the plugin as an installed one**: a folder in the host-only root
   of `councilroot.py` goes on `PYTHONPATH`, one for each install of the skill. A
   job in a sandbox may read it and not write it, so there the plugin works once
   a job outside has made the folder, and again after an install that changes
   `loader.py`. Where others can replace the state folder, as with one every
   user can write, a job gets no plugin and one line on stderr. A pytest with a
   path of its own, with `-I` or with `PYTEST_DISABLE_PLUGIN_AUTOLOAD` runs as
   before, and `pip freeze` in a job names the plugin. Rejected: `-p livefail` in `PYTEST_ADDOPTS`, which
   ends every pytest of a job that sets a path of its own, and a folder beside
   the log, where others may be able to write.
4. **The loader forgives everything**: an install removes the skill and writes
   it anew, so the plugin may be gone or half written. Then one line on stderr
   says that failures show at the end only, and every test runs. `loader.py` is
   a file of the skill that is copied into the folder of decision 3. Rejected: a
   copy of the plugin itself, which stays old after an install.
5. **Secrets are found with the patterns of `kvb-check-leaks`**, none of its
   own. Where pytest or unittest cut a text no pattern can tell, so a word of 8
   or more characters at the cut is masked, secret or not. Names, mail
   addresses, paths and other personal data in an error stay. The file is
   readable for its user alone, and who sets the variable deletes it.
6. **Not part of it**: the two lines in `core/common.py` and `core/running/holder.py`
   that give a job of the queue this environment. Until they stand, a run
   writes only when it is started with the variable or through `environment()`,
   and no `SKILL.md` names the plugin. How much time the plugin costs a run is not
   measured; the change that adds the lines measures it.
   The change that adds them names the file `<log>.fails.log`, so that the queue
   sweeps it with the logs of its jobs, spares the file of a job that still runs
   and starts a job also while an install has taken `livefail.py` away.

## Approach

```mermaid
flowchart TD
    subgraph J["🏃 Job"]
        J1["📁 environment(): loader in a private folder, on PYTHONPATH"] --> J2["🧪 pytest starts, the loader imports livefail.py"]
    end
    J2 --> P{"🧩 Plugin there and whole?"}
    P -- "🔴 no, an install runs" --> E1["📢 One line on stderr, all tests run"]
    P -- "🟢 yes" --> W1{"❌ A test fails?"}
    W1 -- "yes" --> W2["🙈 Secrets masked"] --> W3["📝 One JSON line, at once"] --> W1
    W3 --> S1["👀 livefail.py show FILE"]
    W1 -- "🏁 end of the run" --> R1["🔎 Review of the pull request"]
    E1 --> R1
```

## Acceptance Criteria

### While the tests run

- [x] Every failure in setup, call and teardown stands in the file while a later test still runs, also with two workers.
- [x] `livefail.py show FILE` prints percent of the run, test and first line of the error.
- [x] No piece of 8 or more characters of the secrets the tests use reaches the file.

### The run stays as it is

- [x] With `-p livefail` the output is the same without the variable and with it; in a job the head names the plugin.
- [x] A file that cannot be written gives one warning and the same exit code.
- [x] Whatever goes wrong while a line is written is told once and never raised, also an exception of a test's own or `pytest.fail()`; Ctrl-C and `pytest.exit()` still end the run.
- [x] After a line the file took only a part of, the next one of the same pytest is whole.
- [x] A text of 3000 dashes or backslashes behind a cut holds up no run, and neither does a parameter of 200000 characters.

### During an install

- [x] With `livefail.py` gone, empty or cut at one of four places, every test of a job runs, the exit code is the one without the plugin, and one line on stderr says why.
- [x] The same where stderr takes nothing.
- [x] The next run after the install writes its failures again, and no run of a job leaves a `__pycache__` in the skill.
- [x] A pytest that a test starts after the install, in a run from before it, writes nothing.
- [x] With `leaks.py` gone, empty or cut, the run ends the same and no file is made.
- [x] A link in place of the loader is replaced, and the file it led to stays untouched.
- [x] A job that starts while `loader.py`, `safeplace.py` or `councilroot.py` is gone, empty or cut runs as before, and one line on stderr says why.

### The folder of a job

- [x] Only the user can enter the folder, whatever the umask is, a job gets it only where modes, owners, access lists and groups let nobody else replace it, and nothing but the live file goes into the folder of the log.
- [x] Where the group or others can write to it, or a link or a file stands in its place, the job runs as before and one line on stderr says why.
- [x] A job in a sandbox uses the folder a job outside it has made; before that it runs as before, and one line on stderr says why.

### Tests

- Unit:
  - [x] the file, the run and `show`: `tests/test_livefail.py`; the masking: `tests/test_livefail_secrets.py`; the tests they run: `tests/fixtures/livefail/`.
- Integration:
  - [x] real runs of pytest in the environment of a job, with a copy of the skill that a test takes away: `tests/test_livefail_job.py`. With the link in place of the loader every variant of the install case fails.
  - [x] who can replace the state folder: `tests/test_livefail_place.py`.
- E2E: n/a: no page and no running service changes.
