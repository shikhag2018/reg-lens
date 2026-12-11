from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from reg_lens.config import settings

# Connection pool, created once for the whole app (like TypeOrmModule.forRoot)
# pool_pre_ping: checks a connection is alive before using it

print(f"Connecting to database at {settings.database_url}")

engine = create_async_engine(settings.database_url, pool_pre_ping=True)

# Factory that creates a new session (unit of work) per request
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session  # endpoint runs here; session closes automatically after
