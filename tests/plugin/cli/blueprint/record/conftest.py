import pytest

from blueprint.record.state import RecordState


@pytest.fixture
def built(monkeypatch) -> None:
    # No command marks a unit verified yet, so a record is built only by setting what its state comes to.
    monkeypatch.setattr("blueprint.record.state.computed", lambda counts: RecordState.BUILT)
