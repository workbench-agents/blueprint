from dataclasses import dataclass

from blueprint.shared.described import DescribedEnum


# The members' order is the order a record is read in: why, the edge, the parts, then the details.
class Topic(DescribedEnum):
    PURPOSE = "purpose", "What it is for, and who uses it."
    SCOPE = "scope", "What it covers, and what it deliberately leaves out."
    COMPONENTS = "components", "Its parts, each with its type."
    CONVENTIONS = "conventions", "What all its parts share."
    INTERFACE = "interface", "What goes in and what comes out, as its caller sees it."
    FLOW = "flow", "Its steps, and where it stops for the user."
    DATA = "data", "What it stores, where, and in what format."


@dataclass(frozen=True)
class Section:
    name: str
    description: str


CONTEXT = Section(name="context", description="What sits outside it, and what it talks to.")
RESPONSIBILITIES = Section(name="responsibilities", description="Which part is responsible for what.")
TRIGGER = Section(name="trigger", description="When it runs, and when it must not.")
INPUT = Section(
    name="input",
    description="What it takes: its arguments, its flags, what it reads on standard input and the files it reads, "
    "each with its form.",
)
OUTPUT = Section(
    name="output",
    description="What it returns, and the files it writes or changes; their format belongs to the record of what "
    "is stored.",
)
HANDOFF = Section(
    name="handoff",
    description="What it leaves when it ends, and where: a file whose path is passed, not a message carrying "
    "its content.",
)
FAILURE = Section(
    name="failure",
    description="How it behaves when something fails or is refused, as its caller sees it: what it leaves "
    "behind, and how that is repaired.",
)
# One section by name, whichever types require it, listed in this order under its topic.
REQUIRED_SECTIONS = (CONTEXT, RESPONSIBILITIES, TRIGGER, INPUT, OUTPUT, HANDOFF, FAILURE)


class TypeName(DescribedEnum):
    SYSTEM = "system", "A system whose parts are other records; it holds the decisions that bind more than one."
    SKILL = "skill", "A Claude Code skill: instructions an agent follows in a session, with the user there to ask."
    AGENT = "agent", "A Claude Code subagent: a fresh context, no user to ask, and a hand-off when it ends."
    CODE = "code", "Code, such as a program, a library or a command-line tool, as its caller sees it."
    COMMAND = "command", "One command of a command-line tool, as its caller sees it."


@dataclass(frozen=True)
class RecordType:
    name: TypeName
    topics: dict[Topic, tuple[Section, ...]]

    def detail(self) -> dict[str, object]:
        return {
            "description": self.name.about,
            "topics": {
                topic.value: {
                    "description": topic.about,
                    "sections": {section.name: section.description for section in sections},
                }
                for topic, sections in self.topics.items()
            },
        }


TYPES = {
    record_type.name: record_type
    for record_type in (
        RecordType(
            name=TypeName.SYSTEM,
            topics={
                Topic.PURPOSE: (),
                Topic.SCOPE: (CONTEXT,),
                Topic.COMPONENTS: (RESPONSIBILITIES,),
                Topic.CONVENTIONS: (),
            },
        ),
        RecordType(
            name=TypeName.SKILL,
            topics={Topic.PURPOSE: (), Topic.SCOPE: (), Topic.INTERFACE: (TRIGGER, FAILURE), Topic.FLOW: ()},
        ),
        RecordType(
            name=TypeName.AGENT,
            topics={Topic.PURPOSE: (), Topic.SCOPE: (), Topic.INTERFACE: (TRIGGER, HANDOFF, FAILURE), Topic.FLOW: ()},
        ),
        RecordType(
            name=TypeName.CODE,
            topics={Topic.PURPOSE: (), Topic.SCOPE: (), Topic.INTERFACE: (FAILURE,), Topic.DATA: ()},
        ),
        RecordType(
            name=TypeName.COMMAND,
            topics={Topic.PURPOSE: (), Topic.INTERFACE: (INPUT, OUTPUT, FAILURE)},
        ),
    )
}


def required(types: list[TypeName]) -> dict[Topic, list[Section]]:
    # The union by name: a topic or a section two types require is required once.
    needed: dict[Topic, set[Section]] = {}
    for name in types:
        for topic, sections in TYPES[name].topics.items():
            needed.setdefault(topic, set()).update(sections)
    return {
        topic: [section for section in REQUIRED_SECTIONS if section in needed[topic]]
        for topic in Topic
        if topic in needed
    }
