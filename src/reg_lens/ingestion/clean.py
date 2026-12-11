"""Clean extracted PDF pages.

Takes the raw text of each page (from extract.py) and:
  1. fixes odd characters (curly quotes, special hyphens, ligatures),
  2. removes the "Official Journal" header at the top of every page,
  3. removes empty lines,
and keeps the rest as a list of clean lines, ready for chunking.
The page's footnotes (split out by extract.py) get the same character fixes.
"""

import json
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path

# Where extract.py saved the raw pages, and where we save the cleaned pages.
INPUT_DIR = Path("data/processed/eu_banking/without_images")
OUTPUT_DIR = Path("data/processed/eu_banking/clean")


# The 4 lines printed at the top of every EUR-Lex page, for example:
#   EN
#   Official Journal of the European Communities   (newer laws say "Union")
#   11. 6. 98                                       (newer laws: 23.12.2015)
#   L 166/45
# Each pattern below must match a WHOLE line.
HEADER_PATTERNS = [
    re.compile(r"EN"),
    re.compile(r"Official Journal of the European (Communities|Union)"),
    re.compile(r"\d{1,2}\.\s*\d{1,2}\.\s*\d{2,4}"),  # a date like 11. 6. 98 or 23.12.2015
    re.compile(r"[LC]\s*\d+/\d+"),  # a page code like L 166/45
]

# Odd characters PDFs use, and the plain character we want instead.
CHAR_REPLACEMENTS = {
    "\u2018": "'",  # ‘ curly opening quote
    "\u2019": "'",  # ’ curly closing quote
    "\u201c": '"',  # “ curly opening double quote
    "\u201d": '"',  # ” curly closing double quote
    "\u2010": "-",  # ‐ special hyphen
    "\u2011": "-",  # ‑ non-breaking hyphen
    "\u00ad": "",  # soft hyphen (invisible), just remove it
}


@dataclass
class CleanPage:
    """One page after cleaning."""

    celex: str  # which document the page belongs to
    page_number: int  # counts from 1, like a PDF viewer
    lines: list[str]  # the clean lines of text
    dropped: int  # how many lines we removed (should be about 4: the header)
    # Footnotes printed on this page, each starting with "[^n]". A footnote that
    # ran over several PDF lines keeps them, separated by "\n".
    footnotes: list[str] = field(default_factory=list)


def normalize_text(text: str) -> str:
    """Make the same letter always look the same.

    NFKC turns special forms into normal ones, for example the "ﬁ" ligature
    into "f" + "i", and a non-breaking space into a normal space.
    Then we swap curly quotes and special hyphens for plain ones.
    """
    text = unicodedata.normalize("NFKC", text)
    for odd_char, plain_char in CHAR_REPLACEMENTS.items():
        text = text.replace(odd_char, plain_char)
    return text


def is_header_line(line: str) -> bool:
    """Return True if this line is one of the page-header lines."""
    for pattern in HEADER_PATTERNS:
        if pattern.fullmatch(line):
            return True
    return False


def strip_page_header(lines: list[str]) -> list[str]:
    """Remove header lines, but ONLY at the top of the page.

    We look at the first line: if it is a header line, skip it and look at
    the next one. We stop at the first line that is real content.
    We never remove lines further down, because the law itself sometimes
    says "Official Journal of the European ..." inside a sentence.
    """
    position = 0
    while position < len(lines) and is_header_line(lines[position]):
        position += 1
    return lines[position:]


def split_clean_lines(text: str) -> list[str]:
    """Fix odd characters, split into lines, trim them and skip empty ones."""
    lines = []
    for line in normalize_text(text).splitlines():
        line = line.strip()
        if line:
            lines.append(line)
    return lines


def clean_page(
    celex: str, page_number: int, raw_text: str, raw_footnotes: Iterable[str] = ()
) -> CleanPage:
    """Turn one page of raw text into a list of clean lines, and clean its footnotes."""
    lines = split_clean_lines(raw_text)
    clean_lines = strip_page_header(lines)

    footnotes = []
    for note in raw_footnotes:
        note_lines = split_clean_lines(note)
        if note_lines:
            footnotes.append("\n".join(note_lines))

    return CleanPage(
        celex=celex,
        page_number=page_number,
        lines=clean_lines,
        dropped=len(lines) - len(clean_lines),
        footnotes=footnotes,
    )


def load_pages(jsonl_path: Path) -> list[dict]:
    """Read one .jsonl file: every line in the file is one page, stored as JSON."""
    pages = []
    with jsonl_path.open(encoding="utf-8") as file:
        for line in file:
            if line.strip():
                pages.append(json.loads(line))
    return pages


def save_pages(pages: list[CleanPage], jsonl_path: Path) -> None:
    """Write the cleaned pages to a .jsonl file, one page per line."""
    with jsonl_path.open("w", encoding="utf-8") as file:
        for page in pages:
            file.write(json.dumps(asdict(page), ensure_ascii=False) + "\n")


def main() -> None:
    """Clean every extracted document and print a short report for each one."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    for jsonl_path in sorted(INPUT_DIR.glob("*.jsonl")):
        raw_pages = load_pages(jsonl_path)

        clean_pages = []
        for raw in raw_pages:
            # Use the CELEX number if extract.py saved it; otherwise the file name.
            celex = raw.get("celex", jsonl_path.stem)
            clean_pages.append(
                clean_page(
                    celex, raw["page_number"], raw["page_content"], raw.get("footnotes", [])
                )
            )

        save_pages(clean_pages, OUTPUT_DIR / jsonl_path.name)

        # A short report, so you can check the rules worked.
        total_dropped = sum(page.dropped for page in clean_pages)
        average_dropped = total_dropped / len(clean_pages) if clean_pages else 0
        print(f"\n{jsonl_path.name}: {len(clean_pages)} pages, "
              f"about {average_dropped:.1f} lines removed per page")

        if len(clean_pages) > 1:
            print("First 5 clean lines of page 2:")
            for line in clean_pages[1].lines[:5]:
                print("   ", repr(line))


if __name__ == "__main__":
    main()
