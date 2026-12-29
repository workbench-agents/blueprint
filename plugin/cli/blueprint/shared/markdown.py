def cell(text: str) -> str:
    # A | would end the cell, and a \\ before it would undo its escape.
    return text.replace("\\", "\\\\").replace("|", "\\|")


def table(columns: tuple[str, ...], rows: list[tuple[str, ...]]) -> str:
    lines = [columns, tuple("---" for _ in columns), *(tuple(map(cell, row)) for row in rows)]
    return "\n".join(f"| {' | '.join(line)} |" for line in lines)
