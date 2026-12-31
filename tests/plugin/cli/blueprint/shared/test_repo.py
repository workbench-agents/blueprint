import shlex
import subprocess
from pathlib import Path

import pytest

from blueprint.shared.reply import ErrorCode, RefusalError
from blueprint.shared.repo import discard, uncommitted
from tests.plugin.cli.blueprint.support import AUTH, SYSTEM, commit_all, record_file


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


def test_a_delete_that_fails_says_how_the_files_already_gone_come_back(repo, monkeypatch):
    folder = repo / "the records" / "auth"
    folder.mkdir(parents=True)
    paths = [folder / f"{number}.json" for number in ("D001", "D002", "D003")]
    for path in paths:
        path.write_text("{}")
    commit_all(repo)
    unlink = Path.unlink

    def the_last_stays(path: Path) -> None:
        if path == paths[2]:
            raise PermissionError(1, "Operation not permitted", str(path))
        unlink(path)

    monkeypatch.setattr(Path, "unlink", the_last_stays)
    with pytest.raises(RefusalError, match="stopped halfway") as refused:
        discard(paths)
    assert [path.exists() for path in paths] == [False, False, True]
    assert refused.value.code is ErrorCode.ENVIRONMENT
    command = refused.value.hint.partition("`")[2].partition("`")[0]
    assert command.startswith("git restore ")
    subprocess.run(shlex.split(command), cwd=repo, check=True)
    assert all(path.is_file() for path in paths)


def test_a_staged_rename_counts_once_by_its_new_path(repo):
    folder = repo / "blueprint" / "auth"
    folder.mkdir(parents=True)
    (folder / "D001.json").write_text("{}")
    commit_all(repo)
    subprocess.run(["git", "mv", "D001.json", "D002.json"], cwd=folder, check=True)
    assert uncommitted(repo, [folder]) == ["blueprint/auth/D002.json"]


def test_a_rename_that_is_not_staged_counts_once_by_its_new_path(repo, cli):
    cli("tree", "init", stdin=SYSTEM)
    cli("record", "create", "--under", "blueprint", stdin=AUTH)
    folder = repo / "blueprint" / "blueprint" / "auth"
    (folder / "draft.md").write_text("mine")
    commit_all(repo)
    (folder / "draft.md").rename(folder / "notes.md")
    subprocess.run(["git", "add", "--intent-to-add", "notes.md"], cwd=folder, check=True)
    code, reply = cli("record", "remove", "auth")
    assert (code, reply["error"]) == (1, "not_allowed_now")
    assert reply["message"].endswith("has files git does not hold yet: blueprint/blueprint/auth/notes.md.")
