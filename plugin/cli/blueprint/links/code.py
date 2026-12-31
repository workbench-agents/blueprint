import hashlib
import io
from dataclasses import dataclass
from functools import cache, cached_property, partial
from pathlib import Path

from blueprint.links.model import LINKS_FOLDER, MARK_LENGTH, LinksFile, NewPlace, Place
from blueprint.shared import repo
from blueprint.unit.model import FINGERPRINT_LENGTH


def tracked(root: Path, files: list[str]) -> set[str]:
    # The files git holds, of those named. Literal, so a * or a ? in a name is that character and not a pattern; a
    # folder is not among them, as git lists only the files beneath it.
    failed = "git could not tell which files it holds"
    held = repo.git(root, "--literal-pathspecs", "ls-files", "-z", "--full-name", "--", *files, failed=failed)
    return set(held.decode(errors="replace").split("\0")) - {""}


def lines_of(data: bytes) -> list[bytes]:
    # The lines as git counts them: a line ends only at LF and keeps it, so the line numbers match those of a diff
    # (links:D015). A CR before the LF is dropped (links:D017).
    return io.BytesIO(data.replace(b"\r\n", b"\n")).readlines()


def mark(line: bytes) -> str:
    return hashlib.sha256(line).hexdigest()[:MARK_LENGTH]


def fingerprint(lines: list[bytes]) -> str:
    # A mark of the first line, then SHA-256 over all the lines as lines_of gives them, cut to its first 16 hex
    # characters (links:D017): a final newline added or dropped counts.
    return f"{mark(lines[0])}-{hashlib.sha256(b''.join(lines)).hexdigest()[:FINGERPRINT_LENGTH]}"


@dataclass(frozen=True)
class Content:
    # A file's lines, and where the ones with each mark are, so a search tries only those a place can start at. Every
    # run of lines of a file would otherwise be hashed for each length of its places.
    lines: list[bytes]

    @cached_property
    def marked(self) -> dict[str, list[int]]:
        found: dict[str, list[int]] = {}
        for number, line in enumerate(self.lines, 1):
            found.setdefault(mark(line), []).append(number)
        return found

    def cut(self, start: int, end: int) -> list[bytes]:
        return self.lines[start - 1 : end]

    def starts(self, fingerprinted: str, size: int) -> list[int]:
        # The first line of each run of size lines that has the fingerprint.
        return [
            start
            for start in self.marked.get(fingerprinted[:MARK_LENGTH], [])
            if start + size - 1 <= len(self.lines) and fingerprint(self.cut(start, start + size - 1)) == fingerprinted
        ]


def content_of(root: Path, file: str) -> Content | None:
    path = root / file
    return Content(lines_of(path.read_bytes())) if path.is_file() and not path.is_symlink() else None


@dataclass(frozen=True)
class Located:
    # A stored place and where its lines are.
    place: Place
    file: str
    start: int

    @property
    def end(self) -> int:
        return self.start + self.place.lines - 1

    @property
    def at(self) -> dict[str, object]:
        return {"file": self.file, "start": self.start, "end": self.end}


def located(content: Content | None, place: Place, file: str) -> Located | None:
    # The first when there are several: a copy says the same.
    starts = [] if content is None else content.starts(place.fingerprint, place.lines)
    return Located(place, file, starts[0]) if starts else None


def problem(root: Path, place: NewPlace, held: set[str]) -> str | None:
    # What makes the place no real code (links:D011), or None when it is.
    # A links file changes whenever its unit is linked, so code anchored in one would never match its fingerprint.
    if LINKS_FOLDER in place.file.split("/")[:-1]:
        return f"{place.file} is in a {LINKS_FOLDER} folder, whose files `unit link` writes"
    if place.file not in held:
        return f"{place.file} is not a file git holds"
    content = content_of(root, place.file)
    if content is None:
        return f"{place.file} is not a file in the working tree"
    if place.end > len(content.lines):
        return f"{place.file} has {len(content.lines)} lines, so lines {place.start} to {place.end} are not all in it"
    wanted = content.cut(place.start, place.end)
    if not any(line.strip() for line in wanted):
        return f"{place.file} lines {place.start} to {place.end} are empty"
    # Lines found more than once could not be told apart from their copy (links:D006).
    for first in content.starts(fingerprint(wanted), len(wanted)):
        if first != place.start:
            return (
                f"{place.file} lines {place.start} to {place.end} also stand at lines {first} to "
                f"{first + len(wanted) - 1}: widen the range until it is found once"
            )
    return None


def depth(line: bytes) -> int:
    return len(line) - len(line.lstrip())


def left_out(content: Content, start: int) -> int | None:
    # The line of the first decorator right above the place, or None when there is none. One that runs over several
    # lines ends at a closing bracket, and its other lines stand deeper. A } alone ends other code, such as the test
    # before.
    first = None
    level = depth(next(line for line in content.lines[start - 1 :] if line.strip()))
    for number in range(start - 1, 0, -1):
        line = content.lines[number - 1]
        if not line.strip() or depth(line) < level:
            break
        if depth(line) > level:
            continue
        if line.lstrip().startswith(b"@"):
            first = number
        elif line.strip() == b"}" or not line.lstrip().startswith((b")", b"]", b"}")):
            break
    return first


def cut_off(content: Content, place: NewPlace) -> int | None:
    # The first line below the place that is still part of its test, as it stands deeper than the place's first line.
    first = next(line for line in content.cut(place.start, place.end) if line.strip())
    for number, line in enumerate(content.lines[place.end :], place.end + 1):
        if line.strip():
            return number if depth(line) > depth(first) else None
    return None


def not_whole(root: Path, place: NewPlace) -> list[str]:
    # A test's decorators hold its cases and what skips it, and its last lines may hold its assertion, so a proof
    # without them would not see one change (links:D047).
    content = content_of(root, place.file)
    if content is None:
        return []
    at = f"{place.file} lines {place.start} to {place.end}"
    wrong = []
    if (first := left_out(content, place.start)) is not None:
        wrong.append(f"{at} leave out the decorators above them: start at line {first}")
    if (more := cut_off(content, place)) is not None:
        wrong.append(f"{at} end before the test does: line {more} is still part of it")
    return wrong


def problems(root: Path, kinds: dict[str, list[NewPlace]]) -> list[str]:
    held = tracked(root, sorted({place.file for places in kinds.values() for place in places}))
    found = []
    for kind, places in kinds.items():
        for index, place in enumerate(places):
            fault = problem(root, place, held)
            wrong = [fault] if fault else not_whole(root, place) if kind == "proofs" else []
            found += [f"{kind}.{index}: {one}" for one in wrong]
    return found


def taken(root: Path, places: list[NewPlace]) -> list[Place]:
    # Called once every place passed its check, so each file is there and has the lines.
    found = []
    for place in places:
        lines = lines_of((root / place.file).read_bytes())[place.start - 1 : place.end]
        found.append(Place(file=place.file, lines=len(lines), name=place.name, fingerprint=fingerprint(lines)))
    return found


def shown(root: Path, links: LinksFile) -> dict[str, object]:
    # What `record show --links` returns: where the unit is carried out, with no fingerprint, wording or reference,
    # which only the stale check reads (record-show:D014). A place is as `unit link` takes it, but one whose file does
    # not hold its lines has none: `links check` says what became of it.
    content = cache(partial(content_of, root))

    def told(places: list[Place]) -> list[dict[str, object]]:
        found = [(place, located(content(place.file), place, place.file)) for place in places]
        return [
            ({"file": place.file, "start": None, "end": None} if at is None else at.at)
            | ({} if place.name is None else {"name": place.name})
            for place, at in sorted(found, key=lambda one: (one[0].file, one[1].start if one[1] else 0))
        ]

    return {
        "state": links.state.value,
        "anchors": told(links.anchors),
        "proofs": told(links.proofs),
    } | links.found_unproven()
