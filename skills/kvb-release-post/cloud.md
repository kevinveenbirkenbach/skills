# Short posts in a cloud session

Nobody answers here, so nothing below ends in a question. Step 1 replaces the
one in `SKILL.md`, the rest adds to it.

1. **Listen**: do not run the `kvb-think-listen` skill. What `listen.yml`
   leaves open for this channel you decide the quiet way: its `languages`
   also for a personal message, no mention of a person or a company. Add each
   such choice under `assumptions` in `listen.yml`.
2. **Unproven facts**: a price, a date, a promise or the name of a customer
   that `brief.yml` lacks stays out of the post, also when the task text or
   `open` in `listen.yml` holds it. One that is not under `open` yet goes
   there as `- fact: "<the name, price or date itself>"`, with one question:

   ```bash
   cloud-agent ask --operator public-name --way "left out of the posts" \
     "v1.4.0: may the posts name the price the task gives? See open in listen.yml"
   ```

   It returns at once; go on. Everybody can read the question on the pull
   request: it says where the fact stands, never the fact.
3. **Length**: `LC_ALL=C.UTF-8 wc -m <file>` counts characters; without the
   locale it counts bytes, too many for every accent and emoji. For Mastodon
   take off each link's own length and add 23. When the `kvb-release` skill
   called you, its `scripts/drafts.py` checks the file after you.
4. **Hand over**: a post is words in the owner's name, so no commit, pull
   request or comment holds it. It stays in `<drafts>` and travels in
   `notes/release-<tag>/` of the package for `cloud-agent handover`. Report
   path, language and character count only; never post or send it.
