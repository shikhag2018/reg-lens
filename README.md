# reg-lens

Search and question-answering over EU banking legislation.
This guide takes you from an empty checkout to a database full of searchable chunks.

```
download PDFs  →  extract text  →  clean  →  chunk  →  save to Postgres
 (scripts/)        └──────────── reg_lens.ingestion.run ────────────┘
```

## Prerequisites

- [Docker](https://docs.docker.com/get-docker/) (runs Postgres with pgvector)
- [uv](https://docs.astral.sh/uv/) (installs Python 3.14 and the dependencies)

Run every command below from the project root.

## 1. Install dependencies

```bash
uv sync
```

## 2. Create `.env`

```bash
POSTGRES_USER=reglens
POSTGRES_PASSWORD=reglens
POSTGRES_DB=reglens

# used only when you run the app directly on your computer
DATABASE_URL=postgresql+asyncpg://reglens:reglens@localhost:5432/reglens
```

Docker Compose reads the `POSTGRES_*` values. The ingestion and Alembic read `DATABASE_URL`.

## 3. Start the database and create the tables

```bash
docker compose up -d db          # Postgres 18 + pgvector on localhost:5432
uv run alembic upgrade head      # create the documents and chunks tables
```

## 4. Download and sort the legislation

```bash
uv run python scripts/download_eu_regs.py
```

This downloads the official English PDFs from the EU Publications Office and sorts each one
automatically:

| Folder | What goes there |
|---|---|
| `data/raw/eu_banking/without_images/` | Text-only PDFs (the Official Journal emblem doesn't count); **these are ingested** |
| `data/raw/eu_banking/with_images/` | PDFs with tables, formulas drawn as images, charts or scans; skipped for now |

It also writes `data/raw/eu_banking/manifest.json` (title, CELEX, date and path for each law).
Files you already have are skipped. Add `--force` to download everything again.

To check or redo the sorting:

```bash
uv run python scripts/sort_pdfs.py --check   # show the detected folder for every PDF, move nothing
uv run python scripts/sort_pdfs.py --all     # re-sort every PDF
uv run python scripts/download_eu_regs.py    # then update manifest.json with the new paths
```

## 5. Run the ingestion

```bash
uv run python -m reg_lens.ingestion.run
```

For every PDF in `without_images/`, this:

1. **extracts** the text page by page, keeping footnotes apart from the body (`ingestion/extract.py`)
2. **cleans** it: fixes odd characters and removes the Official Journal page header (`ingestion/clean.py`)
3. **chunks** it into one chunk per Article (recitals in groups); long chunks are cut at about 1,500 characters
   (`chunking/chunk.py`)
4. **saves** the law and its chunks to Postgres (`ingestion/save.py`)

It prints one line per law and a total at the end. Running it again is safe: each law's old rows
are deleted before it is saved again.

The `embedding` column stays empty for now; the embedding step will fill it in.

### Check the result

```bash
docker exec reg-lens-db psql -U reglens -d reglens -c \
  "select d.short_name, count(*) from chunks c join documents d on d.id = c.document_id group by 1 order by 1;"
```

## Optional: run the steps one at a time

To inspect the output of each step, run the steps separately. Each one writes `.jsonl` files to
`data/processed/eu_banking/` (one line per page or chunk) and nothing goes to the database:

```bash
uv run python -m reg_lens.ingestion.extract   # → data/processed/eu_banking/without_images/
uv run python -m reg_lens.ingestion.clean     # → data/processed/eu_banking/clean/
uv run python -m reg_lens.chunking.chunk      # → data/processed/eu_banking/chunks/
```

## Run the API

```bash
uv run fastapi dev                  # http://localhost:8000
# or, in Docker:
docker compose up -d app
```

## Troubleshooting

| Problem | Fix |
|---|---|
| `Skipping (has images): ...` | Expected: PDFs in `with_images/` are not ingested yet. |
| `File not found: ...` | The manifest path is out of date. Run the download script again. |
| A law you expected is skipped | It was sorted into `with_images/`. See why with `uv run python scripts/sort_pdfs.py --check`. |
| `connection refused` on port 5432 | Start the database: `docker compose up -d db`. |
| `relation "documents" does not exist` or a missing column | Run `uv run alembic upgrade head`. |
