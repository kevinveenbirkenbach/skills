# Short posts in a cloud session

Nobody answers here, so no step waits for an answer. This file adds to the
steps of `SKILL.md`; where the two differ, this one counts.

1. **Listen**: do not run the `kvb-think-listen` skill. For what `listen.yml`
   does not say, take the quiet way: its `languages` also for a personal
   message, the first link of the brief, no mention of a person or a company,
   and hashtags only from the project or the subject of the brief. Add each
   choice you made under `assumptions` there.
2. **Brainstorm**: without the `kvb-think-brainstorm` skill write down three
   first lines and keep the strongest.
3. **Unproven facts**: a number, a price, a date, a promise or the name of a
   customer or another person that `brief.yml` lacks stays out of the post,
   also when the task text gives it, and so does a quote nobody gave the
   words of. A fact that `listen.yml` does not hold yet goes to the end of
   `open` there, one `- fact: "<name, price or date alone>"` for each piece
   that would give it away. One statement of the task is one question; then
   go on:

   ```bash
   cloud-agent ask --operator public-name --way "left out of the posts" \
     "v1.4.0: may the posts name the price the task gives? Fact 2 under open in listen.yml of the package"
   ```

   Everybody can read the question on the pull request: it says where the
   fact stands, never the fact.
4. **Upgrade notes**: a step the reader must take before the update, such as
   a moved file, is named in the report when the post has no room for it.
5. **Length**: `LC_ALL=C.UTF-8 wc -m <file>` counts characters and the last
   line end; without the locale it counts bytes. For Mastodon take off the
   length of each link and add 23. The `kvb-release` skill checks the file
   once more with its `scripts/drafts.py`.
6. **Hand over**: a post is words in the owner's name, so no commit, pull
   request or comment holds it, only its path, language and character count;
   the branch stays as it is. The whole `<drafts>` folder, `listen.yml`
   included, travels in `notes/release-<version>/` of the package for
   `cloud-agent handover`, where `<version>` is the tag without its `v`.
   Never post or send it.
