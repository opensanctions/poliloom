"""Wikidata import modules."""

from functools import cache

from sqlalchemy import Engine

from ..database import create_engine


@cache
def worker_engine() -> Engine:
    """Called only in writing workers. Never use the parent's connection pool."""
    return create_engine(pool_size=1, max_overflow=0)
