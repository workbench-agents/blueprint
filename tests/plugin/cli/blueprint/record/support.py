def validated(cli, *argv: str) -> dict:
    code, reply = cli("record", "validate", *argv)
    assert code == 0, reply
    return reply


def issues(cli) -> list[dict]:
    reply = validated(cli, "auth")
    assert reply["valid"] is (not reply["issues"])
    return reply["issues"]


def kinds(found: list[dict]) -> list[str]:
    return [issue["kind"] for issue in found]
