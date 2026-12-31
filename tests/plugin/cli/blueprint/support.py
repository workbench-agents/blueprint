import fcntl
import hashlib
import json
import os
import subprocess
from pathlib import Path

import pytest

from blueprint.cli.index import COMMANDS
from blueprint.cli.main import main
from blueprint.shared.command import Command

FAILURE_KEYS = {"status", "error", "message", "hint", "next"}


def not_json(constant: str) -> object:
    msg = f"a reply is strict JSON, and {constant} is not JSON"
    raise AssertionError(msg)


def parse_reply(out: str) -> dict:
    assert out.count("\n") == 1, "a reply is exactly one line"
    # Python's json reads NaN and Infinity, which jq and JSON.parse refuse.
    return json.loads(out, parse_constant=not_json)


def run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, dict]:
    code = main(list(argv))
    return code, parse_reply(capsys.readouterr().out)


def register(monkeypatch: pytest.MonkeyPatch, command: Command) -> None:
    monkeypatch.setitem(COMMANDS, (command.noun, command.verb), command)


def refused_as_damaged(answer: tuple[int, dict], *files: str) -> None:
    """The command stopped at the damaged files named, and says which command returns what they hold."""
    code, reply = answer
    assert (code, reply["status"], reply["error"]) == (1, "failed", "not_allowed_now"), reply
    assert set(reply) == FAILURE_KEYS
    assert f"cannot be used as written: {', '.join(files)}." in reply["message"]
    for file in files:
        short_name = Path(file.replace("/.links/", "/")).parent.name
        assert f"`blueprint record validate {short_name}`" in reply["hint"]


AUTH = {"name": "Sign-in", "short_name": "auth", "types": ["code"]}


SYSTEM = {"name": "Blueprint", "short_name": "blueprint", "types": ["system"]}


CLI = Path(__file__).parents[4] / "plugin" / "cli"


COUNTERS = {"D": 1, "C": 1, "R": 1}


def record_file(repo: Path, short_name: str = "auth") -> Path:
    return repo / "blueprint" / short_name / "record.json"


def counter_file(repo: Path, kind: str, short_name: str = "auth") -> Path:
    return repo / "blueprint" / short_name / f"next-{kind}.json"


def edit_record(
    repo: Path, record: str = "auth", /, *, next_number: dict[str, int] | None = None, **changes: object
) -> None:
    # next_number is the next free number of each kind it names, each in a file of its own.
    for kind, number in (next_number or {}).items():
        counter_file(repo, kind, record).write_text(json.dumps({"next_number": number}))
    if changes:
        path = record_file(repo, record)
        path.write_text(json.dumps(json.loads(path.read_text()) | changes))


UNIT = {"title": "Use passwords", "statement": "Users sign in with a password.", "why": "Nothing else is needed yet."}


def unit_file(repo: Path, unit: str, short_name: str = "auth") -> Path:
    return repo / "blueprint" / short_name / f"{unit}.json"


def links_file(repo: Path, unit: str, short_name: str = "auth") -> Path:
    return repo / "blueprint" / short_name / ".links" / f"{unit}.links.json"


def fingerprint(text: str) -> str:
    # That of a unit's wording.
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def code_fingerprint(text: str) -> str:
    # That of a place: a mark of its first line, then the whole.
    first = "".join(text.partition("\n")[:2])
    return f"{fingerprint(first)[:4]}-{fingerprint(text)}"


# What the links file of a unit linked to one line of code holds.
LINKED_LINKS = {
    "state": "implemented",
    "wording": "0" * 16,
    "anchors": [{"file": "a.py", "lines": 1, "fingerprint": "0000-" + "0" * 16}],
    "proofs": [],
    "references": {},
}


def write_links(repo: Path, unit: str, text: str, short_name: str = "auth") -> None:
    path = links_file(repo, unit, short_name)
    path.parent.mkdir(exist_ok=True)
    path.write_text(text)


def add_unit(repo: Path, unit: str, **fields: object) -> dict[str, object]:
    written = {"id": f"{unit}", "title": f"unit {unit}", "statement": "A statement.", "why": "A reason."} | fields
    unit_file(repo, unit).write_text(json.dumps(written))
    return written


def outline_file(repo: Path, short_name: str = "auth") -> Path:
    return repo / "blueprint" / short_name / "outline.json"


RETRIES = {"topic": "interface", "section": "retries", "description": "How a failed call is tried again."}
NO_DATA = {"topic": "data", "reason": "It stores nothing."}


def lock_is_held(folder: Path) -> bool:
    # flock belongs to an open file description, so a second open in this process meets a lock it holds itself.
    # It asks for a shared lock, which only an exclusive one keeps out: a shared one would let two writers in.
    handle = os.open(folder, os.O_RDONLY)
    try:
        fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    finally:
        os.close(handle)
    return False


def commit_all(repo: Path) -> None:
    # A real repository behind the bare .git folder of the repo fixture, holding every file as it is now.
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "--allow-empty", "-m", "records"]):
        subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *args], cwd=repo, check=True)
