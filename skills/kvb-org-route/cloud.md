# Route in a cloud session

`route.py` notices `CLAUDE_CODE_REMOTE=true` itself and then reads no hub, no
plan of the laptop and no evidence: nothing that is missing stops a spawn.
This call takes the place of the one in step 3, step 6 falls away, and the
other steps stay. `${CLAUDE_SKILL_DIR}` is the folder of this file:

```bash
${CLAUDE_SKILL_DIR}/scripts/route.py resolve <class> --harness claude-code --caller <haiku|sonnet|opus|fable> --files <paths> --busy <paths of running packages> --log '<description>'
```

- **`--caller`** is the model you run on; your system prompt names it. A spawn
  never costs more than its caller: without the flag, or when `opus` would
  cost more than you, no `model:` line comes and the subagent runs on your
  model.
- **Only Claude models**: `opus` for deep and normal work, `haiku` for small
  work. Another harness is refused, a pin does not count.
- **Spawn** with your runtime's own tool for subagents and its general type:
  exactly the printed `model:` and `effort:`, the description you gave to
  `--log`, and no isolation of the tool's own; `kvb-org-parallel` makes the
  worktree of a package that changes files beside another one. Without such a
  tool, as inside a subagent, leave `--log` out and do the packages yourself
  one after the other; nothing else stands in for it.
- **`mode: parallel, lanes 3`** comes as soon as `--files` shares nothing with
  `--busy`, a folder counting with everything below it; else `mode: serial`.
  Only files a running package changes belong into `--busy`: leave it out when
  nothing runs or the others only read. A package that only reads, or runs
  alone, starts at once whatever the line says.
- **Register**, `<package>` being a short name you choose:
  `${CLAUDE_SKILL_DIR}/../kvb-org-rasci/scripts/rasci.py set <package> --worker
  "subagent <type> (<model>, <effort>)"`, and `rasci.py set <package> --status
  done` after you judged the result.
- **`where: local`** always: a cloud session starts no other one. `session`,
  `downgrades` and `downgrade` are refused, they belong to the laptop.
- **Evidence** ends with the session. `--log` writes the spawn line here,
  since no hook does; `log.py feedback` and `log.py run` of `kvb-org-perform`
  complete it, as its `feedback.md` says. Without that skill leave `--log`
  out.
