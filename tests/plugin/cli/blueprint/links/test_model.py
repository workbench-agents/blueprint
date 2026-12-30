import pytest
from pydantic import ValidationError

from blueprint.links.model import LinksFile, NewPlace, Place, UnitState

FINGERPRINT = "0123456789abcdef"


def place(file: str, lines: int, name: str | None = None) -> Place:
    return Place(file=file, lines=lines, name=name, fingerprint=f"0123-{FINGERPRINT}")


def test_a_place_ends_at_or_after_its_start():
    assert NewPlace(file="a.py", start=3, end=3).end == 3
    with pytest.raises(ValidationError, match="end comes before start"):
        NewPlace(file="a.py", start=3, end=2)


def test_places_and_references_are_written_sorted_and_keys_in_a_fixed_order():
    links = LinksFile(
        state=UnitState.IMPLEMENTED,
        wording=FINGERPRINT,
        anchors=[place("b.py", 4), place("a.py", 1, name="check"), place("a.py", 5)],
        proofs=[],
        references={"zeta:D001": FINGERPRINT, "auth:D003": FINGERPRINT},
    )
    stored: dict = links.stored()
    assert list(stored) == ["state", "wording", "anchors", "proofs", "references"]
    assert [(found["file"], found["lines"]) for found in stored["anchors"]] == [("a.py", 5), ("a.py", 1), ("b.py", 4)]
    assert list(stored["anchors"][1]) == ["file", "lines", "name", "fingerprint"]
    assert "name" not in stored["anchors"][0]
    assert list(stored["references"]) == ["auth:D003", "zeta:D001"]


def test_proofs_are_written_sorted_as_anchors_are():
    proofs = [place("b.py", 4), place("a.py", 9), place("a.py", 5)]
    links = LinksFile.model_validate(linked("implemented") | {"proofs": [proof.model_dump() for proof in proofs]})
    stored: dict = links.stored()
    assert [(found["file"], found["lines"]) for found in stored["proofs"]] == [("a.py", 5), ("a.py", 9), ("b.py", 4)]


@pytest.mark.parametrize("file", ["a.py", "src/a.py", ".github/workflows/x.yml"])
def test_a_path_runs_from_the_repository_root(file):
    assert place(file, 1).file == file


@pytest.mark.parametrize("file", ["", "/etc/x", "a/../b", "..", "./a", "a\\b", "a//b", "a/"])
def test_a_path_that_does_not_run_from_the_root_with_slashes_is_refused(file):
    with pytest.raises(ValidationError, match="from the repository root"):
        place(file, 1)


def linked(state: str, **fields: object) -> dict[str, object]:
    anchor = place("a.py", 2).model_dump()
    return {"state": state, "wording": FINGERPRINT, "anchors": [anchor], "proofs": [anchor], "references": {}} | fields


@pytest.mark.parametrize(
    ("fields", "problem"),
    [
        (linked("planned"), "a planned unit has no links file"),
        (linked("implemented", wording=None), "should be a valid string"),
        (linked("implemented", anchors=[]), "has at least one anchor"),
        (linked("verified", anchors=[]), "has at least one anchor"),
        (linked("verified", proofs=[]), "a verified unit has at least one proof"),
        (linked("verified", unproven=[{"claim": "x", "note": "n"}]), "a verified unit has no unproven claim"),
        (linked("implemented", references={"auth:D003": "D003"}), "should match pattern"),
    ],
)
def test_a_links_file_fits_its_state_and_keeps_fingerprints_of_the_units_it_cites(fields, problem):
    with pytest.raises(ValidationError, match=problem):
        LinksFile.model_validate(fields)


def test_a_links_file_holds_nothing_else():
    with pytest.raises(ValidationError, match="Extra inputs"):
        LinksFile.model_validate(linked("implemented", checked="2026-12-29"))


def test_a_place_keeps_no_line_numbers():
    with pytest.raises(ValidationError, match="Extra inputs"):
        Place.model_validate(place("a.py", 2).model_dump() | {"start": 1})


def test_an_implemented_unit_may_lack_a_proof_and_a_verified_one_has_one():
    assert LinksFile.model_validate(linked("implemented", proofs=[])).state is UnitState.IMPLEMENTED
    assert LinksFile.model_validate(linked("verified", references={"auth:D003": FINGERPRINT})).proofs


@pytest.mark.parametrize("noun", ["sync", "verify"])
def test_a_judgement_of_a_malformed_unit_is_refused(auth, cli, noun):
    code, reply = cli(noun, "judge", stdin={"units": [{"unit": "../auth:D001"}]})
    assert (code, reply["error"]) == (1, "invalid_input")
    assert "units.0.unit: " in reply["message"]
