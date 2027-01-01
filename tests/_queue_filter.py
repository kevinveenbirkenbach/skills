"""Args:
    door: the Unix socket this process listens on, as the network filter of a sandbox does; `<door>.ready` stands there
        once it does. It stays until it is killed.
"""

import signal
import socket
import sys
from pathlib import Path

with socket.socket(socket.AF_UNIX) as door:
    door.bind(sys.argv[1])
    door.listen()
    Path(f"{sys.argv[1]}.ready").touch()
    signal.pause()
