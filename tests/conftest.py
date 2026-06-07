"""Shared pytest fixtures.

Tests run against an in-memory SQLite database rather than Postgres so they need
no external service. The SQLAlchemy models map cleanly onto SQLite (the Postgres
enums become VARCHAR + CHECK), so ``Base.metadata.create_all`` is enough — we do
not run the SQL migrations here.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import BigInteger, create_engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import get_db
from app.models.base import Base


# On SQLite only INTEGER PRIMARY KEY columns autoincrement; our models use
# BigInteger identity PKs (fine on Postgres). Compile BigInteger as INTEGER for
# SQLite so the test database generates ids the same way.
@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(element, compiler, **kw):  # noqa: ANN001, ANN202
    return "INTEGER"


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(
        bind=engine, autoflush=False, expire_on_commit=False
    )
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def client(db_session):
    """A FastAPI TestClient wired to the in-memory session.

    Imports ``app`` lazily and overrides ``get_db`` so requests hit the test DB.
    The client is created *without* the ``with`` context manager on purpose: that
    would fire the app's startup hook, which resets a Postgres DB and seeds data —
    neither is available (or wanted) in the test environment.
    """
    from app.main import app
    from app.scoring import init_model

    # Train the in-memory model once so endpoints exercise the real model path.
    init_model()

    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    test_client = TestClient(app)
    yield test_client
    app.dependency_overrides.clear()
