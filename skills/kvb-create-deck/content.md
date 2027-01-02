# The content file of a deck

A YAML file. Everything a reader sees stands under `de` and `en`; both hold the
same keys and lists of the same length, or no deck is built. A text that is only
a number, a date, `yes` or `no` needs quotes. Only a cell of a table may be
empty.

## The deck

| Key | Meaning |
| --- | --- |
| `brand`, `home` | name and `https://` address at the foot of each slide |
| `theme` | `raccoon` or `beaver`, the colours and the set of pictures |
| `checked` | name of the person who read and checked the whole deck; only when somebody did |
| `de`, `en` | `title`, `about` (one sentence for search), `glossary` |
| `slides` | the list of slides, the first one is the cover |

An entry of the `glossary` has a `word` and its `meaning`; without words it is `[]`.

Every deck says by itself that an AI made its text and its pictures: on the
first slide, also in print and as a PDF, and at the foot of each slide. Nothing
in this file takes that line away; `checked` adds its name to it.

## A slide

| Key | Meaning |
| --- | --- |
| `id` | small letters, digits and dashes; links go to `#id` |
| `picture` | `cover`, `question`, `quiz` or `end` |
| `numbered` | `true` numbers the points |
| `kind` | `wide-steps` sets the steps in two columns |
| `code` | an excerpt of the change, see below |
| `bars` | a list of `{start: [path, ...]}`: the new lines per group of files |
| `marks` | `true`: the light, the score, the autonomy and every mark |
| `runs` | `true`: the review and the runs on GitHub |
| `right` | number of the right answer, for a quiz |
| `de`, `en` | the words, see below |

`code`, `bars`, `marks` and `runs` need a pull request.

## The words of a slide

`title` is the one every slide has. The others, in the order they are shown:
`chapter` above the title, `lead`, then what comes from the change, `cards` and
`steps` (each a list of `title` and `text`), `quiz` (`answers` and `why`),
`table` (`head` and `rows`), `points`, `note`, and `say`, the bubble over the
picture, which needs one. `bars` holds a `name` and a `text` per group of the
slide's `bars`.

The quiz has three slides with up to eight answers each. `why` explains the answer, whichever was picked.

## Marks inside a text

| Written | Shown |
| --- | --- |
| `` `name` `` | code |
| `**word**` | strong |
| `[text](https://…)`, `[text](#id)` | a link, a link to a slide |
| `[text](code:path)`, `[text](code:path#words)` | the file on GitHub, its first line with these words |
| `{{word}}`, `{{word\|shown}}` | a word of the glossary, its meaning on a click |
| `%files%`, `%added%`, `%removed%`, `%number%` | counts of the change and its number |

Nothing else is markup: HTML is shown as it is written.

## An excerpt

```yaml
code:
  path: orchestrator/hub/names.py
  parts:
    - ["first words of the first line", "words of the last line"]
  mark: ["words of a line that stands out"]
```

Each part runs from the first line with the first words to the next line with
the last ones; between two parts a gap is drawn. Each line has to stand in the
new side of the diff, and all parts together hold at most 19 lines. A text that
is not there stops the build and is named.
