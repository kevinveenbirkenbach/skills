from __future__ import annotations

from types import ModuleType

SIGNATURE_HEADER = ("Signature", "Kind", "Runs", "Median min", "p90 disk GB", "p95 RAM %", "Margin", "Need GB")
KIND_HEADER = ("Kind", "Runs", "p90 RAM share %", "Median CPU share %", "Slot limit", "Source")


def cell(value: float | None) -> str:
    return "-" if value is None else f"{value:.1f}"


def table(header: tuple[str, ...], rows: list[list[str]]) -> str:
    lines = [header, ["---"] * len(header), *rows]
    return "".join(f"| {' | '.join(line)} |\n" for line in lines)


def report(signatures: dict[tuple[str, str], dict], kinds: dict[str, dict], limits: dict[str, tuple[int, str]], history: ModuleType) -> str:
    """Render the learned values as two markdown tables.

    Args:
      signatures: the signature map of history.learn().
      kinds: the kind map of history.learn().
      limits: history.slot_limits() for every kind to list.
      history: the kvb-org-queue history module.

    Returns:
      A table per signature and kind, sorted by signature, a blank line, a
      table per kind.
    """
    commands = [
        [name, kind, str(s["runs"]), cell(s["minutes"]), cell(s["disk_gb"]),
         cell(s["ram_share"]), f"{s.get('margin', history.MARGIN[0]):.2f}", "-" if s["need_gb"] is None else str(s["need_gb"])]
        for (kind, name), s in sorted(signatures.items(), key=lambda item: item[0][::-1]) if kind != history.ANY_KIND
    ]
    per_kind = []
    for kind, (limit, source) in limits.items():
        runs, ram, cpu = 0, None, None
        if kind in kinds:
            runs, ram, cpu = (kinds[kind][key] for key in ("runs", "ram_share", "cpu_share"))
        per_kind.append([kind, str(runs), cell(ram), cell(cpu), str(limit), source])
    return table(SIGNATURE_HEADER, commands) + "\n" + table(KIND_HEADER, per_kind)
