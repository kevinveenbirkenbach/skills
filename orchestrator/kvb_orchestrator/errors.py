from __future__ import annotations

import contextlib
import sys
from types import TracebackType
from typing import ClassVar


class ToolError(Exception):
    pass


class Missing(Exception):
    pass


class Oversized(Exception):
    pass


class Unsigned(Exception):
    pass


class Conflict(Exception):
    def __init__(self, payload: dict) -> None:
        super().__init__("conflict")
        self.payload = payload


class RpcError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


class Unavailable(Exception):
    pass


class Held(Exception):
    def __init__(self, reason: str) -> None:
        """Args:
            reason: why the hub holds the request back, sent as {"reason"}.
        """
        super().__init__(reason)
        self.reason = reason


class EngineError(Exception):
    pass


class Lacking(contextlib.AbstractContextManager):
    """Args:
        lost: what the page lacks while the block fails.
        check: where the operator looks for the cause.

    Returns:
        A block whose Exception ends the block alone and goes to the log of
        the hub, again only after it changed.
    """

    told: ClassVar[dict[str, str]] = {}

    def __init__(self, lost: str, check: str) -> None:
        self.lost, self.check = lost, check

    def __exit__(self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None) -> bool:
        if not isinstance(error, Exception):
            return False
        fault = f"{type(error).__name__}: {error}"
        if self.told.get(self.lost) != fault:
            print(f"{self.lost}: {fault}; check {self.check}", file=sys.stderr, flush=True)
        self.told[self.lost] = fault
        return True
