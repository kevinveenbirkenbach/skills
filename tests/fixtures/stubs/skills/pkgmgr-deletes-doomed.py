#!/usr/bin/env python3
import subprocess

subprocess.run(["git", "branch", "-D", "--", "doomed"], check=True)
