# Test rules every review applies

Applies to: programs, tests

A test proves logic: it feeds inputs, runs the code and checks a result the
code computed. A test that only finds text in a file, or restates a value
the configuration already holds, proves nothing and forces a second edit for
every intended change. Each shape below is a high finding; the fix is to
delete the test or rewrite it against behaviour, never to waive it.

## Text presence in a static file

Bad: `self.assertIn("make test", (ROOT / "README.md").read_text())`.
Good: run the code that reads the file and assert what it computed from it.

## Offender lists of fixed strings

Bad: a test asserting that a list of literal names or lines appears in a
file or output.
Good: assert a structural invariant every entry must meet, over synthetic
input.

## Prefix checks on raw blocks

Bad: `self.assertTrue(block.startswith("- name: "))` on text copied from a
file.
Good: parse the block and assert the parsed fields the code depends on.

## Snapshot keys copying a static file

Bad: a render snapshot whose key holds a raw copy of a static file, updated
with every edit of that file.
Good: drop the static file's key from the snapshot; rendered templates may
stay.

## Tables restating configuration values

Bad: a table of concrete values that repeats a config file and asserts the
lookup returns them.
Good: assert that every configured entry is valid and every variant is
covered, without naming the values.

## Waivers

An added `nocheck: test.text-presence` or `nocheck: test.value-pinning` is
itself a finding: the test it waives is deleted instead.

## Absence scans stay allowed

A lint that scans many files for a forbidden pattern and fails on its
offenders checks an invariant, not a value; it may stay, and a waiver of one
of its hits names the reason.
