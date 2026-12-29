import pytest
from pydantic import ValidationError

from blueprint.verify.model import Verifications

PROOF = {"proof": "P1", "breaks": "drop the check"}
PROVEN = {"claim": "x", "mark": "proven", "anchors": ["A1"], "proofs": [PROOF]}


def sent(*claims: dict, **fields: object) -> dict:
    return {"unit": "auth:D001", "seen": "s", "claims": list(claims)} | fields


@pytest.mark.parametrize(
    ("units", "problem"),
    [
        ([sent(PROVEN | {"proofs": []})], "a claim that is proven has a proof"),
        ([sent(PROVEN | {"mark": "not_code", "anchors": [], "note": "n"})], "not_code has no proofs"),
        ([sent({"claim": "x", "mark": "unproven"})], "a claim that is unproven needs a note"),
        ([sent({"claim": "x", "mark": "unanchored"})], "a claim that is unanchored needs a note"),
        ([sent({"claim": "x", "mark": "broken"})], "a claim that is broken needs a note"),
        ([sent({"claim": "x", "mark": "not_code"})], "a claim that is not_code needs a note"),
        ([sent(PROVEN | {"proofs": [{"proof": "P1"}]})], "breaks"),
        ([sent({"claim": "x", "mark": "unanchored", "anchors": ["A1"], "note": "n"})], "unanchored has no anchors"),
        ([sent({"claim": "x", "mark": "not_code", "anchors": ["A1"], "note": "n"})], "not_code has no anchors"),
        ([sent(PROVEN), sent(PROVEN)], "judged twice: auth:D001"),
        ([sent(PROVEN | {"claim": "x" * 161})], "160"),
        ([sent(PROVEN | {"proofs": [PROOF | {"breaks": " "}]})], "160"),
        ([sent()], "at least 1"),
        ([sent(PROVEN, verdict="verified")], "Extra inputs"),
    ],
)
def test_a_judgement_that_contradicts_itself_is_refused(units, problem):
    with pytest.raises(ValidationError, match=problem):
        Verifications.model_validate({"units": units})


def test_a_claim_whose_test_is_not_linked_needs_a_note_that_names_it():
    unlinked = {"claim": "x", "mark": "unlinked", "anchors": ["A1"]}
    with pytest.raises(ValidationError, match="a claim that is unlinked needs a note"):
        Verifications.model_validate({"units": [sent(unlinked)]})
    assert Verifications.model_validate({"units": [sent(unlinked | {"note": "test_x in test_y.py does."})]})
