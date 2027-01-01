import json


def load_block(text: str) -> dict:
    return json.loads(text)
