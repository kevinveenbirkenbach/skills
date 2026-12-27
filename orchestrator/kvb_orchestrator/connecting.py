from __future__ import annotations

import shlex

from .errors import ToolError
from .fields import decode, expect
from .openproject import sources
from .register import OPERATOR
from .skill_scripts import OPERATOR_SCRIPT

CONNECT_SCRIPT = "~/.local/share/kvb-orchestrator/client/connect.py"
CONNECT_ADDER = "Operator"
KINDS = {
    "accounts": ("connect-accounts", None, "Link this computer to the hub and connect your services, one after the other: the step shows a code to type into the hub, then opens the set up of Matrix, OpenProject and GitHub; every secret goes into the Secret Service of this computer only."),
    "openproject": ("connect-openproject", "--url", "Connect the hub to OpenProject: writes the host file and asks for the API token in your terminal; the token never reaches the hub."),
    "matrix": ("connect-matrix", "--homeserver", "Connect the hub to Matrix: writes the homeserver file and asks for the access token in your terminal; the token never reaches the hub."),
    "hooks": ("restore-agent-hooks", None, "Restore the agent hooks: make install and make orchestrator-hook in your skills checkout write the PermissionRequest hook back into ~/.claude/settings.json; restart the Claude sessions after."),
    "mode-guarded": ("agent-mode-guarded", None, "Set every agent up as guarded: make mode-setup MODE=guarded in your skills checkout runs kvb-mode setup guarded, each skill's configure step, then make mode-check; restart the Claude sessions after."),
    "mode-free": ("agent-mode-free", None, "Set every agent up as free: make mode-setup MODE=free in your skills checkout runs kvb-mode setup free, each skill's configure step, then make mode-check; restart the Claude sessions after."),
}


def connect_command(kind: str, url: str) -> str:
    """Args:
        kind: a KINDS key.
        url: the https base the row passes on; ignored for the kinds
            without a flag.

    Returns:
        The row's command: connect.py with kind and the url, the terminal as
        stdin so secret-tool and make can prompt; ToolError for an unknown
        kind or a url sources.URL refuses.
    """
    if not isinstance(kind, str) or kind not in KINDS:
        raise ToolError(f"kind must be one of {', '.join(KINDS)}")
    flag = KINDS[kind][1]
    if flag is None:
        return f"python3 {CONNECT_SCRIPT} {kind} </dev/tty"
    if not isinstance(url, str) or not sources.URL.fullmatch(url):
        raise ToolError("url must be an https base like https://example.org without user info, query or trailing slash")
    return f"python3 {CONNECT_SCRIPT} {kind} {flag} {shlex.quote(url)} </dev/tty"


class Connecting:
    def connect_row(self, body: bytes) -> dict:
        """Args:
            body: {"kind": a KINDS key, "url": str}, url empty for the kinds
                without a flag.

        Returns:
            The queued operator row, marked --cli: the hub greys it as a
            CLI only card and only the operator's terminal runs it.
        """
        payload = decode(body)
        expect(payload, ("kind", "url"))
        command = connect_command(payload["kind"], payload["url"])
        row, _, reason = KINDS[payload["kind"]]
        done = self.scripts.run(OPERATOR_SCRIPT, ["add", row, "--dir", "/", "--command", command, "--reason", reason, "--check", "manual", "--session", CONNECT_ADDER, "--cli"])
        if done["code"] != 0:
            raise ToolError(f"operator.py add failed ({done['code']}): {done['stderr'].strip()[-500:]}")
        return {"task": f"{OPERATOR}{row}", "status": "queued"}
