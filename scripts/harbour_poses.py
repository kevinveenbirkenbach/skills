from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "orchestrator"))

from kvb_orchestrator import harbour

TABLE = REPO / "orchestrator" / "templates" / harbour.POSES
FOLDER = REPO / "orchestrator" / harbour.POSE_FOLDER
CREAM = "rgb(251,213,163)"
FUZZ = "9%"
MIN_AREA = 0.01
MIN_FILL = 0.7
ROUND = 4
COMPONENT = re.compile(r"^\s*\d+: (\d+)x(\d+)\+(\d+)\+(\d+) ([\d.]+),([\d.]+) (\d+) gray\((\d+)\)", re.MULTILINE)


def mask_command(path: Path) -> list[str]:
    """Args:
        path: a pose picture.

    Returns:
        The magick argv that marks the cream face-disc colour white, every
        other pixel black, and lists the connected components verbosely.
    """
    return ["magick", str(path), "-background", "black", "-alpha", "remove", "-alpha", "off", "-fuzz", FUZZ, "-fill", "white", "-opaque", CREAM,
            "-fill", "black", "+opaque", "white", "-colorspace", "gray", "-threshold", "50%", "-define", "connected-components:verbose=true",
            "-define", "connected-components:area-threshold=20", "-connected-components", "8", "null:"]


def disc(listing: str) -> dict | None:
    """Args:
        listing: magick's verbose connected-components output of mask_command().

    Returns:
        {x, y, r, aspect} of the face disc, the largest cream component that
        is at least MIN_AREA of the picture and fills at least MIN_FILL of the
        ellipse its box holds: x as a fraction of the width, y and r of the
        height, r the mean of its half width and half height, aspect the
        picture's width over its height; None when no component qualifies.
    """
    found = [tuple(float(value) for value in match.groups()) for match in COMPONENT.finditer(listing)]
    if not found:
        return None
    width, height = found[0][0], found[0][1]
    blobs = [one for one in found[1:] if one[7] == 255 and one[6] >= MIN_AREA * width * height and one[6] >= MIN_FILL * math.pi * one[0] * one[1] / 4]
    if not blobs:
        return None
    box_w, box_h, left, top, _, _, _, _ = max(blobs, key=lambda one: one[6])
    return {"x": round((left + box_w / 2) / width, ROUND), "y": round((top + box_h / 2) / height, ROUND), "r": round((box_w + box_h) / 4 / height, ROUND), "aspect": round(width / height, ROUND)}


def inside(entry: dict) -> bool:
    """Args:
        entry: a disc() result.

    Returns:
        Whether the whole disc lies inside the picture.
    """
    across = entry["r"] / entry["aspect"]
    return entry["r"] > 0 and across <= entry["x"] <= 1 - across and entry["r"] <= entry["y"] <= 1 - entry["r"]


def build(folder: Path = FOLDER, table: Path = TABLE) -> dict:
    """Args:
        folder: the pose folder.
        table: the pose table to update.

    Returns:
        The table written: its discs measured from every figure picture of
        the folder, one per picture with a face disc, and its version the
        folder's pose_version().
    """
    data = json.loads(table.read_text(encoding="utf-8"))
    discs = {}
    for name in sorted(harbour.pose_names(data)):
        if name.startswith(f"{harbour.FX}-"):
            continue
        listing = subprocess.run(mask_command(folder / f"{name}.{data['format']}"), capture_output=True, text=True, check=True).stdout
        found = disc(listing)
        if found and inside(found):
            discs[name] = found
    data = {**data, "discs": discs, "version": harbour.pose_version(folder)}
    table.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return data


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Measure the blank face disc of every Harbour island pose picture into poses.json (346); needs ImageMagick 7.")
    parser.parse_args(argv)
    data = build()
    print(f"poses: {len(data['discs'])} face discs, version {data['version']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
