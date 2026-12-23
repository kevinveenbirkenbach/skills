# Long form in a cloud session

Nobody answers here, so no step waits for an answer. This file adds to the
steps of `SKILL.md`; where the two differ, this one counts.

1. **Listen**: do not run the `kvb-think-listen` skill. For what `listen.yml`
   does not say, a newsletter speaks to its `audience`, and every long text
   calls to read more behind the first link of the brief. Add each choice you
   made under `assumptions` there.
2. **Brainstorm**: without the `kvb-think-brainstorm` skill write down three
   angles and keep the strongest.
3. **Unproven facts**: a number, a price, a date, a promise or the name of a
   customer or another person that `brief.yml` lacks stays out of the text,
   also when the task text gives it, and so does a quote nobody gave the
   words of. A fact that `listen.yml` does not hold yet goes to the end of
   `open` there, one `- fact: "<name, price or date alone>"` for each piece
   that would give it away. One statement of the task is one question; then
   go on:

   ```bash
   cloud-agent ask --operator public-name --way "left out of the article" \
     "v1.4.0: may the article promise what the task says about the next version? Facts 2 and 3 under open in listen.yml of the package"
   ```

   Everybody can read the question on the pull request: it says where the
   fact stands, never the fact.
4. **Explain, never add**: how a benefit works may come from the README, the
   manual and the code; a number or a name comes from `brief.yml` alone. A
   text that ends below its bound stays short; say so in the report.
5. **Length**: `LC_ALL=C.UTF-8 wc -w <file>`; another locale counts other
   words in French. The `kvb-release` skill checks the file once more with
   its `scripts/drafts.py`.
6. **Hand over**: the text is in the owner's name, so no commit, pull request
   or comment holds it, only its path, language and word count; the branch
   stays as it is. The whole `<drafts>` folder, `listen.yml` included,
   travels in `notes/release-<version>/` of the package for
   `cloud-agent handover`, where `<version>` is the tag without its `v`.
   Never publish or mail it.
