
from contextlib import asynccontextmanager
from datetime import date
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from reg_lens.db import engine, get_session


@asynccontextmanager
async def lifespan(app: FastAPI):
     # Code before yield = startup (like onModuleInit)
    yield
    # Code after yield = shutdown (like onApplicationShutdown)
    await engine.dispose()

app = FastAPI(title="RegLens API", lifespan=lifespan)

SessionDep = Annotated[AsyncSession, Depends(get_session)]

class Numbers(BaseModel):
    a: int
    b: int

class Greeting(BaseModel):
    first_name: str
    last_name: str
    date_of_birth: date
    obj: dict = {}

@app.get("/health")
async def health_check(session: SessionDep):
    try:
        result = await session.execute(
            text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
        )
    except (SQLAlchemyError, OSError) as exc:
        print(f"Database connection error: {exc}")
        raise HTTPException(status_code=503, detail="Database connection error") from exc

    return {"status": "healthy", "vector_extension_version": result.scalar()}

@app.post("/greet")
def greet_name(greeting: Greeting):
    return {"message": f"Hello, {greeting.first_name} {greeting.last_name} {greeting.date_of_birth}!"}

@app.post("/greet/{name}")
def greet_path(name: str):
    return {"message": f"Hello, {name}!"}

@app.post("/addition")
def add_numbers(numbers: Numbers):
    return {"result": numbers.a + numbers.b}

@app.post("/exponentiation")
def exponentiate(base: int, exponent: int):
    return {"result": base ** exponent}

@app.post("/merge-lists")
def merge_lists(list1: list, list2: list):
    merged_list = list1 + list2
    return {"merged_list": merged_list}
