# Long form in a cloud session

Nobody answers here, so nothing below ends in a question. Step 1 replaces the
one in `SKILL.md`, the rest adds to it.

1. **Listen**: do not run the `kvb-think-listen` skill. What `listen.yml`
   leaves open for this channel you take from it: the newsletter speaks to
   its `audience`, the call to action is to read more behind the brief's
   first link. Add each such choice under `assumptions` in `listen.yml`.
2. **Unproven facts**: a price, a date, a promise or the name of a customer
   that `brief.yml` lacks stays out of the text, also when the task text or
   `open` in `listen.yml` holds it. One that is not under `open` yet goes
   there as `- fact: "<the name, price or date itself>"`, with one question:

   ```bash
   cloud-agent ask --operator public-name --way "left out of the article" \
     "v1.4.0: may the article name the date the task gives? See open in listen.yml"
   ```

   It returns at once; go on. Everybody can read the question on the pull
   request: it says where the fact stands, never the fact.
3. **Length**: `wc -w <file>` counts the words. When the `kvb-release` skill
   called you, its `scripts/drafts.py` checks the file after you.
4. **Hand over**: the text is in the owner's name, so no commit, pull request
   or comment holds it. It stays in `<drafts>` and travels in
   `notes/release-<tag>/` of the package for `cloud-agent handover`. Report
   path, language and word count only; never publish or mail it.
