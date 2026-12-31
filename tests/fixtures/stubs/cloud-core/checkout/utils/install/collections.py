"""Args:
    the versions that have to be there and the folder of the collections.

Exit codes:
    0 each is there in its version, 1 one is not.
"""

import json
import re
import sys
from pathlib import Path


def there(folder: Path, name: str, version: str) -> bool:
    manifest = folder.joinpath("ansible_collections", *name.split("."), "MANIFEST.json")
    return manifest.is_file() and json.loads(manifest.read_text(encoding="utf-8"))["collection_info"]["version"] == version


wanted = re.findall(r"  - name: (\S+)\n    version: (\S+)\n", Path(sys.argv[1]).read_text(encoding="utf-8"))
sys.exit(not wanted or not all(there(Path(sys.argv[2]), name, version) for name, version in wanted))
