import contextlib
import io
import json
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch

from blueprint.cli.main import main
from tests.plugin.cli.blueprint.support import AUTH, UNIT

GIT = ["git", "-c", "user.name=T", "-c", "user.email=t@example.com"]
LOGIN = "import os\n\n\ndef login(user):\n    return check(user)\n\n\ndef check(user):\n    return True\n"
TEST = "def test_login():\n    assert login('ann')\n"
LINK = {
    "anchors": [{"file": "src/login.py", "start": 4, "end": 5, "name": "login"}],
    "proofs": [{"file": "tests/test_login.py", "start": 1, "end": 2}],
}


def git(repo: Path, *args: str) -> str:
    return subprocess.run([*GIT, *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def commit(repo: Path, message: str) -> str:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--allow-empty", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def linked_repo(repo: Path, cli) -> Path:
    # auth with D001 linked to login and its test, D002 planned, and R001; all committed. A copy of the one conftest.py
    # has built, so a test may change it.
    shutil.copytree(cli.linked, repo, dirs_exist_ok=True)
    return repo


def build_linked_repo(repo: Path) -> None:
    git(repo, "init", "-q")
    answered("tree", "init", stdin=AUTH)
    answered("unit", "create", "auth", "--kind", "D", stdin=UNIT)
    answered("unit", "create", "auth", "--kind", "D", stdin=UNIT | {"title": "Hash them"})
    answered("unit", "create", "auth", "--kind", "R", stdin=UNIT | {"title": "Plain text"})
    (repo / "src").mkdir()
    (repo / "src" / "login.py").write_text(LOGIN)
    (repo / "tests").mkdir()
    (repo / "tests" / "test_login.py").write_text(TEST)
    commit(repo, "code")
    answered("unit", "link", "auth", "--unit", "D001", stdin=LINK)
    commit(repo, "link")


def answered(*argv: str, stdin: object) -> None:
    # What the fixture cli does, for a fixture that outlives a test.
    with patch("sys.stdin", io.StringIO(json.dumps(stdin))), contextlib.redirect_stdout(io.StringIO()) as out:
        assert main(list(argv)) == 0, out.getvalue()


def edit(repo: Path, path: str, old: str, new: str) -> None:
    file = repo / path
    file.write_text(file.read_text().replace(old, new, 1))
