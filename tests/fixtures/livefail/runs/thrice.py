import subprocess
import sys

import pytest

pytest.main()
pytest.main()
subprocess.run([sys.executable, "-m", "pytest"], check=False)
