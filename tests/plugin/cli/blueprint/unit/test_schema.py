import json


def test_the_schema_says_nothing_about_trimming(cli):
    _, reply = cli("unit", "schema")
    assert "trim" not in json.dumps(reply).lower()
    assert "strip" not in json.dumps(reply).lower()


def test_the_schema_of_a_link_is_published(cli):
    _, reply = cli("unit", "schema")
    assert set(reply["link_schema"]["properties"]) == {"anchors", "proofs"}
