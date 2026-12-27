from __future__ import annotations

import hashlib
import json
from collections import defaultdict

CHOICES = ("multiple", "multiple_unique", "dropdown")
USER_SHARE = 0


class Refused(Exception):
    pass


def digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def below(form: dict) -> dict[str, dict]:
    """Returns:
        Per choice question the short text question directly after it, or an
        empty one.
    """
    questions = form["questions"]
    pairs = zip(questions, [*questions[1:], {}], strict=True)
    return {str(question["id"]): after if after.get("type") == "short" else {} for question, after in pairs if question["type"] in CHOICES}


def linked(form: dict, policy: dict) -> bool:
    """Returns:
        Whether the policy ties every text field below one of its choices to
        that choice.
    """
    rules = policy["questions"]
    return all(rules[key].get("text") == str(field["id"]) for key, field in below(form).items() if field and key in rules)


def checked(form: dict, policy: dict) -> None:
    """Raises:
        Refused: the form is another one, somebody besides the respondent can
            answer it, or the policy overlooks one of its text fields.
    """
    rules = policy["questions"]
    needed = set(rules) | {rule["text"] for rule in rules.values() if "text" in rule}
    shares = [(share["shareType"], share["shareWith"], share["permissions"]) for share in form["shares"]]
    access = form["access"]
    checks = {
        "another form": (form["id"], form["hash"]) == (policy["form"], policy["hash"]),
        "another owner": form["ownerId"] == policy["owner"],
        "open to all accounts": access["permitAllUsers"] is False and access["showToAllUsers"] is False,
        "anonymous answers": form["isAnonymous"] is False,
        "not exactly one submit-only share with the respondent": shares == [(USER_SHARE, policy["respondent"], ["submit"])],
        "a question of the policy is missing": needed <= {str(question["id"]) for question in form["questions"]},
        "a text field below a choice is not tied to it in the policy": linked(form, policy),
    }
    failed = [name for name, passed in checks.items() if not passed]
    if failed:
        raise Refused("; ".join(failed))


def answers(listed: dict, policy: dict) -> tuple[dict[int, list[str]], int]:
    """Args:
        listed: the data of GET forms/<id>/submissions, every page of it.

    Returns:
        Per question the texts of the respondent's newest submission that
        answers it, and the number of submissions of other accounts.

    Raises:
        Refused: submissions are missing or belong to another form.
    """
    submissions = listed["submissions"]
    if len({entry["id"] for entry in submissions}) != listed["filteredSubmissionsCount"]:
        raise Refused("the list of submissions is incomplete")
    if any(entry["formId"] != policy["form"] for entry in submissions):
        raise Refused("a submission of another form")
    own = [entry for entry in submissions if entry["userId"] == policy["respondent"]]
    newest: dict[int, list[str]] = {}
    for entry in sorted(own, key=lambda entry: (entry["timestamp"], entry["id"])):
        texts = defaultdict(list)
        for answer in entry["answers"]:
            if str(answer["text"]).strip():
                texts[answer["questionId"]].append(str(answer["text"]))
        newest.update(texts)
    return newest, len(submissions) - len(own)


def reading(form: dict, question: dict, texts: list[str], note: list[str]) -> dict:
    """Args:
        note: the texts of the field below the question.

    Returns:
        asked, the digest of the question and its options; picked, the ids of
        the chosen options; free, whether the respondent wrote a text of their
        own; fingerprint, the digest of all of it with that text.

    Raises:
        Refused: two options of the question read the same.
    """
    listed = question["options"] if question["type"] in CHOICES else []
    options = {option["text"]: option["id"] for option in listed}
    if len(options) != len(listed):
        raise Refused(f"question {question['id']} has two options with the same text")
    asked = digest([question["type"], question["text"], sorted([option["id"], option["text"]] for option in listed)])
    picked = sorted(options[text] for text in texts if text in options)
    free = sorted([*(text for text in texts if text not in options), *note])
    return {"asked": asked, "picked": picked, "free": bool(free), "fingerprint": digest([form["hash"], question["id"], asked, picked, free])}


def without_text(form: dict) -> list[int]:
    """Returns:
        The ids of the choice questions that are required or have no optional
        text field directly below.
    """
    fields = below(form)
    choices = [question for question in form["questions"] if question["type"] in CHOICES]
    return [question["id"] for question in choices if question["isRequired"] or fields[str(question["id"])].get("isRequired") is not False]
