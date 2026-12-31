import re
from pathlib import Path

from blueprint.repo import pin
from blueprint.shared import repo
from blueprint.shared.reply import ErrorCode, RefusalError

# The start of the first line of each workflow Blueprint writes. Without it, the file is the repository's own.
MARK = "# Blueprint wrote this file"
PLAIN_BRANCH = re.compile(r"[\w./-]+", re.ASCII)
# From the start of the address: another host, or a folder of this machine, can have github.com in its path.
ON_GITHUB = re.compile(r"(?:[\w+]+://)?(?:[^/@]+@)?github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$")


def on_github(root: Path) -> str:
    url = repo.git(root, "remote", "get-url", "origin", allowed=(0, 2)).decode().strip()
    found = ON_GITHUB.match(url)
    if found is None:
        raise RefusalError(
            ErrorCode.NOT_ALLOWED_NOW,
            "The address of the remote origin is not one on github.com, or there is no origin.",
            "The workflow is run by GitHub Actions. Push the repository to GitHub first; when it is there and origin "
            "names it another way, such as by a host alias of ssh, give origin its github.com address.",
        )
    return found[1]


def default_branch(root: Path) -> str:
    # Not --short: that keeps remotes/ in front when a local branch or a tag is named origin/<the branch> too.
    answer = repo.git(root, "symbolic-ref", "--quiet", "refs/remotes/origin/HEAD", allowed=(0, 1))
    head = answer.decode().strip().removeprefix("refs/remotes/origin/")
    if not head:
        raise RefusalError(
            ErrorCode.NOT_ALLOWED_NOW,
            "This clone does not know the default branch of origin, whose commits the workflow follows.",
            "Run `git remote set-head origin --auto`, then this command again.",
        )
    if not PLAIN_BRANCH.fullmatch(head):
        # The name goes into the workflow, where YAML and GitHub's patterns give other characters a meaning.
        raise RefusalError(
            ErrorCode.NOT_ALLOWED_NOW,
            f"The default branch, {head!r}, has a character the workflow cannot take.",
            "Tell the user: the workflow needs a default branch named with letters, digits and . _ / - alone.",
        )
    return head


def write(root: Path, name: str, template: Path) -> dict[str, object]:
    # The workflow of that name, as this release writes it, and what a reply says of the file.
    if pin.read(root / pin.PIN_FILE) is None:
        raise RefusalError(
            ErrorCode.NOT_ALLOWED_NOW,
            "This repository pins no Blueprint release, and the workflow runs the one it pins.",
            "Run `blueprint repo setup` first.",
        )
    on_github(root)
    text = template.read_text(encoding="utf-8").replace("@branch@", default_branch(root))
    path = root / ".github" / "workflows" / name
    held = path.read_bytes() if path.exists() else None
    own = held is not None and not held.startswith(MARK.encode())
    written = not own and held != text.encode()
    if written:
        path.parent.mkdir(parents=True, exist_ok=True)
        repo.write_text(path, text)
    return {"file": str(path), "written": written, "own": own}
