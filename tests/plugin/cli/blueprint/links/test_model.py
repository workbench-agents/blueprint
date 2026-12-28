import pytest
from pydantic import ValidationError

from blueprint.links.model import PLANNED, LinksFile, Place, UnitState

FINGERPRINT = "0123456789abcdef"


def place(file: str, start: int, end: int, name: str | None = None) -> Place:
    return Place(file=file, start=start, end=end, name=name, fingerprint=FINGERPRINT)


def test_a_planned_links_file_has_every_field_with_its_lists_empty_and_no_wording():
    assert PLANNED.stored() == {"state": "planned", "wording": None, "anchors": [], "proofs": [], "references": {}}


@pytest.mark.parametrize(
    "fields",
    [
        {"wording": FINGERPRINT},
        {"anchors": [place("a.py", 1, 2)]},
        {"proofs": [place("a.py", 1, 2)]},
        {"references": {"auth:D003": FINGERPRINT}},
    ],
)
def test_a_planned_unit_has_nothing_linked(fields):
    with pytest.raises(ValidationError, match="a planned unit has no wording"):
        LinksFile.model_validate(PLANNED.model_dump() | fields)


def test_a_place_ends_at_or_after_its_start():
    assert place("a.py", 3, 3).end == 3
    with pytest.raises(ValidationError, match="end comes before start"):
        place("a.py", 3, 2)


def test_places_and_references_are_written_sorted_and_keys_in_a_fixed_order():
    links = LinksFile(
        state=UnitState.IMPLEMENTED,
        wording=FINGERPRINT,
        anchors=[place("b.py", 1, 4), place("a.py", 9, 12, name="check"), place("a.py", 2, 5)],
        proofs=[],
        references={"zeta:D001": FINGERPRINT, "auth:D003": FINGERPRINT},
    )
    stored: dict = links.stored()
    assert list(stored) == ["state", "wording", "anchors", "proofs", "references"]
    assert [(found["file"], found["start"]) for found in stored["anchors"]] == [("a.py", 2), ("a.py", 9), ("b.py", 1)]
    assert list(stored["anchors"][1]) == ["file", "start", "end", "name", "fingerprint"]
    assert "name" not in stored["anchors"][0]
    assert list(stored["references"]) == ["auth:D003", "zeta:D001"]


@pytest.mark.parametrize("file", ["a.py", "src/a.py", ".github/workflows/x.yml"])
def test_a_path_runs_from_the_repository_root(file):
    assert place(file, 1, 1).file == file


@pytest.mark.parametrize("file", ["", "/etc/x", "a/../b", "..", "./a", "a\\b", "a//b", "a/"])
def test_a_path_that_does_not_run_from_the_root_with_slashes_is_refused(file):
    with pytest.raises(ValidationError, match="from the repository root"):
        place(file, 1, 1)


def linked(state: str, **fields: object) -> dict[str, object]:
    anchor = place("a.py", 1, 2).model_dump()
    return {"state": state, "wording": FINGERPRINT, "anchors": [anchor], "proofs": [anchor], "references": {}} | fields


@pytest.mark.parametrize(
    ("fields", "problem"),
    [
        (linked("implemented", wording=None), "has a wording and at least one anchor"),
        (linked("implemented", anchors=[]), "has a wording and at least one anchor"),
        (linked("verified", anchors=[]), "has a wording and at least one anchor"),
        (linked("verified", proofs=[]), "a verified unit has at least one proof"),
        (linked("implemented", references={"auth:D003": "D003.02"}), "should match pattern"),
    ],
)
def test_a_links_file_fits_its_state_and_keeps_fingerprints_of_the_units_it_cites(fields, problem):
    with pytest.raises(ValidationError, match=problem):
        LinksFile.model_validate(fields)


def test_an_implemented_unit_may_lack_a_proof_and_a_verified_one_has_one():
    assert LinksFile.model_validate(linked("implemented", proofs=[])).state is UnitState.IMPLEMENTED
    assert LinksFile.model_validate(linked("verified", references={"auth:D003": FINGERPRINT})).proofs
