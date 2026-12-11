"""Run the whole ingest for every law: extract -> clean -> chunk -> save.

Run from the project root:  uv run python -m reg_lens.embeddings.run
Each step reuses the function from its own module; nothing is written to
data/processed here, the pages and chunks go straight to Postgres.
"""

import asyncio
from pathlib import Path

from reg_lens.chunking.chunk import Chunk, chunk_document
from reg_lens.db import engine
from reg_lens.embeddings.save import save_document
from reg_lens.ingestion.clean import clean_page
from reg_lens.ingestion.extract import Document, extract_pdf, find_pdfs


def build_chunks(doc_info: Document, pdf_path: Path) -> list[Chunk]:
    """Extract, clean and chunk one PDF."""
    pages = extract_pdf(doc_info, pdf_path)
    clean_pages = [
        clean_page(doc_info.celex, page.page_number, page.page_content, page.footnotes)
        for page in pages
    ]
    # chunk_document wants one long list of (page_number, line), like chunk.load_lines makes,
    # plus each page's footnotes so every chunk can keep the ones it refers to.
    lines = [(page.page_number, line) for page in clean_pages for line in page.lines]
    footnotes_by_page = {page.page_number: page.footnotes for page in clean_pages}
    return chunk_document(doc_info.celex, lines, footnotes_by_page)


async def main() -> None:
    total_docs = 0
    total_chunks = 0
    try:
        for doc_info, pdf_path in find_pdfs():
            chunks = build_chunks(doc_info, pdf_path)
            if not chunks:
                print(f"No text found, skipped: {pdf_path.name}")
                continue
            saved = await save_document(doc_info, chunks)
            total_docs += 1
            total_chunks += saved
            print(f"{doc_info.short_name:<12} {saved:>4} chunks  ({pdf_path.name})")
    finally:
        await engine.dispose()  # close the connection pool cleanly

    print(f"\nDone: {total_docs} laws, {total_chunks} chunks saved.")


if __name__ == "__main__":
    asyncio.run(main())
