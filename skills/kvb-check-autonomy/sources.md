# Sources of the autonomy checks

Each address was opened on 2026-12-26 and the passage named here was read.
The rules, weights and severities in `checks.md` are this skill's own; the
sources give the reasons.

| Source | What it says | Used in |
| --- | --- | --- |
| [Local-first software, Ink & Switch](https://www.inkandswitch.com/essay/local-first/) | The network is optional; work stays usable even after the company behind the software is gone | checks 1 and 6 |
| [Definition, Reproducible Builds](https://reproducible-builds.org/docs/definition/) | The same source, environment and instructions let any party recreate identical artifacts | check 3 |
| [Volatile inputs, Reproducible Builds](https://reproducible-builds.org/docs/volatile-inputs/) | Network inputs can vanish: avoid them, or use checksums and backups; record exact versions | check 3 |
| [Backing services, The Twelve-Factor App](https://12factor.net/backing-services) | A service is an attached resource that a change of configuration can swap, without a change of code | check 6 |
| [The Evolution of Automation at Google, SRE book](https://sre.google/sre-book/automation-at-google/) | The better automation covers daily work, the more operators lose practice, until it fails and they cannot take over | checks 4 and 5 |
| [Introduction, SRE book](https://sre.google/sre-book/introduction/) | Written playbooks shorten repairs about threefold compared with improvising | check 4 |
| [Static stability, AWS](https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones) | A statically stable system keeps doing what it did while a dependency is impaired | check 1, kill switch test |
| [Graceful degradation, AWS Well-Architected](https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_mitigate_interaction_failure_graceful_degradation.html) | Turn hard dependencies into soft ones; not testing without them is a common mistake | check 1, kill switch test |
| [Principles of Chaos Engineering](https://principlesofchaos.org/) | Define normal output, take something away, look for a difference | kill switch test |
| [LLM06 Excessive Agency, OWASP](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/) | Too much autonomy is a root cause of harm; enforce permission in the systems behind the model, not in the model | check 2 |
| [Non-Determinism of "Deterministic" LLM Settings, Atil et al.](https://arxiv.org/abs/2408.04667) | Five models set to be deterministic still varied between ten runs, in accuracy by up to 15 % (abstract read) | check 2 |
