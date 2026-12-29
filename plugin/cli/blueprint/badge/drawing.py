from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from xml.sax.saxutils import escape

# How wide Verdana draws each character a badge holds, in tenths of a pixel at the badge's 11 pixels.
WIDTHS = {
    character: tenths
    for characters, tenths in (
        ("il", 30),
        ("j", 38),
        ("f ", 39),
        (",", 40),
        ("t", 43),
        ("r", 47),
        ("cs", 57),
        ("z", 58),
        ("kvxy", 65),
        ("ae", 66),
        ("o", 67),
        ("bdgpq", 69),
        ("hnu0123456789", 70),
        ("w", 90),
        ("m", 107),
        ("%", 118),
    )
    for character in characters
}
PADDING = 50


class Colour(StrEnum):
    # The colours of shields.io, whose look the badges have.
    LABEL = "#555"
    GREY = "#9f9f9f"
    BLUE = "#007ec6"
    GREEN = "#4c1"
    RED = "#e05d44"


@dataclass(frozen=True)
class Part:
    text: str
    colour: Colour


def width(text: str) -> int:
    return sum(WIDTHS[character] for character in text)


def badge(label: str, parts: Sequence[Part]) -> str:
    """A badge as an SVG file: the label, then each part on its own colour."""
    boxes, texts, left = [], [], 0
    for part in (Part(label, Colour.LABEL), *parts):
        # Whole pixels, so the edge between two colours is sharp.
        wide = -(-(width(part.text) + 2 * PADDING) // 10)
        boxes.append(f'<rect x="{left}" width="{wide}" height="20" fill="{part.colour}"/>')
        # textLength holds the text to its box where the viewer has another font.
        at = f'x="{left * 10 + wide * 5}" textLength="{width(part.text)}"'
        texts.append(
            f'<text {at} y="150" fill="#010101" fill-opacity=".3" aria-hidden="true">{escape(part.text)}</text>'
            f'<text {at} y="140">{escape(part.text)}</text>'
        )
        left += wide
    title = escape(f"{label}: {', '.join(part.text for part in parts)}")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{left}" height="20" role="img" aria-label="{title}">'
        f"<title>{title}</title>"
        '<linearGradient id="s" x2="0" y2="100%"><stop offset="0" stop-color="#bbb" stop-opacity=".1"/>'
        '<stop offset="1" stop-opacity=".1"/></linearGradient>'
        f'<clipPath id="r"><rect width="{left}" height="20" rx="3"/></clipPath>'
        f'<g clip-path="url(#r)">{"".join(boxes)}<rect width="{left}" height="20" fill="url(#s)"/></g>'
        '<g fill="#fff" text-anchor="middle" font-family="Verdana,Geneva,DejaVu Sans,sans-serif" '
        f'text-rendering="geometricPrecision" font-size="110" transform="scale(.1)">{"".join(texts)}</g></svg>\n'
    )
