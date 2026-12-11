import json
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

import pymupdf

MANIFEST = Path("data/raw/eu_banking/manifest.json")
OUTPUT_DIR = Path("data/processed/eu_banking/without_images")

# --- Footnotes -------------------------------------------------------------
# EU laws print footnotes at the bottom of a page in a smaller font, numbered
# (1), (2), ... exactly like recitals. In the text, the reference to a footnote
# is a small raised number: "... of the Council (4), the ...".
# We write every footnote number as "[^4]", so it can never be mistaken for a
# recital "(4)", and we keep the footnotes apart from the page text.

SUPERSCRIPT_FLAG = 1  # PyMuPDF sets bit 0 of span["flags"] for raised text
RAISED_BY = 1.0  # a span whose baseline is this many points above the line's is raised
FOOTNOTE_SIZE_RATIO = 0.9  # footnote blocks use a font smaller than 90% of the body font

MARKER_ONLY = re.compile(r"\(?\s*(\d+)\s*\)?")  # a span that is just a number: "4" or "(4)"
BRACKETED_MARKER = re.compile(r"\(\s*(\[\^\d+\])\s*\)")  # "([^4])" -> "[^4]"
FOOTNOTE_START = re.compile(r"\[\^\d+\]|\(\d+\)")  # a footnote line starts with its number
PLAIN_FOOTNOTE_NUMBER = re.compile(r"^\((\d+)\)")  # "(4)" at the start of a footnote


@dataclass(slots=True, frozen=True)
class Document:
    filename: str
    path: str
    title: str
    official_title: str
    short_name: str
    celex: str
    document_date: str
    category: str
    language: str
    source_url: str


@dataclass(slots=True)
class PageText:
    page_number: int  # counts from 1, like a PDF viewer
    page_content: str
    source: str
    document_release_date: str | None = None
    official_title: str | None = None
    category: str | None = None
    # The page's footnotes, each starting with its number: "[^4] Regulation (EU) No ..."
    footnotes: list[str] = field(default_factory=list)


def main_font_size(spans: list[dict]) -> float:
    """The font size used for most of the characters in these spans."""
    sizes: Counter[float] = Counter()
    for span in spans:
        sizes[round(span["size"], 1)] += len(span["text"].strip())
    return sizes.most_common(1)[0][0] if sizes else 0.0


def line_text(line: dict) -> str:
    """The text of one line, with raised footnote numbers written as "[^4]"."""
    baseline = max(span["origin"][1] for span in line["spans"])
    parts = []
    for span in line["spans"]:
        text = span["text"]
        raised = (
            span["flags"] & SUPERSCRIPT_FLAG
            or span["origin"][1] < baseline - RAISED_BY
        )
        marker = MARKER_ONLY.fullmatch(text.strip())
        if raised and marker:
            text = f"[^{marker.group(1)}]"
        parts.append(text)
    # The brackets around the number are sometimes normal-size text: "(" + "4" + ")".
    return BRACKETED_MARKER.sub(r"\1", "".join(parts))


def split_footnotes(lines: list[str]) -> list[str]:
    """Split the lines of a footnote block into one item per footnote.

    A line starting with a number starts a new footnote; any other line
    continues the footnote before it. Every item starts with "[^n]".
    """
    notes: list[str] = []
    for line in lines:
        if FOOTNOTE_START.match(line) or not notes:
            notes.append(PLAIN_FOOTNOTE_NUMBER.sub(r"[^\1]", line))
        else:
            notes[-1] += "\n" + line
    return notes


def read_page(page: pymupdf.Page) -> tuple[str, list[str]]:
    """Return the page's body text and its footnotes, kept apart."""
    blocks = [b for b in page.get_text("dict")["blocks"] if b["type"] == 0]  # 0 = text
    all_spans = [s for b in blocks for line in b["lines"] for s in line["spans"]]
    body_size = main_font_size(all_spans)

    body_blocks: list[str] = []
    footnotes: list[str] = []
    for block in blocks:
        lines = [line_text(line) for line in block["lines"] if line["spans"]]
        lines = [line for line in lines if line.strip()]
        if not lines:
            continue
        block_spans = [s for line in block["lines"] for s in line["spans"]]
        is_small = main_font_size(block_spans) < body_size * FOOTNOTE_SIZE_RATIO
        if is_small and FOOTNOTE_START.match(lines[0].strip()):
            footnotes.extend(split_footnotes([line.strip() for line in lines]))
        else:
            body_blocks.append("\n".join(lines))

    return "\n".join(body_blocks), footnotes


def extract_pdf(doc_info: Document, pdf_path: Path) -> list[PageText]:
    """Read a PDF page by page and return the text and footnotes of each page."""
    try:
        with pymupdf.open(pdf_path) as pdf:
            pages = []
            for page in pdf:
                body, footnotes = read_page(page)
                pages.append(
                    PageText(
                        source=str(pdf_path),
                        page_number=page.number + 1,  # PyMuPDF counts from 0
                        page_content=body,
                        footnotes=footnotes,
                    )
                )
            return pages
    except Exception as e:
        print(f"Error extracting text from {pdf_path}: {e}")
        return []


def find_pdfs() -> list[tuple[Document, Path]]:
    """Read the manifest and return every text-only PDF that exists on disk."""
    entries = json.loads(MANIFEST.read_text(encoding="utf-8"))
    base_dir = MANIFEST.parent
    found = []

    for entry in entries:
        doc_info = Document(**entry)
        pdf_path = base_dir / doc_info.path
        if "without_images" not in pdf_path.parts:
            print(f"Skipping (has images): {pdf_path}")
            continue
        if not pdf_path.exists():
            print(f"File not found: {pdf_path}")
            continue
        found.append((doc_info, pdf_path))
    return found


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    for doc_info, pdf_path in find_pdfs():
        print(f"Extracting text from {pdf_path}...")
        pages = extract_pdf(doc_info, pdf_path)

        out = OUTPUT_DIR / f"{pdf_path.stem}.jsonl"
        with out.open("w", encoding="utf-8") as f:
            for page in pages:
                f.write(json.dumps(asdict(page), ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
