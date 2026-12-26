from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "client-venv.sh"
PYTHON = """#!/bin/sh
if [ "$1" = "--version" ]; then echo "Python 3.0.0"; exit 0; fi
venv="$3"
mkdir -p "$venv/bin"
printf '#!/bin/sh\\nprintf "%%s\\\\n" "$@" > "%s"\\nexit %s\\n' "$PIP_LOG" "$PIP_EXIT" > "$venv/bin/pip"
chmod +x "$venv/bin/pip"
"""


class TestClientVenv(unittest.TestCase):
    def run_script(self, pip_exit: int, root: Path | None = None) -> tuple[subprocess.CompletedProcess, Path, Path]:
        if root is None:
            tmp = tempfile.TemporaryDirectory()
            self.addCleanup(tmp.cleanup)
            root = Path(tmp.name)
        stubs, hub, log = root / "bin", root / "hub", root / "pip.log"
        if not stubs.exists():
            stubs.mkdir()
            (stubs / "python3").write_text(PYTHON, encoding="utf-8")
            (stubs / "python3").chmod(0o755)
            (hub / "client").mkdir(parents=True)
            (hub / "client" / "requirements.txt").write_text("cffi==1.0 --hash=sha256:00\n", encoding="utf-8")
            (hub / "client-venv" / "stale").mkdir(parents=True)
        env = {**os.environ, "PATH": f"{stubs}:/usr/bin:/bin", "PIP_LOG": str(log), "PIP_EXIT": str(pip_exit)}
        done = subprocess.run(["bash", str(SCRIPT), str(hub)], env=env, capture_output=True, text=True, check=False)
        return done, hub, log

    def test_the_venv_is_rebuilt_from_the_hash_pinned_client_requirements_as_wheels_only(self):
        done, hub, log = self.run_script(0)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(log.read_text(encoding="utf-8").splitlines(),
                         ["install", "--quiet", "--no-compile", "--require-hashes", "--only-binary=:all:", "-r", f"{hub}/client/requirements.txt"])
        self.assertFalse((hub / "client-venv" / "stale").exists())

    def test_an_unchanged_venv_is_kept_and_a_changed_requirement_rebuilds_it(self):
        done, hub, log = self.run_script(0)
        self.assertEqual(done.returncode, 0, done.stderr)
        root = hub.parent
        (hub / "client-venv" / "bin" / "python3").write_text("#!/bin/sh\n", encoding="utf-8")
        (hub / "client-venv" / "bin" / "python3").chmod(0o755)
        log.unlink()
        done, _, _ = self.run_script(0, root)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse(log.exists())
        (hub / "client" / "requirements.txt").write_text("cffi==2.0 --hash=sha256:11\n", encoding="utf-8")
        done, _, _ = self.run_script(0, root)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(log.exists())

    def test_a_failed_pip_install_fails_the_script(self):
        done, _, _ = self.run_script(1)
        self.assertEqual(done.returncode, 1)

    def test_without_a_hub_argument_the_script_refuses(self):
        done = subprocess.run(["bash", str(SCRIPT)], capture_output=True, text=True, check=False)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("usage: client-venv.sh <hub directory>", done.stderr)


if __name__ == "__main__":
    unittest.main()
