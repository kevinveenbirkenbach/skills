from __future__ import annotations

import hashlib


def digest(*parts: str) -> str:
    return hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()


def file_key(lens: str, version: str, path: str, blob: str, context: str) -> str:
    """Args:
        context: the digest of the standards the lens judged against, ""
            for a lens that reads none.
    """
    return digest("file", lens, version, path, blob, context)


def diff_key(lens: str, version: str, patch: str, context: str) -> str:
    return digest("diff", lens, version, patch, context)


def finding_key(finding: dict, blob: str, flagged: str) -> str:
    """Args:
        finding: lens, rule and path of the finding.
        blob: the blob of its path after the change.
        flagged: the text of its flagged line, "" without a line.
    """
    return digest("finding", finding["lens"], str(finding.get("rule") or ""), finding["path"], blob, flagged)
