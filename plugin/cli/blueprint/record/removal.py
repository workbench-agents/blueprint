from pathlib import Path

from blueprint.links import store as links
from blueprint.links.model import LINKS_FOLDER
from blueprint.record.loaded import Records
from blueprint.shared import repo
from blueprint.shared.reply import ErrorCode, RefusalError
from blueprint.tree import store as tree
from blueprint.tree.store import RECORDS_FOLDER
from blueprint.unit.references import references_to


def referred_to(short_name: str, referring: dict[str, list[str]]) -> RefusalError:
    listed = "; ".join(f"{path} names {', '.join(units)}" for path, units in referring.items())
    hint = (
        "Revise each of those units so it no longer names them, then remove the record. When a unit of it was "
        "replaced, the lesson goes in a rejected approach of the record that replaces it."
    )
    if any(f"/{LINKS_FOLDER}/" in path for path in referring):
        hint += links.RELINK
    return RefusalError(
        ErrorCode.NOT_ALLOWED_NOW, f"Other records still refer to units of {short_name!r}: {listed}.", hint
    )


def remove(root: Path, short_name: str) -> Path:
    # The caller holds the lock of the root, as record create does, so no record is created beneath it meanwhile.
    records = Records(root)
    folder = records.find(short_name).folder
    # A record beside another one in the records folder is misplaced, and may be removed.
    if tree.tops(root) == [folder] and folder.parent == root / RECORDS_FOLDER:
        raise RefusalError(
            ErrorCode.NOT_ALLOWED_NOW,
            f"{short_name!r} is the top record of the tree, in {folder}; every other record sits beneath it.",
            "Tell the user that the top record is not removed through Blueprint.",
        )
    inside = tree.records_under(folder)
    if inside:
        raise RefusalError(
            ErrorCode.NOT_ALLOWED_NOW,
            f"The record in {folder} holds other records: {', '.join(found.name for found in inside)}.",
            "Remove each of them first with `blueprint record remove <short_name>`, or move it elsewhere, "
            "so that one call never removes more than one record.",
        )
    others = [record for record in records.all() if record.folder != folder]
    referring = references_to(short_name, others)
    if referring:
        raise referred_to(short_name, referring)
    # The record's own lock, which unit create, unit revise and outline revise take, so none writes into it now.
    with repo.locked(folder):
        changed = repo.uncommitted(root, [folder])
        if changed:
            raise RefusalError(
                ErrorCode.NOT_ALLOWED_NOW,
                f"The record in {folder} has files git does not hold yet: {', '.join(changed)}.",
                repo.COMMIT_FIRST,
            )
        repo.discard([folder])
    return folder
