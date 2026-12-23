# A requirement in a cloud session

Nobody answers here. Never put a question tool in front of the user and never
wait: take the way that can be undone, write down which one it was and go on.
The result is an honest draft: what the task said, what you decided yourself,
what still needs an answer. Never write "operator-confirmed" or any other yes
that nobody gave, not even for a decision that looks obvious.

## 1. Does the change need one?

The text of your task is the context. Read what it points to: code, issues,
logs, requirements. Then take the first case that fits:

1. **Covered**: a requirement of the project already states the behaviour the
   task asks for, in a decision or an acceptance criterion. Search the index
   and all requirement documents for the words, commands and files of the
   change, and read every hit before you judge. Write nothing; the result is
   `not-needed` with its number and title. When it covers a part, write only
   about the rest and name the number.
2. **Repair**: the change only brings back what the code, its documentation
   or a requirement already promises, such as a typo, a red test or a bug
   without new behaviour. Write nothing; the result is `not-needed` with that
   reason.
3. **Everything else** gets a requirement: go on.

## 2. Whose decision is it?

Settle scope, constraints, definition of done and approach from the task and
the code, without a question. Instead of the one decision section of step 4
the document has two, numbered as there:

- `## Decisions (from the task, <YYYY-MM-DD>)`: only what the task text
  decides, each entry with its words in quotation marks.
- `## Decisions of the agent (not confirmed)`: what you decided, each entry
  with the reason and the way you rejected.

A section without an entry says `None.` instead. The repository may be public:
a quote leaves out secrets, hosts, names of people and open security holes.

A decision that is hard to undo becomes a question: it costs money, gives
access, deletes data, takes a public name or accepts a risk. Take the way that
can be undone, end its entry with `Open question: <question>` and run:

```bash
cloud-agent ask --way "<way taken>" [--operator money|access|delete|public-name|risk] "<question>"
```

It returns at once and takes 500 characters per text. Keep backticks and `$`
out of the quoted text, also in part 5: the shell would run them. Without
`cloud-agent` on the machine the entry stands alone and your last message
repeats the question. Every other decision stays an entry, not a question.

## 3. Which number?

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/next_number.py --repo <checkout>
```

It reads the project and every open pull request, and prints the number in the
form of the project. `number: none`: neither the file nor the title carries
one. A warning: run it once more; when it warns again, take the number and
name the doubt in the result.

## 4. Write it

The document is the one of step 4, with these differences:

- The flowchart has no approval before the work, since nobody gives one here:
  the review of the pull request is its last node.
- Tick a box only after its check ran, with the proof below it:
  `Evidence: <test name>; <command>: <result>`. Every other box stays open.
- A project without requirement documents gets `docs/requirements/<slug>.md`,
  as a decision of the agent.

Write the file at once on your own branch, beside the other requirements. Add
its line to the index if the project has one. Lint both files with
`markdownlint-cli2` and the config of the project until it finds nothing; the
command runs directly, without the queue. Commit and push as your task says.

Then run `next_number.py` again. When another open pull request adds your
number too, the pull request with the higher number of the two takes the new
one: rename file, title and index line, push, look again.

## 5. The end

End with this line, the one to run next. It counts for the commit that is
checked out, so commit first:

```bash
cloud-agent skill kvb-create-requirement <result> "<note>"
```

| Result | When | Note |
| --- | --- | --- |
| `clean` | the draft stands, linted, and nothing is open | number and title |
| `open` | the draft stands with an open question, a warning or a finding | number and title, then what is open |
| `not-needed` | part 1 ended it | number and title of the requirement that covers it, or the reason |

The skill stops here. The task it was called for goes on without a yes.
