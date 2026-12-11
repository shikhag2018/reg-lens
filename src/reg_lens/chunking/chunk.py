"""Split cleaned pages into chunks, one chunk per Article (or group of recitals).

An EU law always has the same parts, in this order:
  1. Preamble  - the title and "Having regard to ..." lines
  2. Recitals  - numbered reasons: "(1)", "(2)", ...
  3. Articles  - the actual rules, after "HAVE ADOPTED THIS DIRECTIVE:"
  4. Signatures - "Done at Brussels ..." (not useful, we skip it)
  5. Annexes   - "ANNEX I", ... (only some laws have them)

We read the lines from top to bottom and remember which part we are in.
Every time we meet a new heading ("Article 5", "(12)", "ANNEX I"),
we close the current chunk and start a new one.
"""

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

INPUT_DIR = Path("data/processed/eu_banking/clean")
OUTPUT_DIR = Path("data/processed/eu_banking/chunks")

# A chunk longer than this is split into parts. About 1,500 characters
# is roughly 350 tokens, well under the 512-token limit of bge-small.
MAX_CHARS = 1500

# Recitals are short, so we put several in one chunk. When a group
# reaches this size, the next recital starts a new group.
RECITAL_GROUP_CHARS = 1000

# Patterns that must match a WHOLE line.
ARTICLE_LINE = re.compile(r"Article \d+[a-z]?")  # "Article 5", "Article 4a"
RECITAL_LINE = re.compile(r"\(\d+\)")  # "(12)" alone on its line
SECTION_LINE = re.compile(r"(SECTION|CHAPTER|TITLE) [IVXLC]+")  # "SECTION II"
ANNEX_LINE = re.compile(r"ANNEX( [IVXLC]+)?")  # "ANNEX" or "ANNEX I"

# A footnote number, as extract.py writes it: "[^4]". In the text it is a
# reference; at the start of a footnote it is that footnote's own number.
FOOTNOTE_REF = re.compile(r"\[\^(\d+)\]")

# Words that really contain a hyphen. When a line ends with one of these
# followed by "-", we keep the hyphen (so "cross-" + "border" = "cross-border").
KEEP_HYPHEN_AFTER = ("cross", "non", "self")


@dataclass
class Chunk:
    """One piece of a law that we will search later."""

    celex: str  # which document it comes from
    chunk_index: int  # 0, 1, 2, ... in reading order
    section: str  # e.g. "SECTION II - NETTING AND TRANSFER ORDERS" (may be empty)
    heading: str  # e.g. "Article 3" or "Recitals (1)-(9)"
    text: str  # the chunk's text as normal sentences
    page_start: int  # page where the chunk starts
    page_end: int  # page where the chunk ends
    # Only the footnotes this chunk's text refers to, e.g. ["[^4] Regulation (EU) No ..."]
    footnotes: list[str] = field(default_factory=list)


def join_lines(lines: list[str]) -> str:
    """Glue PDF lines back into normal sentences.

    PDF lines break wherever the page edge was. So we join them with spaces.
    If a line ends with "-" and the next line starts with a small letter,
    the word was split in two ("participa-" + "tion"), so we glue them
    without the hyphen.
    """
    text = ""
    for line in lines:
        if not text:
            text = line
            continue

        previous_word = text.split(" ")[-1]
        # A word was split if the line ends with "-" and the next line goes on
        # in small letters ("participa-" + "tion"), or both are in CAPITALS
        # ("PRO-" + "CEEDINGS" in a heading).
        both_capitals = text[-2:-1].isupper() and line[:1].isupper()
        word_was_split = text.endswith("-") and (line[:1].islower() or both_capitals)

        if word_was_split and previous_word.rstrip("-").lower() in KEEP_HYPHEN_AFTER:
            text = text + line  # keep the hyphen: "cross-border"
        elif word_was_split:
            text = text[:-1] + line  # remove the hyphen: "participation"
        else:
            text = text + " " + line
    return text


def split_long_text(text: str) -> list[str]:
    """Cut a long text into parts of at most MAX_CHARS, without cutting words."""
    parts = []
    current = ""
    for word in text.split(" "):
        if current and len(current) + 1 + len(word) > MAX_CHARS:
            parts.append(current)
            current = word
        else:
            current = word if not current else current + " " + word
    if current:
        parts.append(current)
    return parts


def find_footnotes(
    text: str, page_start: int, page_end: int, footnotes_by_page: dict[int, list[str]]
) -> list[str]:
    """Return the footnotes that `text` refers to.

    A footnote is included when the text contains its number ("[^4]") AND it is
    printed on one of the chunk's pages. Checking the pages too keeps us right
    in laws where footnote numbers start again (for example in an annex).
    """
    refs = set(FOOTNOTE_REF.findall(text))
    found: list[str] = []
    for page in range(page_start, page_end + 1):
        for note in footnotes_by_page.get(page, []):
            number = FOOTNOTE_REF.match(note)
            if number and number.group(1) in refs:
                note_text = join_lines(note.splitlines())
                if note_text not in found:
                    found.append(note_text)
    return found


def load_lines(
    jsonl_path: Path,
) -> tuple[str, list[tuple[int, str]], dict[int, list[str]]]:
    """Read cleaned pages and turn them into one long list of (page_number, line).

    After this, page breaks no longer matter: an Article that starts on
    page 4 and ends on page 5 is just a run of lines.
    Also returns each page's footnotes: {page_number: [footnote, ...]}.
    """
    celex = ""
    lines = []
    footnotes_by_page: dict[int, list[str]] = {}
    with jsonl_path.open(encoding="utf-8") as file:
        for row in file:
            if not row.strip():
                continue
            page = json.loads(row)
            celex = page["celex"]
            for line in page["lines"]:
                lines.append((page["page_number"], line))
            footnotes_by_page[page["page_number"]] = page.get("footnotes", [])
    return celex, lines, footnotes_by_page


def chunk_document(
    celex: str,
    lines: list[tuple[int, str]],
    footnotes_by_page: dict[int, list[str]] | None = None,
) -> list[Chunk]:
    """Walk the lines from top to bottom and cut them into chunks."""
    chunks: list[Chunk] = []
    footnotes_by_page = footnotes_by_page or {}

    part = "preamble"  # which part of the law we are in right now
    section = ""  # the last "SECTION ..." / "CHAPTER ..." title we saw
    heading = "Preamble"
    current_lines: list[str] = []
    page_start = lines[0][0] if lines else 1
    page_end = page_start
    first_recital = ""
    last_recital = ""

    # A small helper function defined INSIDE chunk_document, so it can read
    # the variables above (part, heading, current_lines, ...) directly.
    def close_chunk() -> None:
        """Save the lines collected so far as one (or more) chunks."""
        if not current_lines:
            return
        title = heading
        if part == "recitals":
            title = f"Recitals {first_recital}-{last_recital}"
        pieces = split_long_text(join_lines(current_lines))
        for number, piece in enumerate(pieces, start=1):
            chunks.append(
                Chunk(
                    celex=celex,
                    chunk_index=len(chunks),
                    section=section,
                    heading=title if len(pieces) == 1 else f"{title} (part {number})",
                    text=piece,
                    page_start=page_start,
                    page_end=page_end,
                    footnotes=find_footnotes(piece, page_start, page_end, footnotes_by_page),
                )
            )

    position = 0
    while position < len(lines):
        page_number, line = lines[position]
        position += 1

        # 1. Signatures: skip everything until an ANNEX starts (or the end).
        if line.startswith("Done at "):
            close_chunk()
            current_lines = []
            part = "signatures"
            continue
        if part == "signatures" and not ANNEX_LINE.fullmatch(line):
            continue

        # 2. "HAVE ADOPTED THIS DIRECTIVE:" means the Articles start now.
        if line.startswith("HAVE ADOPTED THIS"):
            close_chunk()
            current_lines = []
            part = "articles"
            continue

        # 3. A recital number like "(12)" before the Articles.
        if part in ("preamble", "recitals") and RECITAL_LINE.fullmatch(line):
            # Start a new recital chunk if this is the first recital,
            # or if the current group is already big enough.
            if part == "preamble" or len(join_lines(current_lines)) >= RECITAL_GROUP_CHARS:
                close_chunk()
                current_lines = []
                page_start = page_number
                first_recital = line
            part = "recitals"
            last_recital = line
            current_lines.append(line)
            page_end = page_number
            continue

        # 4. A section title like "SECTION II", followed by its name in CAPITALS.
        #    Close the current Article first, so it keeps its OLD section.
        if part == "articles" and SECTION_LINE.fullmatch(line):
            close_chunk()
            current_lines = []
            name_lines = []
            while position < len(lines) and lines[position][1].isupper() \
                    and not ARTICLE_LINE.fullmatch(lines[position][1]):
                name_lines.append(lines[position][1])
                position += 1
            section = f"{line} - {join_lines(name_lines)}" if name_lines else line
            continue

        # 5. A new Article or Annex: close the old chunk, start a new one.
        if ARTICLE_LINE.fullmatch(line) or ANNEX_LINE.fullmatch(line):
            close_chunk()
            current_lines = []
            heading = line.title() if line.startswith("ANNEX") else line
            if line.startswith("ANNEX"):
                part = "annex"
                section = ""
            page_start = page_number
            page_end = page_number
            continue

        # 6. A normal line of text: add it to the current chunk.
        current_lines.append(line)
        page_end = page_number

    close_chunk()  # don't forget the last chunk
    return chunks


def save_chunks(chunks: list[Chunk], jsonl_path: Path) -> None:
    """Write chunks to a .jsonl file, one chunk per line."""
    with jsonl_path.open("w", encoding="utf-8") as file:
        for chunk in chunks:
            file.write(json.dumps(asdict(chunk), ensure_ascii=False) + "\n")


def main() -> None:
    """Chunk every cleaned document and print a short report."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    for jsonl_path in sorted(INPUT_DIR.glob("*.jsonl")):
        celex, lines, footnotes_by_page = load_lines(jsonl_path)
        chunks = chunk_document(celex, lines, footnotes_by_page)
        save_chunks(chunks, OUTPUT_DIR / jsonl_path.name)

        print(f"\n{jsonl_path.name}: {len(chunks)} chunks")
        for chunk in chunks:
            print(f"  [{chunk.chunk_index}] pp.{chunk.page_start}-{chunk.page_end} "
                  f"{chunk.heading} | {chunk.section} | {len(chunk.text)} chars"
                  f" | {len(chunk.footnotes)} footnotes")


if __name__ == "__main__":
    main()
