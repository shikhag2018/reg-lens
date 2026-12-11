"""Sort downloaded PDFs into with_images/ and without_images/.

A PDF goes to with_images/ if any page has a real picture or a table in it:
a formula drawn as an image, a chart, a scanned page, or a table with at least
2 rows and 2 columns. The Official Journal emblem in the page header and tiny
images (bullets, logos) don't count.

download_eu_regs.py calls place_pdf() for every file, so you never have to
sort by hand. Run this script on its own only to re-check or re-sort:

    uv run python scripts/sort_pdfs.py            # sort PDFs still in data/raw/eu_banking/
    uv run python scripts/sort_pdfs.py --check    # only report: current folder vs. detected
    uv run python scripts/sort_pdfs.py --all      # re-sort every PDF, also already-sorted ones

After moving files yourself with this script, run download_eu_regs.py again
so manifest.json gets the new paths (it downloads nothing it already has).
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pymupdf

OUT_DIR = Path(__file__).resolve().parents[1] / "data" / "raw" / "eu_banking"
WITH_IMAGES = "with_images"
WITHOUT_IMAGES = "without_images"

HEADER_BAND = 0.15  # top 15% of the page: where the Official Journal emblem sits
MIN_IMAGE_AREA = 0.01  # images smaller than 1% of the page are ignored
MIN_TABLE_ROWS = 2  # a "table" smaller than 2 x 2 is just a box or a rule
MIN_TABLE_COLS = 2


def page_has_picture(page: pymupdf.Page) -> bool:
    """True if the page shows an image that is part of the law's content."""
    page_area = page.rect.width * page.rect.height
    header_bottom = page.rect.height * HEADER_BAND
    for image in page.get_image_info():
        x0, y0, x1, y1 = image["bbox"]
        if (x1 - x0) * (y1 - y0) < MIN_IMAGE_AREA * page_area:
            continue  # too small to matter
        if y1 <= header_bottom:
            continue  # the emblem in the page header
        return True
    return False


def page_has_table(page: pymupdf.Page) -> bool:
    """True if the page has a table drawn with ruling lines.

    find_tables' default "lines" strategy needs the table's drawn lines, so the
    page's two text columns (separated only by white space) are not a table.
    """
    for table in page.find_tables().tables:
        if table.row_count >= MIN_TABLE_ROWS and table.col_count >= MIN_TABLE_COLS:
            return True
    return False


def folder_for(pdf_path: Path) -> str:
    """Return the folder name this PDF belongs in."""
    with pymupdf.open(pdf_path) as pdf:
        if any(page_has_picture(page) or page_has_table(page) for page in pdf):
            return WITH_IMAGES
    return WITHOUT_IMAGES


def place_pdf(pdf_path: Path, out_dir: Path = OUT_DIR, resort: bool = False) -> Path:
    """Move the PDF into its folder and return its new path.

    PDFs already inside a subfolder stay where they are, unless resort=True.
    """
    if pdf_path.parent != out_dir and not resort:
        return pdf_path
    target = out_dir / folder_for(pdf_path) / pdf_path.name
    if target != pdf_path:
        target.parent.mkdir(parents=True, exist_ok=True)
        pdf_path.replace(target)
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true", help="report only, move nothing")
    group.add_argument("--all", action="store_true", help="re-sort already-sorted PDFs too")
    args = parser.parse_args()

    # --check and --all look in the subfolders too; a plain run only at unsorted PDFs.
    search = OUT_DIR.rglob if args.check or args.all else OUT_DIR.glob
    pdfs = sorted(search("*.pdf"))
    if not pdfs:
        print(f"No PDFs to sort in {OUT_DIR}")
        return 0

    mismatches = 0
    for pdf_path in pdfs:
        current = pdf_path.parent.name if pdf_path.parent != OUT_DIR else "(unsorted)"
        if args.check:
            detected = folder_for(pdf_path)
            flag = "" if detected == current else "   <-- differs"
            mismatches += bool(flag)
            print(f"{current:>15} -> {detected:<15} {pdf_path.name}{flag}")
        else:
            new_path = place_pdf(pdf_path, OUT_DIR, resort=args.all)
            print(f"{new_path.parent.name:>15}  {pdf_path.name}")

    if args.check:
        print(f"\n{mismatches} of {len(pdfs)} PDFs would change folder.")
    else:
        print("\nNow run download_eu_regs.py again to update manifest.json.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
