from pathlib import Path

import pytest

from tests.plugin.cli.blueprint.links.support import commit, git

WORKFLOW = ".github/workflows/blueprint-records.yml"


@pytest.fixture
def hosted(repo, cli) -> Path:
    # On GitHub, with trunk as its default branch, and pinned.
    git(repo, "init", "-q")
    commit(repo, "first")
    git(repo, "remote", "add", "origin", "git@github.com:acme/billing.git")
    git(repo, "update-ref", "refs/remotes/origin/trunk", "HEAD")
    git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/trunk")
    cli("repo", "setup")
    return repo


def setup(cli) -> dict:
    code, reply = cli("ci", "setup")
    assert code == 0, reply
    return {field: value for field, value in reply.items() if field not in {"status", "next"}}


def test_setup_writes_one_workflow_for_every_pull_request_and_each_commit_to_the_default_branch(hosted, cli):
    before = git(hosted, "status", "--short", "--untracked-files=all").splitlines()
    assert setup(cli) == {"file": str(hosted / WORKFLOW), "written": True, "own": False}
    text = (hosted / WORKFLOW).read_text()
    assert text.startswith("# Blueprint wrote this file")
    assert "\non:\n  pull_request:\n  push:\n    branches: ['trunk']\n  merge_group:" in text
    assert "@branch@" not in text
    after = git(hosted, "status", "--short", "--untracked-files=all").splitlines()
    assert set(after) - set(before) == {f"?? {WORKFLOW}"}


def test_setup_from_a_folder_inside_the_repository_writes_where_github_looks(hosted, cli, monkeypatch):
    (hosted / "docs").mkdir()
    monkeypatch.chdir(hosted / "docs")
    assert setup(cli)["file"] == str(hosted / WORKFLOW)
    assert (hosted / WORKFLOW).is_file()


def test_a_repeated_setup_writes_nothing_and_a_changed_workflow_is_put_back(hosted, cli):
    setup(cli)
    path = hosted / WORKFLOW
    text = path.read_text()
    before = path.stat().st_mtime_ns
    assert setup(cli)["written"] is False
    assert path.stat().st_mtime_ns == before
    path.write_text(text + "# more\n")
    assert setup(cli)["written"] is True
    assert path.read_text() == text


def test_a_workflow_without_the_mark_is_the_repositorys_own_and_kept(hosted, cli):
    path = hosted / WORKFLOW
    path.parent.mkdir(parents=True)
    path.write_text("name: Ours\n")
    assert setup(cli) == {"file": str(path), "written": False, "own": True}
    assert path.read_text() == "name: Ours\n"


@pytest.mark.parametrize(
    ("change", "hint"),
    [
        (["remote", "set-url", "origin", "https://gitlab.com/acme/billing"], "Push the repository to GitHub first"),
        (["symbolic-ref", "--delete", "refs/remotes/origin/HEAD"], "git remote set-head origin --auto"),
    ],
)
def test_a_repository_whose_place_on_github_is_not_known_is_refused(hosted, cli, change, hint):
    git(hosted, *change)
    code, reply = cli("ci", "setup")
    assert (code, reply["error"]) == (1, "not_allowed_now")
    assert hint in reply["hint"]
    assert not (hosted / WORKFLOW).exists()


def test_a_repository_that_pins_no_release_is_refused(hosted, cli):
    (hosted / ".workbench.toml").unlink()
    code, reply = cli("ci", "setup")
    assert (code, reply["error"]) == (1, "not_allowed_now")
    assert "blueprint repo setup" in reply["hint"]
    assert not (hosted / WORKFLOW).exists()


def test_setup_refuses_an_extra_argument(hosted, cli):
    code, reply = cli("ci", "setup", "now")
    assert (code, reply["error"]) == (1, "invalid_input")
    assert not (hosted / WORKFLOW).exists()
