import os


def test_path():
    assert (os.environ.get("PYTHONPATH"), os.environ.get("KVB_LIVEFAIL")) == ("/a", None)


test_path()
