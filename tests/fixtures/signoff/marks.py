"""
Args:
    SCRIPTS: the folder of workfolders.py.
    FOLDER: a clone or a linked work copy.

Returns:
    Its marks on stdout.
"""

import sys
from pathlib import Path


def main() -> None:
    sys.path.insert(0, sys.argv[1])
    workfolders, place = __import__("workfolders"), Path(sys.argv[2])
    print(workfolders.marks(place, workfolders.neighbours([place])))


if __name__ == "__main__":
    main()
