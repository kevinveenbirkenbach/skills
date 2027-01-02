from __future__ import annotations

from . import clientload
from .clientload import client_module, limits

CLIENT = clientload.CLIENT

scopes = client_module("rule_scopes", {})
segments = client_module("shell_segments", {"hub_limits": limits})
signing_env = client_module("signing_env", {})
glyphs = client_module("glyphs", {})
signing = client_module("signing", {"hub_limits": limits, "rule_scopes": scopes, "signing_env": signing_env, "glyphs": glyphs})
gh_calls = client_module("gh_calls", {})
matcher = client_module("rule_match", {"gh_calls": gh_calls, "hub_limits": limits, "signing": signing, "rule_scopes": scopes, "shell_segments": segments})
passkey = client_module("passkey", {"signing": signing})
verifier = client_module("verifier", {"signing": signing, "passkey": passkey, "rule_match": matcher, "shell_segments": segments})
pruning = client_module("pruning", {"signing": signing})
notes = client_module("notes", {"signing": signing})
matrix_shapes = client_module("matrix_jobs", {"signing": signing})
channelitems = client_module("channelitems", {"signing": signing, "notes": notes, "matrix_jobs": matrix_shapes})
agentlines = client_module("agentlines", {"signing": signing, "notes": notes})
suggester = client_module("rules", {"hub_limits": limits, "signing": signing, "shell_segments": segments, "rule_match": matcher})
opscripts = client_module("opscripts", {})
agentstart = client_module("agentstart", {})
imageparts = client_module("imageparts", {"hub_limits": limits})
rowneed = client_module("rowneed", {})


def ask_signed(ask: dict) -> dict:
    return signing.diff_ask_item(signing.ask_item(ask["id"], ask["tool"], ask["command"], ask["cwd"], ask["session"]), ask.get("diff_sha256", ""))


def review_signed(review: dict) -> dict:
    return signing.review_item(review["id"], review.get("repo", ""), review["worktree"], review["branch"], review["tree"], review.get("diff_sha256", ""))


def operator_signed(row: dict) -> dict:
    return rowneed.bound(signing.operator_item(row["task"], row["command"], row["directory"]), row)


def request_signed(request: dict) -> dict:
    return signing.rule_request_item(request["id"], request["kind"], request["tool"], request["pattern"], request["scope"], int(request["expires"]))


def message_signed(message: dict, answered: str) -> dict:
    """Args:
        message: a stored operator message.
        answered: the documents_sha256 of the decision whose pick message
            is, "" for none; it counts only for a message stored without
            documents.

    Returns:
        The item the operator's passkey signed for message: a choice item
        carries the documents digest of the decision it answers.
    """
    upload = message["upload"]
    item = signing.message_item(message["to"], message["class"], message["text"], "" if upload is None else upload["id"], message["voice"] or "", message["voice_sha256"])
    documents = message.get("documents", answered)
    return {**item, "documents": documents} if documents else item
