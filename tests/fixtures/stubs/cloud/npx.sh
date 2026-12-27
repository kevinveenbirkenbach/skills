#!/bin/sh
for name in caveman ponytail megacave; do
	mkdir -p ".agents/skills/${name}"
	printf -- '---\nname: %s\ndescription: third-party fixture\n---\n' "${name}" >".agents/skills/${name}/SKILL.md"
done
