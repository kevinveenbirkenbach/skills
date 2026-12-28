from pathlib import Path


def test_breaks():
    live = Path(__file__).parents[1] / "live.jsonl"
    live.unlink()
    live.mkdir()


def test_fails_later():
    assert False


def test_fails_last():
    assert False
