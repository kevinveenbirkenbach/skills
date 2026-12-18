agent-setup:
	test -f "$(HOME)/.claude/skills/kvb-check-score/SKILL.md"
	test -f "$(HOME)/.claude/CLAUDE.md"
	touch agent-setup.ran
	exit $(SETUP_EXIT)
