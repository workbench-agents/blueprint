import json
from pathlib import Path

from tests.plugin.cli.blueprint.support import (
    UNIT,
    fingerprint,
    links_file,
    record_file,
    unit_file,
)


def counters(repo: Path) -> dict[str, int]:
    return json.loads(record_file(repo).read_text())["next_number"]


def titled(title: str, **fields: object) -> dict[str, object]:
    return UNIT | {"title": title} | fields


LOGIN = "def login(user):\n    return check(user)\n\n\n\ndef check(user):\n    return True\n"
TEST = "def test_login():\n    assert login('ann')\n"
ANCHORED = {"anchors": [{"file": "src/login.py", "start": 1, "end": 2, "name": "login"}]}


def linked(repo: Path, unit: str, short_name: str = "auth") -> dict:
    path = links_file(repo, unit, short_name)
    return json.loads(path.read_text()) if path.exists() else {}


def wording(repo: Path, unit: str, short_name: str = "auth") -> str:
    data = json.loads(unit_file(repo, unit, short_name).read_text())
    return fingerprint(f"{data['title']}\n{data['statement']}")
