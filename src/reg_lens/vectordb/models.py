from pgvector.sqlalchemy import Vector
from sqlalchemy import Date, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

EMBEDDING_DIM = 384  # bge-small produces 384 numbers per chunk


class Base(DeclarativeBase):
    """Every model inherits from this. Base.metadata holds all tables."""


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(500))
    filename: Mapped[str] = mapped_column(String(255), unique=True)
    celex: Mapped[str] = mapped_column(String(50), unique=True)
    official_title: Mapped[str] = mapped_column(Text)  # some are longer than 500 chars
    short_name: Mapped[str] = mapped_column(String(50))
    document_date: Mapped[Date] = mapped_column(Date)
    language: Mapped[str] = mapped_column(String(10))
    source_url: Mapped[str] = mapped_column(String(500))

    chunks: Mapped[list[Chunk]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )


class Chunk(Base):
    __tablename__ = "chunks"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    page_start: Mapped[int] = mapped_column()
    page_end: Mapped[int] = mapped_column()
    section: Mapped[str] = mapped_column(String(500), nullable=True)
    heading: Mapped[str | None] = mapped_column(String(500))
    text: Mapped[str] = mapped_column(Text)
    chunk_index: Mapped[int] = mapped_column()
    # Footnotes the chunk's text refers to, e.g. ["[^4] Regulation (EU) No 1093/2010 ..."]
    footnotes: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    # Nullable: Wednesday saves chunks first, Thursday fills in the vectors.
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))

    document: Mapped[Document] = relationship(back_populates="chunks")

    __table_args__ = (
        Index(
            "ix_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )
