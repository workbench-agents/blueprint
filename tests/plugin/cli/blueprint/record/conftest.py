import pytest

from blueprint.record.state import RecordState


@pytest.fixture
def built(monkeypatch) -> None:
    # A record is built once a verifier confirmed every unit; here only what its state comes to is set.
    monkeypatch.setattr("blueprint.record.state.computed", lambda counts: RecordState.BUILT)
