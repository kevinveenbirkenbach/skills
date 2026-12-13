"""Args:
    Imported by client/connections.py, the one host client that touches the
    Secret Service (requirement 227).

Returns:
    act_cycle() takes, with a request signed by the paired host key, what
    the hub queued for principals (/api/principals/jobs): first it clears the
    Secret Service item of every signed credential revocation and keeps
    every signed grant revocation in its own GrantLedger, then it checks each
    action against an unexpired, unrevoked grant a pinned passkey signed,
    looks the principal's own token up in the Secret Service under
    principal_items.credential_attributes() and calls Matrix, OpenProject,
    GitHub or Gitea with it; last it reports the outcome of every clear,
    revocation and action and the stored credentials to the hub
    (/api/principals/report, signed), which hands a clear or revocation out
    again until it is reported. A token never reaches the hub, a report, a
    log line or an error.
"""

from __future__ import annotations

import json
import subprocess
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import hostkey
import hub_api
import openproject
import passkey
import principal_items
import signing
import verifier

SECRET_SECONDS = 15
DETAIL_LIMIT = 300
GRANT_SLACK = 3600
GITEA_API = "/api/v1"
MATRIX_API = "/_matrix/client/v3"
PRINCIPAL_JOBS = "/api/principals/jobs"
PRINCIPAL_REPORT = "/api/principals/report"
LEDGER_FILE = "principal-grants.json"
LEDGER_KEYS = ("grants", "stored")

Send = Callable[[str, str, dict, bytes | None], tuple[int, bytes]]


class Refused(Exception):
    pass


class Failed(Exception):
    pass


def signed_once(proof: object, item: dict, trust: verifier.Trust) -> None:
    """Raises:
        signing.Refused unless a pinned key signed an approval that lists
        item. The approval's own expiry is not checked, since a grant is used
        for many actions: the grant item carries its expiry, and the
        GrantLedger refuses a revoked or superseded grant.
    """
    if not isinstance(proof, dict) or set(proof) != {"payload", "assertion"} or not isinstance(proof["payload"], dict):
        raise signing.Refused("no signature")
    listed = proof["payload"].get("items")
    if not isinstance(listed, list) or signing.item_hash(item) not in listed:
        raise signing.Refused("the signature does not list this grant")
    passkey.verify_assertion(proof["assertion"], proof["payload"], verifier.pinned(trust.approvers), trust.origin)


def job_of(job: object) -> str:
    return job["id"] if isinstance(job, dict) and isinstance(job.get("id"), str) else ""


def grant_key(item: dict) -> str:
    return "|".join((item["principal"], item["service"], item["target"]))


def credential_key(item: dict) -> str:
    return "|".join((item["principal"], item["service"], item["url"]))


@dataclass
class GrantLedger:
    """Args:
        path: the host client's own list, outside the hub's reach:
            {"grants": {principal|service|target: {"signed", "grant"}},
            "stored": {principal|service|url: signed}}. signed is the expires
            of an approval, which orders approvals by when the passkey signed
            them; "grant" is the hash of the newest grant seen, "" once a
            revocation is the newest. A grant signed before the newest grant
            or revocation of its target is refused, so the hub cannot replay
            an older or revoked grant proof, whatever end it names; a clear
            signed before the newest store of its credential clears nothing.
    """

    path: Path

    def read(self) -> dict:
        """Returns:
            The list, empty while the file does not exist; OSError for a
            file that cannot be read or is no such list, so a broken ledger
            refuses every grant instead of forgetting its revocations.
        """
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {name: {} for name in LEDGER_KEYS}
        try:
            raw = json.loads(text)
        except (ValueError, RecursionError):
            raise OSError(f"the grant ledger {self.path} is no JSON") from None
        if not isinstance(raw, dict) or not all(isinstance(raw.get(name, {}), dict) for name in LEDGER_KEYS):
            raise OSError(f"the grant ledger {self.path} is malformed")
        return {name: dict(raw.get(name, {})) for name in LEDGER_KEYS}

    def write(self, state: dict) -> None:
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        openproject.replace(self.path, json.dumps(state), 0o600)

    def mark(self, state: dict, key: str) -> dict | None:
        """Returns:
            The newest grant or revocation of key, None for none; OSError for
            a malformed one.
        """
        found = state["grants"].get(key)
        if found is not None and not (isinstance(found, dict) and principal_items.whole(found.get("signed")) and isinstance(found.get("grant"), str)):
            raise OSError(f"the grant ledger {self.path} is malformed")
        return found

    def stored(self, item: dict, proof: dict) -> None:
        """Args:
            item: a principal's credential item whose token this client just
                stored.
            proof: its checked approval; its expires orders it against
                clears of the same credential.
        """
        state = self.read()
        key = credential_key(item)
        signed = proof["payload"]["expires"]
        state["stored"][key] = max(signed, state["stored"].get(key, signed))
        self.write(state)

    def superseded(self, item: dict, signed: int) -> bool:
        """Returns:
            Whether a credential of item's principal, service and url was
            stored under an approval newer than signed.
        """
        newest = self.read()["stored"].get(credential_key(item))
        return isinstance(newest, int) and newest > signed

    def revoke(self, job: object, trust: verifier.Trust) -> dict:
        """Returns:
            {id, outcome, detail} for the hub: done once job held a grant
            revocation a pinned key signed, which refuses from then on every
            grant of its target signed before it; refused for any other;
            failed while the list cannot be written, so the hub hands it out
            again.
        """
        job_id = job_of(job)
        item = job.get("item") if isinstance(job, dict) else None
        if principal_items.grant_problem(item) or item["action"] != "revoke":
            return {"id": job_id, "outcome": "refused", "detail": "refused: the job is no grant revocation"}
        try:
            signed_once(job.get("proof"), item, trust)
            signed = job["proof"]["payload"]["expires"]
        except (signing.Refused, OSError, ValueError, KeyError, TypeError) as error:
            return {"id": job_id, "outcome": "refused", "detail": f"refused: no valid operator signature for this revocation: {error}"[:DETAIL_LIMIT]}
        if not principal_items.whole(signed):
            return {"id": job_id, "outcome": "refused", "detail": "refused: the revocation's approval names no valid time"}
        try:
            state = self.read()
            mark = self.mark(state, grant_key(item))
            if mark is None or signed >= mark["signed"]:
                state["grants"][grant_key(item)] = {"signed": signed, "grant": ""}
                self.write(state)
        except OSError as error:
            return {"id": job_id, "outcome": "failed", "detail": f"OSError: {error}"[:DETAIL_LIMIT]}
        return {"id": job_id, "outcome": "done", "detail": "kept in the grant ledger"}

    def refusal(self, item: dict, signed: object, now: float) -> str | None:
        """Args:
            signed: the expires of the grant's approval.

        Returns:
            Why the signed grant item no longer holds, or None: expired,
            signed before the newest revocation or grant of its target, or
            a different grant signed at the same time; a newer one becomes
            the newest.
        """
        if item["expires"] <= now:
            return "the grant expired; the operator renews it with the passkey"
        if item["expires"] > now + principal_items.GRANT_SECONDS + GRANT_SLACK:
            return "the grant runs longer than any grant may"
        if not principal_items.whole(signed):
            return "the grant's approval names no valid time"
        state = self.read()
        key, digest = grant_key(item), signing.item_hash(item)
        mark = self.mark(state, key)
        if mark is not None and (signed < mark["signed"] or (signed == mark["signed"] and mark["grant"] != digest)):
            return "a newer grant of this target replaced this one" if mark["grant"] else "the grant was revoked"
        if mark is None or signed > mark["signed"]:
            state["grants"][key] = {"signed": signed, "grant": digest}
            self.write(state)
        return None


def act_refusal(job: object, trust: verifier.Trust, ledger: GrantLedger, now: float) -> str | None:
    """Returns:
        Why the host client must not act on job, or None: the action must be
        well formed, its grant a grant item for exactly its principal,
        service and target that a pinned key signed and the ledger still
        holds, and its url a base of its service.
    """
    if not isinstance(job, dict):
        return "refused: the job is no object"
    act = job.get("act")
    problem = principal_items.act_problem(act)
    if problem:
        return f"refused: {problem}"
    grant = job.get("grant") if isinstance(job.get("grant"), dict) else {}
    item = grant.get("item")
    problem = principal_items.grant_problem(item)
    if problem:
        return f"refused: {problem}"
    if item["action"] != "grant" or any(item[key] != act[key] for key in ("principal", "service", "target")):
        return "refused: the grant names another principal, service or target"
    problem = principal_items.url_problem(act["service"], job.get("url"))
    if problem:
        return f"refused: {problem}"
    try:
        signed_once(grant.get("proof"), item, trust)
    except (signing.Refused, OSError, ValueError, KeyError, TypeError) as error:
        return f"refused: no valid operator signature for this grant: {error}"
    try:
        problem = ledger.refusal(item, grant["proof"]["payload"]["expires"], now)
    except OSError as error:
        return f"refused: {error}"
    return f"refused: {problem}" if problem else None


def answer_of(data: bytes) -> dict:
    try:
        found = json.loads(data)
    except (ValueError, RecursionError):
        return {}
    return found if isinstance(found, dict) else {}


def posted(send: Send, method: str, url: str, headers: dict, body: dict, wanted: tuple[int, ...]) -> dict:
    """Returns:
        The service's JSON answer; Failed naming only the method, the path
        and the HTTP status otherwise, never a header.
    """
    status, data = send(method, url, {**headers, "Content-Type": "application/json", "Accept": "application/json"}, json.dumps(body).encode("utf-8"))
    if status not in wanted:
        raise Failed(f"{method} {urllib.parse.urlsplit(url).path}: HTTP {status}")
    return answer_of(data)


def matrix_send(act: dict, url: str, token: str, txn: str, send: Send) -> str:
    room = urllib.parse.quote(act["target"], safe="")
    answer = posted(send, "PUT", f"{url}{MATRIX_API}/rooms/{room}/send/m.room.message/{txn}", {"Authorization": f"Bearer {token}"}, {"msgtype": "m.text", "body": act["text"]}, (200,))
    event = answer.get("event_id")
    return f"sent to {act['target']}" + (f" as {event}" if isinstance(event, str) and len(event) <= 255 else "")


def openproject_act(act: dict, url: str, token: str, send: Send) -> str:
    """Returns:
        What the comment or status change did; Refused when the work package
        lies outside the granted project, so a grant for one project never
        reaches a work package of another.
    """
    client = openproject.Client(url, token, send)
    package = client.get(f"/work_packages/{act['number']}")
    project = package.get("_links", {}).get("project", {}).get("href") if isinstance(package.get("_links"), dict) else None
    if project != f"{openproject.API}/projects/{act['target']}":
        raise Refused(f"work package {act['number']} lies outside the granted project {act['target']}")
    if act["action"] == "comment":
        client.request("POST", f"/work_packages/{act['number']}/activities", body={"comment": {"raw": act["text"]}})
        return f"commented on work package {act['number']}"
    client.request("PATCH", f"/work_packages/{act['number']}", body={"lockVersion": package.get("lockVersion"), "_links": {"status": {"href": f"{openproject.API}/statuses/{act['status']}"}}})
    return f"work package {act['number']} moved to status {act['status']}"


def forge_act(act: dict, url: str, token: str, send: Send) -> str:
    github = act["service"] == "github"
    base = principal_items.GITHUB_API if github else f"{url}{GITEA_API}"
    headers = {"Authorization": f"Bearer {token}", "User-Agent": "kvb-orchestrator"} if github else {"Authorization": f"token {token}"}
    if act["action"] == "comment":
        posted(send, "POST", f"{base}/repos/{act['target']}/issues/{act['number']}/comments", headers, {"body": act["text"]}, (200, 201))
        return f"commented on {act['target']}#{act['number']}"
    answer = posted(send, "POST", f"{base}/repos/{act['target']}/issues", headers, {"title": act["title"], "body": act["text"]}, (200, 201))
    number = answer.get("number")
    return f"opened {act['target']}#{number}" if isinstance(number, int) else f"opened an issue in {act['target']}"


def perform(job: dict, token: str, send: Send) -> str:
    act, url = job["act"], job["url"]
    if act["service"] == "matrix":
        return matrix_send(act, url, token, job["id"], send)
    if act["service"] == "openproject":
        return openproject_act(act, url, token, send)
    return forge_act(act, url, token, send)


def token_of(secret_tool: str, principal: str, service: str, url: str) -> str:
    """Returns:
        The principal's own token for service at url, "" when none is
        stored; no other principal's attributes are ever asked for.
    """
    return openproject.looked_up([secret_tool, "lookup", *principal_items.credential_attributes(principal, service, url)])


def act_outcome(job: object, trust: verifier.Trust, ledger: GrantLedger, secret_tool: str, send: Send, now: float) -> dict:
    """Returns:
        {id, outcome, detail}: refused before any call leaves the host when
        act_refusal() names a reason or no token is stored, done or failed
        after the call.
    """
    job_id = job_of(job)
    problem = act_refusal(job, trust, ledger, now)
    if problem:
        return {"id": job_id, "outcome": "refused", "detail": problem[:DETAIL_LIMIT]}
    act = job["act"]
    token = token_of(secret_tool, act["principal"], act["service"], job["url"])
    if not token:
        return {"id": job_id, "outcome": "refused", "detail": "refused: no credential of this principal in the Secret Service"}
    try:
        return {"id": job_id, "outcome": "done", "detail": perform(job, token, send)[:DETAIL_LIMIT]}
    except Refused as error:
        return {"id": job_id, "outcome": "refused", "detail": f"refused: {error}"[:DETAIL_LIMIT]}
    except (Failed, openproject.ApiError, OSError, ValueError) as error:
        return {"id": job_id, "outcome": "failed", "detail": f"{type(error).__name__}: {error}"[:DETAIL_LIMIT]}


def ledger_of(trust: verifier.Trust) -> GrantLedger:
    return GrantLedger(trust.replay.with_name(LEDGER_FILE))


def cleared(job: object, trust: verifier.Trust, secret_tool: str, now: float) -> dict:
    """Returns:
        {id, outcome, detail} for the hub: done once a revocation a pinned
        key signed cleared its Secret Service item, however late it arrived;
        refused for one no pinned key signed, and for one signed before the
        newest store of that credential, so a replayed old clear never
        removes a newer token; failed while the item or the ledger cannot
        be reached, so the hub hands it out again.
    """
    job_id = job_of(job)
    item = job.get("item") if isinstance(job, dict) else None
    if principal_items.revoke_problem(item):
        return {"id": job_id, "outcome": "refused", "detail": "refused: the job is no credential revocation"}
    try:
        signed_once(job.get("proof"), item, trust)
        signed = job["proof"]["payload"]["expires"]
    except (signing.Refused, OSError, ValueError, KeyError, TypeError) as error:
        return {"id": job_id, "outcome": "refused", "detail": f"refused: no valid operator signature for this revocation: {error}"[:DETAIL_LIMIT]}
    if not principal_items.whole(signed) or signed > now + verifier.MAX_LIFETIME:
        return {"id": job_id, "outcome": "refused", "detail": "refused: the revocation's approval names no valid time"}
    try:
        if ledger_of(trust).superseded(item, signed):
            return {"id": job_id, "outcome": "refused", "detail": "refused: a credential stored after this revocation was signed replaced it; nothing was cleared"}
        done = subprocess.run([secret_tool, "clear", *principal_items.credential_attributes(item["principal"], item["service"], item["url"])], capture_output=True, text=True, timeout=SECRET_SECONDS, check=False)
        left = done.returncode != 0 and token_of(secret_tool, item["principal"], item["service"], item["url"])
    except (OSError, subprocess.SubprocessError) as error:
        return {"id": job_id, "outcome": "failed", "detail": f"{type(error).__name__}: {error}"[:DETAIL_LIMIT]}
    if left:
        return {"id": job_id, "outcome": "failed", "detail": f"secret-tool clear failed with {done.returncode}"}
    return {"id": job_id, "outcome": "done", "detail": "cleared from the Secret Service"}


def listed(jobs: dict, name: str) -> list:
    return jobs.get(name) if isinstance(jobs.get(name), list) else []


def act_cycle(base: str, key: hostkey.HostKey, trust: verifier.Trust, secret_tool: str, send: Send, credentials: list[dict], now: float) -> dict:
    """Args:
        base: the hub's base url.
        key: this host client's paired key pair; it signs each request.
        trust: the pinned keys, this client's replay store and the origin;
            the GrantLedger lies beside the replay store (ledger_of()).
        secret_tool: the secret-tool executable.
        send: the HTTP call of the services.
        credentials: what this cycle stored for principals:
            [{principal, service, url, stored, reason}].
        now: the current time in epoch seconds.

    Returns:
        The report sent to the hub: {acts, credentials, clears,
        revocations}. Signed credential clears and grant revocations run
        before any action, so an action queued before a revocation finds its
        grant or token gone; the hub hands each clear and revocation out
        again until it is reported done or refused.
    """
    jobs = hub_api.call(hostkey.signed_request(base, key, "GET", PRINCIPAL_JOBS, None, now), hub_api.SLACK)
    ledger = ledger_of(trust)
    clears = [cleared(job, trust, secret_tool, now) for job in listed(jobs, "clears")]
    revocations = [ledger.revoke(job, trust) for job in listed(jobs, "revocations")]
    acts = [act_outcome(job, trust, ledger, secret_tool, send, now) for job in listed(jobs, "acts")]
    report = {"acts": acts, "credentials": credentials, "clears": clears, "revocations": revocations}
    hub_api.call(hostkey.signed_request(base, key, "POST", PRINCIPAL_REPORT, report, now), hub_api.SLACK)
    return report
