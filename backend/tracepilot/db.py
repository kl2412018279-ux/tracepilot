"""Database engine and transaction helper."""

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from tracepilot.config import get_settings


@lru_cache
def get_engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True, pool_size=10)


@contextmanager
def transaction() -> Iterator[Session]:
    """One transaction: commits on success, rolls back on any exception."""
    factory = sessionmaker(get_engine(), expire_on_commit=False)
    with factory() as session, session.begin():
        yield session
