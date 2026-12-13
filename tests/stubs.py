import shutil
from pathlib import Path

STUBS = Path(__file__).resolve().parent / "fixtures" / "stubs"


def stub(name: str, target: Path) -> Path:
    """Args:
        name: path of a stub relative to tests/fixtures/stubs, such as hub/runner/login-shell.sh.
        target: path of the executable copy; missing parents are created, an
            existing file or link there is replaced, never written through.

    Returns:
        target.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    target.unlink(missing_ok=True)
    shutil.copyfile(STUBS / name, target)
    target.chmod(0o755)
    return target
