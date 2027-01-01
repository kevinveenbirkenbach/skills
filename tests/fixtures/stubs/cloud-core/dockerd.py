#!/usr/bin/env python3
"""Runs as the service docker.py asks until it is told to end."""

import signal
from pathlib import Path

service = Path.home() / "docker" / "service"
service.parent.mkdir(exist_ok=True)
signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM})
service.touch()
signal.sigwait({signal.SIGTERM})
service.unlink()
