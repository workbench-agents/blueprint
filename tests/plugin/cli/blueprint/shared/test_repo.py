import subprocess

import pytest

from blueprint.shared.reply import ErrorCode, RefusalError
from blueprint.shared.repo import discard, uncommitted
from tests.plugin.cli.blueprint.support import AUTH, commit_all, record_file


def test_the_repository_is_found_from_a_folder_inside_it(repo, cli, monkeypatch):
    inside = repo / "src" / "deep"
    inside.mkdir(parents=True)
    monkeypatch.chdir(inside)
    code, _ = cli("tree", "init", stdin=AUTH)
    assert code == 0
    assert record_file(repo).is_file()


def test_the_nearest_repository_is_the_one_also_when_its_git_is_a_file(repo, cli, monkeypatch):
    # A submodule or a worktree: a repository inside another, whose .git is a file.
    inner = repo / "inner"
    inner.mkdir()
    (inner / ".git").write_text("gitdir: elsewhere")
    monkeypatch.chdir(inner)
    code, _ = cli("tree", "init", stdin=AUTH)
    assert code == 0
    assert record_file(inner).is_file()
    assert not (repo / "blueprint").exists()


@pytest.mark.parametrize("argv", [["tree", "init"], ["record", "show", "auth"]])
def test_outside_a_git_repository_is_an_environment_error(tmp_path, monkeypatch, cli, argv):
    monkeypatch.chdir(tmp_path)
    code, reply = cli(*argv, stdin=AUTH)
    assert code == 1
    assert reply["error"] == "environment"
    assert not (tmp_path / "blueprint").exists()


def test_a_file_state_blueprint_cannot_use_is_not_reported_as_a_bug(repo, cli):
    (repo / "blueprint").write_text("a file where the records folder goes")
    code, reply = cli("tree", "init", stdin=AUTH)
    assert code == 1
    assert reply["error"] == "environment"
    assert str(repo / "blueprint") in reply["message"]


def test_a_created_record_file_can_be_read_like_any_other_file(repo, cli):
    cli("tree", "init", stdin=AUTH)
    plain = repo / "plain"
    plain.write_text("")
    assert record_file(repo).stat().st_mode == plain.stat().st_mode
    assert [path.name for path in record_file(repo).parent.iterdir()] == ["record.json"]


def test_a_current_folder_that_was_deleted_is_an_environment_error(tmp_path, monkeypatch, cli):
    gone = tmp_path / "gone"
    gone.mkdir()
    monkeypatch.chdir(gone)
    gone.rmdir()
    code, reply = cli("record", "show", "auth")
    assert code == 1
    assert reply["error"] == "environment"


def test_a_delete_that_fails_says_how_the_files_already_gone_come_back(repo):
    folder = repo / "blueprint" / "auth"
    folder.mkdir(parents=True)
    (folder / "D001.json").write_text("{}")
    commit_all(repo)
    with pytest.raises(RefusalError, match="stopped halfway") as refused:
        discard([folder / "D001.json", folder / "D002.json"])
    assert not (folder / "D001.json").exists()
    assert refused.value.code is ErrorCode.ENVIRONMENT
    command = refused.value.hint.partition("`")[2].partition("`")[0]
    assert command.startswith("git restore ")
    subprocess.run(["git", "restore", str(folder / "D001.json")], cwd=repo, check=True)
    assert (folder / "D001.json").is_file()


def test_a_staged_rename_counts_once_by_its_new_path(repo):
    folder = repo / "blueprint" / "auth"
    folder.mkdir(parents=True)
    (folder / "D001.json").write_text("{}")
    commit_all(repo)
    subprocess.run(["git", "mv", "D001.json", "D002.json"], cwd=folder, check=True)
    assert uncommitted(repo, [folder]) == ["blueprint/auth/D002.json"]
