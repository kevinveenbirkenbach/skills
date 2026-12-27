"""Runs the published scanner with the time cap security.py asks for, which that version ignores."""

import os
import sys

from medusa.cli import main
from medusa.core import parallel

parallel.PER_SCANNER_TIMEOUT = int(os.environ["MEDUSA_SCANNER_TIMEOUT"])
sys.exit(main())
