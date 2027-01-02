# A cloud machine that is ready

One text in the setup field of a claude.ai environment gives every new cloud session the
skills, `quality`, MEDUSA and the programs of the static checks, each in one fixed version,
and what a checkout of `infinito-nexus/core` loads first, as fixed as core has it.
Requirements:
[471](../docs/requirements/471-every-cloud-machine-is-ready.md) and
[532](../docs/requirements/532-a-cloud-agent-reuses-what-is-there.md).

## The text

`bash cloud/setup.sh COMMIT ACCOUNT LOGIN OPERATOR` prints it for one pushed commit. It
loads that commit from `codeload.github.com`, compares one checksum over all names and
contents, and calls `ready.py`. When anything goes wrong before that, it installs nothing,
prints one line that begins with `setup: nothing is installed`, writes the marker and ends
with 0, because a failing setup keeps every session of the environment from starting. The
text is public: it holds no key and no private address.

It reaches six hosts: `codeload.github.com`, `github.com`, `pypi.org`,
`files.pythonhosted.org`, `registry.npmjs.org` and `cache.nixos.org`, and for the images of
core five more: `ghcr.io`, `pkg-containers.githubusercontent.com`, `registry-1.docker.io`,
`auth.docker.io` and `production.cloudfront.docker.com`. It asks no other one, also when a
file or a variable of `pip`, `npm`, `git`, `nix` or Ansible names it. Where a host is closed,
what comes from there stands under `left_out` and the rest still comes.

Measured on 30 December 2026 with four cores, an empty store and a fast line, three times:
145, 147 and 166 seconds, a second run 13; with two cores 160. What `nix` brings takes
4.3 GB, the share of core 1.6. Each step may take an equal part of the time that is left, so
one that hangs is ended and the others still come. The share of core comes last and gets what
the others leave. On a line half as fast parts are left out that way; then `cloud-ready load`
brings them.

A setup has an end when everything hangs too: the archive may take 55 seconds, all steps
together 180, the answers of the programs 45. That is 280 seconds at the very worst, below the
five minutes an environment gives its setup.

## The marker `~/.cloud-ready.json`

**A program counts only when its name stands under `installed`.** Whoever writes "checked"
reads this file first.

| Key | Meaning |
| --- | --- |
| `norm` | form of this file, `1` |
| `state` | `ready`: all the setup loads is there. `partial`: something of it is missing. `nothing`: nothing was installed |
| `reason` | why the setup is not whole; else empty. `cloud-ready load` does not take it away: only a new setup does |
| `commit` | the commit of the skills |
| `at`, `seconds`, `steps` | time of the last entry in UTC, seconds of the last load, seconds per step |
| `skills` | how many skills lie in `~/.claude/skills` |
| `installed` | program and version; each one was asked and answered with its pin. A program of the image has no pin: there it is the version it tells, or `present`. `ssh-keygen` tells none and counts as `present` when it lies where the setup puts it |
| `left_out` | program and why it is absent, with the command that loads it if there is one |
| `limits` | program and what it does not do here, also when it answers. `PATH` names the programs whose bare name led to another program or to none when the last load ran |

In the state `nothing` only `norm`, `state`, `commit`, `reason` and an empty `installed` are
certain to stand there. When a later setup cannot load its files or refuses the skills, the
marker of the earlier one stays: what it names is still there. Without a marker count no
program as there.

## The command `cloud-ready`

| Call | What it does |
| --- | --- |
| `cloud-ready show` | prints the marker |
| `cloud-ready quality` | changes `quality` to the version the files below `.github` or the compose files in the top folder of the repository name, in 10 to 20 seconds. When none of them names Quality, it takes the newest of the list and says so. When one names it without a release of the list, it changes nothing and prints the line. `cloud-ready quality 1.7.0` takes that one |
| `cloud-ready install` | prints the recipe of `install-python-dev`, else of `install`, with what it needs and the variables in it, and ends with 2. `cloud-ready install --read` prints and then runs it. The print is a help and no proof: `make` can run more than these lines, and the scripts a recipe calls are not opened. A repository may be foreign, so read its files first. The setup never calls it |
| `cloud-ready load` | loads again what the setup could not load; `quality` keeps its version. `cloud-ready load quality` loads one group |

## What comes, and what does not

[tools.json](tools.json) is the one list of names and versions, made so that the scan on
GitHub (470) can read it too.

| Tools | From | Fixed by |
| --- | --- | --- |
| `quality` with its 15 scanners, among them `actionlint`, `gitleaks`, `osv-scanner`, `scancode`, `semgrep`, `shellcheck` and `trivy` | `nix`: `github.com`, `cache.nixos.org` | the commit of the release and the `flake.lock` in it |
| `git`, `rsync`, `ssh-keygen`, `envsubst`, `bandit`, `yamllint` | the same | the same `flake.lock` |
| `medusa`, `ruff`, `lizard` | PyPI | the lists with hashes of the two skills that own them |
| `jscpd`, `markdownlint-cli2` | npm | `tools/package-lock.json` |
| `openssl`, `rg`, `xmllint` | the image of the machine | nothing |
| `core-python`, `core-collections`, `core-images` | see the next part | the commit of core in `tools.json` |

Quality lies in `~/.nix-profile`, where the skill `kvb-code-clean` looks for it, and calls the
scanners its own release fixes. The programs in `~/.local/bin` beside it are those of the
newest release and stay the same when Quality changes. The image has to bring `nix`; without
it these programs stand under `left_out`.

**The first whole check of Quality needs one more host**,
`osv-vulnerabilities.storage.googleapis.com`, beside the two of the images on `ghcr.io`. From
there it loads its database of known holes by itself, 4.7 GB in about two minutes. Where they
are closed a whole check ends with 2, and only single rules run, such as
`quality check --base origin/main --rule test.text-presence`. The setup does not load it.

**`trivy` and `semgrep` are silent without their data** when they are called by hand. `trivy`
loads its database from `mirror.gcr.io`, `semgrep` its rules from `semgrep.dev`. Without them
they find nothing and say nothing; `limits` says it for them. `scan.py` of
`kvb-check-security` shows MEDUSA only the programs in its own folder, so none of these.

**Programs that search the system folders alone still find the `git` of the image.** Where that
is older than 2.45, the tests of this repository need the newer one there, for one command:

```bash
unshare --mount sh -c 'mount --bind "$(readlink -f ~/.local/bin/git)" /usr/bin/git && exec make test'
```

## The share of core

`machine/core.py` takes the few files `tools.json` lists out of `infinito-nexus/core` at one
named commit and loads what they name. No version of core stands in this repository.

| Part | What it brings | Read from |
| --- | --- | --- |
| `core-python` | the packages of `make install-python-dev`, in the environment core uses, `/opt/venvs/infinito` | `pyproject.toml`, `default.env` |
| `core-collections` | the Ansible collections, from their Git addresses, in `~/.ansible/collections` | `requirements/requirements.git.yml` |
| `core-images` | the image the containers of the tests are built on, and the one of the service `coredns` | `meta/distros.yml`, `default.env`, `compose.yml` |

- A part stands under `installed` with the commit only while it is whole: its last load came
  to its end, and `pip` is asked for each package, the check of core for each collection,
  Docker for each image. After that `make install` in a checkout of core finds everything
  there.
- Once `make install` or `make install-python-dev` of a checkout has filled
  `/opt/venvs/infinito`, the versions there are those of the checkout. Then `core-python`
  counts as it is and is never removed, and `core-collections` counts when each collection
  core names lies there in any version. The commit in the marker does not name these versions.
- What a load leaves that was cut off or failed can look whole. So it does not count, and the
  next `cloud-ready load` brings it anew; for `core-python` it removes `/opt/venvs/infinito`
  first, unless a checkout filled it. While one load runs, a second one is refused.
- **The commit of core fixes less than a list with hashes would.** For most of its packages
  core names no version or only the oldest one, and `pip`, `setuptools` and `wheel` are the
  newest: they are those of the day the setup ran, without a hash of ours. A package may also
  be built on the machine. What is built there is handed only those variables of the session
  that lead out of the machine.
- **Nothing comes from Ansible Galaxy.** `machine/ansible.cfg` points it to a closed port of
  the machine itself, and only the collections of core's list come, without what these name.
- 12 GB of the disk stay free. A part that would take from them is left out and says so.
- `coredns` is loaded because the compose file starts it with every stack. The `quality` image
  beside it is not: 3.5 GB in 36 seconds, for a program this setup brings already.
- No Docker service runs when a session starts: start `dockerd` before you use an image.
- The base image has no fixed version in core, its tag is `latest`: it is the one of the day
  the setup ran.

## Change a version

[raise_pins.py](raise_pins.py) does it, and the workflow `update.yml` runs it every day. Each
part gets a pull request of its own, only when something changed, and nobody but a person
merges it:

| Part | What it raises |
| --- | --- |
| `quality` | the releases of Quality with their commits, the newest one, the versions its scanners answer with and the commit the script review on GitHub builds from |
| `core` | the commit of the newest release of core |
| `linters` | `ruff`, `lizard`, `jscpd` and `markdownlint-cli2`, with the lists that fix them by hash |
| `medusa` | MEDUSA with its list. The laptop takes the scan of GitHub only with its own version, so install the skills soon after this merge |

- **It changes nothing and ends red** when a known release of Quality or core is gone or its
  commit moved, when a program tells no version, or when the newest release of a program is
  older than the one here. Files are written only once every download of the part worked.
- **A release from PyPI or npm is taken once it is 3 days old**, also one of a package these
  programs need. Quality and core have no waiting time.
- **Nobody has read the new releases** when the pull request opens. Its text names the old and
  the new versions. The daily run rewrites the branch, so a commit made there by hand is lost.
- **The job that may write trusts the other one little.** [take_pins.py](take_pins.py) takes only
  numbers and lists of packages with their sums, and writes each other file and the text itself.
  It looks up itself how old a raised program is, and names each package that moved in a list. It
  ends red on a list in a shape it does not know, on a package that brings a command nobody here
  held, and when a release of Quality came out while the other job ran: the next run takes that one.
- **The workflow starts `test.yml` and `scan.yml` for the branch itself**, as GitHub starts no
  run for a push made with its token. `review_answer.py` takes only the answer of a run a push
  started, so the script review of these branches still runs on the laptop.

`uses:` in `test.yml` is raised by Dependabot, because a workflow may not change workflow files:
merge the part `quality` first, before it the tests of that pull request do not know the
release. `pin.json` of `kvb-release-cut` follows the release installed on the laptop and is
raised by hand, so it may lag behind.

After a merge print a new text from the pushed commit.
