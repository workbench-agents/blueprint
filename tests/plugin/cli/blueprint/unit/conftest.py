import contextlib
import shutil
from pathlib import Path

import pytest

from tests.plugin.cli.blueprint.links.support import answered
from tests.plugin.cli.blueprint.support import (
    AUTH,
    UNIT,
    commit_all,
    edit_record,
)
from tests.plugin.cli.blueprint.unit.support import LOGIN, TEST, titled


@pytest.fixture(scope="session")
def three_template(tmp_path_factory) -> Path:
    # Built once, before any test has patched something. A test gets a copy.
    repo = tmp_path_factory.mktemp("three")
    (repo / ".git").mkdir()
    with contextlib.chdir(repo):
        answered("tree", "init", stdin=AUTH)
        answered("unit", "create", "auth", "--kind", "D", stdin=UNIT)
        answered("unit", "create", "auth", "--kind", "D", stdin=titled("Hash them", of="D001"))
        answered("unit", "create", "auth", "--kind", "R", stdin=titled("Plain text", of="D001"))
    commit_all(repo)
    return repo


@pytest.fixture
def three(three_template, repo) -> Path:
    # auth (a code record at the top) with D001, D002 belonging to D001, and R001 rejected for D001; committed.
    shutil.copytree(three_template, repo, dirs_exist_ok=True)
    return repo / "blueprint" / "auth"


@pytest.fixture
def billing(three, repo, cli) -> Path:
    # billing, a component beneath auth, whose D001 is one a link may name.
    edit_record(repo, types=["system", "code"])
    cli("record", "create", "--under", "auth", stdin=AUTH | {"name": "Billing", "short_name": "billing"})
    cli("unit", "create", "billing", "--kind", "D", stdin=titled("Bill"))
    return repo / "blueprint" / "auth" / "billing"


@pytest.fixture
def code(three, repo) -> Path:
    # The code and the test three's units are linked to, committed with them.
    (repo / "src").mkdir()
    (repo / "src" / "login.py").write_text(LOGIN)
    (repo / "tests").mkdir()
    (repo / "tests" / "test_login.py").write_text(TEST)
    commit_all(repo)
    return repo
