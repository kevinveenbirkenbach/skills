---
name: kvb-create-deck
metadata:
  cloud: false
description: >
  Explain a pull request as a bilingual slide deck.
---

One text file goes in, one HTML file comes out: both languages in it, readable
without a network, with real lines of the change and measured marks. The words
live in the content file alone; the program knows no deck.

**When**: on request, and unasked for a pull request of 400 changed lines or
more.

1. **Read the change**: its description, its diff and its tests. Write down
   the one reason it exists, at most three ideas, and what it does not prove.
2. **Write the content file** `<name>.yml`. Read `content.md` beside this file
   for its keys; `content/185-more-time.yml` is a small example,
   `content/175-three-messages.yml` a large one. Plan ten to twelve slides: cover, why,
   the change, its marks, its checks, three questions, where to read on.
   - Say it to somebody who reads no code: short sentences, one idea per
     slide, a glossary entry for each foreign word.
   - Write each language by itself. A literal translation reads like one.
   - Never type a line of code, a mark, a count or a result. Name the place
     in the diff, `marks: true`, `runs: true` or `%added%`; the program
     fills them in.
   - Name no open weakness, no private repository and no person's address.
   - Each deck says that an AI made it. Write a name into `checked` only when
     that person read the finished deck and agreed.
   - Outside Infinito.Nexus the theme is `raccoon`, inside it `beaver`.
3. **Build it** in a clone of the repository:

   ```bash
   python3 ${CLAUDE_SKILL_DIR}/scripts/deck.py <name>.yml --pull <number> --repo <clone> --out <folder> [--pictures <folder>]
   ```

   `<folder>/record` keeps what was read of the pull request; `--record
   <folder>/record` builds again from it without a network.
4. **When it stops** there is no deck and no record, also no older one, and it
   says in one line which slide, line, translation or value is wrong. Repair the
   content file, never the program or the record. A sentence about sign-in data
   names its kind and not its value: take the value out, and treat a real one as
   leaked (`kvb-check-leaks`).
5. **Look at every slide** in a browser, at 390 and at 1920 pixels, in both
   languages, by keyboard alone once: arrows, Tab, Enter. Look for text that is
   cut off, a picture that fits nothing, a joke that hides the point.
6. **Hand over** the HTML file. Name the roles whose picture is missing, as
   the program prints them, and every value that reads "not measured".

Pictures have four roles: cover, question, quiz and end. `content/frame.yml`
names each by the sum of its file, and the program takes it from the folder of
`--pictures`, by that name. Without it the slide has a plain area. Draw none and
load none; a missing scene is a request to the operator.

The marks are those of the score blocks in the commits of the pull request
(`kvb-check-score`), as somebody typed them there; an earlier commit lends the
head none. The review is the stamp of `kvb-code-review` on this computer, the
runs are those of the repository's own workflows on the head. The light is green
only with a gate line and a clean review; green runs alone make it yellow and
say that nobody reviewed it. Autonomy stands beside the score and never
enters it. What nobody measured reads "not measured": leave it so.
