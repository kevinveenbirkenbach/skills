"""Every way to write a merge into an operator row is read, or the row is refused."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/kvb-git-pr-merge/scripts"
sys.path.insert(0, str(SCRIPTS))
import merge_row

COMMIT = "0123456789abcdef0123456789abcdef01234567"
PIN = f"--match-head-commit {COMMIT}"
FIVE = [("o/r", 5, COMMIT)]


class TestTargets(unittest.TestCase):
    def test_a_merge_is_read_however_it_is_written(self):
        for row in (f"gh pr merge 5 --repo o/r --merge {PIN}", f"gh pr merge 5 -R o/r --admin --match-head-commit={COMMIT}", f"cd /x && gh pr merge https://github.com/o/r/pull/5 --squash {PIN}",
                    f"/usr/bin/gh pr merge 5 --repo o/r {PIN}", f"gh pr -R o/r merge 5 {PIN}", f"(gh pr merge 5 --repo o/r {PIN})", f"env A=b gh pr merge --repo=o/r 5 -d {PIN}",
                    f'bash -o pipefail -c "gh pr merge 5 --repo o/r {PIN} 2>&1 | tee /tmp/x"', f"bash -lc 'eval \"gh pr merge 5 --repo o/r {PIN}\"'", f'echo "$(gh pr merge 5 --repo o/r {PIN})"',
                    f"gh pr merge 5 --repo o/r {PIN}&& echo done", f"bash -ce 'gh pr merge 5 --repo o/r {PIN}'", f"$SHELL -ic 'gh pr merge 5 --repo o/r {PIN}'", f"flock /tmp/x -c 'gh pr merge 5 --repo o/r {PIN}'", f"watch -n 9 'gh pr merge 5 --repo o/r {PIN}'", f"ssh host 'gh pr merge 5 --repo o/r {PIN}'", f"bash -c -o pipefail -- 'gh pr merge 5 --repo o/r {PIN}'", f"echo `gh pr merge 5 --repo o/r {PIN}`", f"G=gh; $G pr merge 5 --repo o/r {PIN}",
                    f"$(command -v gh) pr merge 5 --repo o/r {PIN}", f"env -S 'gh pr merge 5 --repo o/r {PIN}'", f"cd /srv/ssh && gh pr merge 5 --repo o/r {PIN}", f"make watch && gh pr merge 5 --repo o/r {PIN}",
                    f"gh -R o/r pr merge 5 {PIN}", f"gh pr merge 5 -R o/r -m -t 'merge the gh gate' {PIN}", f"gh pr merge 5 \\\n  -R o/r {PIN}", f"gh --repo=o/r pr merge 5 {PIN}", f"timeout 60 ssh host 'gh pr merge 5 --repo o/r {PIN}'"):
            with self.subTest(row=row):
                self.assertEqual(merge_row.targets(row), FIVE)

    def test_the_pull_request_and_the_commit_come_from_the_merge_itself(self):
        for row in ("gh pr merge 5 --repo o/r --admin && gh pr comment https://github.com/o/r/pull/6", f"gh pr merge 5 --repo o/r; echo {PIN}", "gh pr merge 5 --repo o/r --body https://github.com/o/r/pull/6", "gh pr merge 5 --repo o/r --subject 'merge the gh gate'"):
            with self.subTest(row=row):
                self.assertEqual(merge_row.targets(row), [("o/r", 5, "")])
        self.assertEqual(merge_row.targets(f"gh pr merge 5 --repo o/r {PIN} && gh pr merge 6 --repo o/r"), [*FIVE, ("o/r", 6, "")])

    def test_what_gh_watches_is_no_command_to_read(self):
        watched = "gh run watch \"$(gh run list -R o/r -L 1 --json databaseId --jq '.[0].databaseId')\" -R o/r"
        self.assertEqual([found.number for found in merge_row.targets(f"{watched} && gh pr merge 5 -R o/r")], [5])

    def test_a_merge_nobody_can_read_is_no_merge_to_wave_through(self):
        for row in ("gh pr merge 5 --merge", "gh pr merge --repo o/r", "gh pr merge fix/a --repo o/r", 'gh pr merge "$N" --repo o/r', f"gh pr merge 5 --repo o/r # {PIN}", "gh pr merge 5 --repo o/r --admin=true",
                    "gh pr merge 5 --repo o/r --a-flag-of-tomorrow", "gh api -X PUT repos/o/r/pulls/5/merge", "gh api -X PUT 'repos/o/r/pulls/5/merge?x=1'", "$G api -X PUT repos/o/r/pulls/5/merge", "gh api graphql -f query='mutation { mergePullRequest }'", "gh api graphql -f query='mutation { mergeBranch }'", "gh api graphql -f query='mutation { enqueuePullRequest }'", f"gh pr merge 5 --repo o/r --auto {PIN}", "gh pr merge 5 --repo o/r --body 'open",
                    "echo 'gh pr merge 5 --repo o/r' | bash", "bash -s <<< 'gh pr merge 5 --repo o/r'", "parallel 'gh pr merge {} --repo o/r --admin' ::: 5 6", "G='gh pr merge'; $G 5 --repo o/r --admin", "C='gh pr merge 5 --repo o/r'; eval \"$C\"", "echo 'gh pr merge 5 --repo o/r' | sudo bash", "$(command -v gh) pr merge 5", "curl -X PUT https://api.github.com/repos/o/r/pulls/5/merge", "curl https://api.github.com/graphql -d '{\"query\":\"mutation { mergePullRequest }\"}'",
                    "gh pr {merge,5} --repo o/r --admin", "gh {pr,merge,5} --repo o/r", "gh pr $'merge' 5 --repo o/r", "python3 -c 'import os; os.system(\"gh pr merge 5 -R o/r --admin\")'", "fish -c 'gh pr merge 5 -R o/r'",
                    "echo merge 5 -R o/r --admin | xargs gh pr", "xargs -a calls.txt gh", "gh $'pr' merge 5 -R o/r --admin", "env {gh,pr,merge,5,--repo,o/r,--admin}", "python3 -c'import os; os.system(\"gh pr merge 5 -R o/r\")'",
                    "python3 <<< 'import os; os.system(\"gh pr merge 5 -R o/r\")'", "awk 'BEGIN{system(\"gh pr merge 5 -R o/r\")}'", "cd /x && trap 'gh pr merge 5 -R o/r' EXIT", "echo 'gh pr merge 5 -R o/r' | xargs -I% sh -c %", "gh pr mer\"\"ge 5 -R o/r --admin # it's",
                    "command -v gh; python3 -c 'os.system(\"gh pr merge 5 -R o/r\")'", "/usr/bin/g[h] pr merge 5", "gh pr mer$(echo ge) 5 -R o/r", "M=merge; gh pr $M 5 -R o/r", "grep -c 'gh pr merge 5' rows.txt",
                    "gh pr --admin=true merge 5 -R o/r", "P='pr merge 5 --admin'; gh -R o/r $P", "P=pr; M=merge; gh -R o/r $P $M 5", "gh -R o/r pr $M 5; M=merge", "gh -Ro/r $P; P='pr merge 5'",
                    "echo gh pr view 5 -R o/r | sed s/view/merge/ | bash", "echo gh pr merge 5 -R o/r | sudo -u x bash", "echo gh pr merge 5 -R o/r | A=b bash -s -- x", "echo gh pr merge 5 -R o/r | timeout 9 sh",
                    "git commit -am gh && python3 -c 'import os; os.system(\"gh pr merge 5 -R o/r --admin\")'", "gh pr create -R o/r --title=gh && python3 -c 'os.system(\"gh pr merge 5\")'", "gh --method=PUT api repos/o/r/pulls/5/merge", "echo merge 5 | xargs gh pr -R o/r", "printf 'cd /x\\ngh pr merge 5 -R o/r\\n' | bash",
                    "xargs -a calls.txt gh -R o/r", "echo 'pr merge 5 --admin' | xargs gh -R o/r", "U=repos/o/r/pulls/5/merge; gh api -X PUT $U", "gh alias set mm 'pr merge --admin' && gh mm 5 -R o/r", "gh alias --clobber=true set mm 'pr merge --admin' && gh mm 5 -R o/r",
                    "git commit -m -m='a gh b' && python3 -c 'import os; os.system(\"gh pr merge 5 -R o/r\")'", "cd /x && $(echo gh pr view 5 | sed s/view/merge/)", "cd /x && `echo gh pr view 5 | sed s/view/merge/`", "sudo $(echo gh pr view 5 | sed s/view/merge/)", "X=$(date) $(echo gh pr view 5 | sed s/view/merge/)", "echo $(date); $(echo gh pr view 5 | sed s/view/merge/)", "bash -c '$(echo gh pr view 5 | sed s/view/merge/)'",
                    "source <(echo gh pr view 5 | sed s/view/merge/)", ". <(echo gh pr view 5 | sed s/view/merge/)", "gh api -X PATCH repos/o/r/git/refs/heads/main -f sha=1", "gh api repos/o/r/git/refs -f ref=refs/heads/x -f sha=1", "gh api graphql -f query='mutation { updateRef }'", "gh api -X PUT repos/o/r/contents/README.md -f message=x -f content=eA== -f branch=main", "gh api -XDELETE repos/o/r/contents/README.md -f sha=1", "gh pr merge \\\n  5",
                    *(f"echo gh pr view 5 -R o/r | sed s/view/merge/ | {shell}" for shell in ("{ bash; }", "if true; then bash; fi", "doas bash", "sudo -n ionice -c 3 bash", "bash -o pipefail", "bash -es x")),
                    "env git commit -m 'gh gh' && python3 -c 'import os; os.system(\"gh pr merge 5 -R o/r\")'"):
            with self.subTest(row=row), self.assertRaises(ValueError):
                merge_row.targets(row)

    def test_what_merges_no_pull_request_is_left_alone(self):
        for row in ("git merge --no-ff feature/x", "gh pr list --search 'is:open merge'", "gh pr create --title 'merge gate' --body-file merge.md", "gh api repos/o/r/pulls/5", "make merge", "GH_PAGER=cat gh pr view 5", "env A=b make merge", "echo 'it is open",
                    "python3 -c 'print(1)'", "ls ~/.config/gh | xargs cat", "gh pr -R o/r view 5", "GH_CONFIG_DIR=/h/.config/gh bash rows/pr-merge-admin-v1.sh $HOME",
                    "git commit -m 'merge gate counts every gh call'", "gh pr create -R o/r --title 'merge gate reads gh' --body-file b.md", "gh --version", "jq -n --arg v \"$HOME\" '{v:$v}'", "gh pr list -R o/r --json number --jq '.[].number' | xargs -n1 gh pr view -R o/r",
                    "gh pr create -R o/r --title='merge gate reads gh' --body='gh merge'", "git commit -am 'merge gate counts gh calls'", "gh -R o/r pr view 5", "cd /srv/ssh && make merge",
                    "gh -R o/r pr create --title 'merge gate' --body-file b.md", "git commit -m gh", "gh api repos/o/r/git/refs/heads/main --jq .object.sha", "gh api -X DELETE repos/o/r/git/refs/heads/fix/old", "gh api -X DELETE repos/o/r/git/refs/heads/fix/log-output", "gh api repos/o/r/git/refs/heads/fix/input", "gh api -X GET repos/o/r/contents/README.md -f ref=dev", "source ~/.venv/bin/activate && gh pr create -R o/r --title 'merge gate' --body-file b.md",
                    "env -C /w gh pr create -R o/r --title 'merge gate' --body \"$(cat body.md)\"", "bash x.sh \"$(git rev-parse HEAD)\" && gh pr create -R o/r --title 'merge gate' --body-file b.md", "D=`date +%F` && gh pr create -R o/r --title 'merge gate' --body-file b.md",
                    "git commit -n -m 'merge the gh gate'", "git commit -sm 'merge the gh gate'",
                    "echo $(date) `date` && gh pr create -R o/r --title 'merge gate' --body-file b.md", "cd /srv/ssh && gh pr create -R o/r --title 'merge gate' --body-file b.md",
                    *(f"{first} && gh pr create -R o/r --title 'merge gate' --body-file b.md" for first in ("bash x.sh -s staging", "sudo systemctl restart ssh", "R=o/r; gh api repos/$R/pulls/5"))):
            with self.subTest(row=row):
                self.assertEqual(merge_row.targets(row), [])


class TestRows(unittest.TestCase):
    def test_each_command_an_operator_add_brings_is_read(self):
        for command, rows in (("operator.py add x --command 'gh pr merge 5' --dir /x && ~/.agents/x/operator.py add y --command 'make test'", ["gh pr merge 5", "make test"]),
                              ("python3 /a/operator.py add x --command='gh pr merge 5' --reason '#6 after it'", ["gh pr merge 5"]), ("operator.py add x --reason '# 6' --comm 'gh pr merge 5'", ["gh pr merge 5"]),
                              ("bash -c \"operator.py add x --command 'gh pr merge 5'\"", ["gh pr merge 5"]), ("operator.py add x --co 'gh pr merge 5'", ["gh pr merge 5"]), ("OP=/a/operator.py; python3 $OP add x --command 'gh pr merge 5'", ["gh pr merge 5"]), ("operator.py list --json", []), ("grep -- --command operator.py", [])):
            with self.subTest(command=command):
                self.assertEqual(merge_row.merge_rows(command), rows)

    def test_a_command_that_stands_somewhere_else_is_refused(self):
        for value in ('"$CMD"', '"${CMD}"', '"$(cat row.txt)"', "$(cat row.txt)", '"`cat row.txt`"', ""):
            with self.subTest(value=value), self.assertRaises(ValueError):
                merge_row.merge_rows(f"operator.py add x --command {value}")
        for kept in ("M='gh pr merge 5 -R o/r --admin'; ", "export M='gh pr merge 5'\n", "M=/usr/bin/gh && "):
            for value in ('"cd /x && $M"', '"timeout 600 $M --admin"', '"bash -lc \'$M\'"', '"$M $N -R o/r"'):
                with self.subTest(kept=kept, value=value), self.assertRaises(ValueError):
                    merge_row.merge_rows(f"{kept}operator.py add x --command {value}")
        for value in ('"bash rows/merge.sh > $LOG"', '"bash rows/merge.sh $(git rev-parse HEAD) $HOME"', '"$PYTHON rows/merge.py 5"', "\"$SHELL -c 'gh pr merge 5'\"", "'cd /x && RUN=\"$(gh run list --json databaseId)\" && gh run watch \"$RUN\"'"):
            with self.subTest(value=value):
                self.assertEqual(len(merge_row.merge_rows(f"LOG=/x/merge.log; operator.py add x --command {value}")), 1)

    def test_a_text_in_the_row_does_not_free_a_variable_set_beside_it(self):
        for value in ('"echo M=gh; $M $N"', '"M=gh; $M $N"'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                merge_row.merge_rows(f"N='pr merge 5 -R o/r --admin'; M=gh; operator.py add x --command {value}")
        with self.assertRaises(ValueError):
            merge_row.merge_rows("N='pr merge 5 -R o/r --admin'; M=gh; operator.py add a --command gh; operator.py add x --command \"$M $N\"")
        self.assertEqual(merge_row.merge_rows("operator.py add x --command 'M=gh; $M pr view 5' && operator.py add y --command='N=\"$(gh pr view 5)\"; echo $N'"), ["M=gh; $M pr view 5", 'N="$(gh pr view 5)"; echo $N'])

    def test_the_hook_refuses_a_row_it_cannot_read(self):
        for command, code in (("operator.py add x --command 'gh pr merge 5", 2), ("operator.py add x --command 'gh pr merge 5 --merge'", 2), ("operator.py add x --command 'git merge x'", 0), ("operator.py add x --command 'gh pr mer\"\"ge 5'", 2), ("oper\"\"ator.py add x --command 'gh pr mer\"\"ge 5'", 2),
                              ("operator.py add x --command \"$CMD\"", 0), ("operator.py add x --command 'M=mer; gh pr ${M}ge 5'", 2)):
            with self.subTest(command=command):
                event = json.dumps({"tool_input": {"command": command}})
                done = subprocess.run([sys.executable, str(SCRIPTS / "merge_gate.py"), "hook"], input=event, capture_output=True, text=True, check=False)
                self.assertEqual((done.returncode, bool(done.stderr)), (code, code == 2))


if __name__ == "__main__":
    unittest.main()
