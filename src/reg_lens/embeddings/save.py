"""Save one law and its chunks to Postgres."""

from datetime import date

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from reg_lens.chunking.chunk import Chunk as ChunkPiece
from reg_lens.db import SessionLocal
from reg_lens.ingestion.extract import Document as ExtractedDocument
from reg_lens.vectordb.models import Chunk as DBChunk
from reg_lens.vectordb.models import Document as DBDocument


async def delete_old_version(session: AsyncSession, celex: str) -> None:
    """If this law was saved before, remove it.

    Its chunks are removed automatically too, because of ON DELETE CASCADE.
    This is what makes running the ingest twice safe.
    """
    await session.execute(delete(DBDocument).where(DBDocument.celex == celex))


async def add_document(session: AsyncSession, info: ExtractedDocument) -> DBDocument:
    """Insert the law's row and return it (with its new id)."""
    document = DBDocument(
        title=info.title,
        filename=info.filename,
        celex=info.celex,
        official_title=info.official_title,
        short_name=info.short_name,
        document_date=date.fromisoformat(info.document_date),
        language=info.language,
        source_url=info.source_url,
    )
    session.add(document)
    await session.flush()  # sends the INSERT so Postgres gives us document.id
    return document


def add_chunks(session: AsyncSession, document_id: int, pieces: list[ChunkPiece]) -> int:
    """Add one row per chunk. The embedding stays empty until the embedding step."""
    session.add_all(
        DBChunk(
            document_id=document_id,
            chunk_index=piece.chunk_index,
            section=piece.section or None,
            heading=piece.heading,
            text=piece.text,
            page_start=piece.page_start,
            page_end=piece.page_end,
            footnotes=piece.footnotes,
        )
        for piece in pieces
    )
    return len(pieces)


async def save_document(info: ExtractedDocument, pieces: list[ChunkPiece]) -> int:
    """Delete the old version, save the law and its chunks, then commit once.

    Returns how many chunks were saved.
    """
    async with SessionLocal() as session:
        await delete_old_version(session, info.celex)
        document = await add_document(session, info)
        count = add_chunks(session, document.id, pieces)
        await session.commit()  # everything becomes permanent together
    return count
