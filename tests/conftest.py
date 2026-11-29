"""Test harness. Runs a real PostgreSQL in Docker (honours 'PostgreSQL day one'
and reproducibility on standard iron). Set WORDSWORTH_TEST_DATABASE_URL to reuse
an existing database and skip Docker."""
from __future__ import annotations

import io
import os
import subprocess
import time
import uuid

import pytest
from sqlalchemy import text

from wordsworth.db import init_schema, make_engine, make_session_factory
from wordsworth.keyservice import db as keyservice_db
from wordsworth.keyservice.models import KeyServiceBase
from wordsworth.models import Base

_PG_IMAGE = "postgres:16-alpine"
# Unique per run: two CI jobs on one runner must not remove each other's database.
_CONTAINER = f"wordsworth-test-pg-{os.getpid()}"


def _docker_ok() -> bool:
    return subprocess.run(["docker", "info"], capture_output=True).returncode == 0


@pytest.fixture(scope="session")
def database_url() -> str:
    env_url = os.environ.get("WORDSWORTH_TEST_DATABASE_URL")
    if env_url:
        yield env_url
        return
    if not _docker_ok():
        pytest.skip("docker unavailable and WORDSWORTH_TEST_DATABASE_URL unset")

    subprocess.run(["docker", "rm", "-f", _CONTAINER], capture_output=True)
    subprocess.run(
        ["docker", "run", "-d", "--name", _CONTAINER,
         "-e", "POSTGRES_PASSWORD=postgres", "-e", "POSTGRES_DB=wordsworth",
         "-p", "127.0.0.1::5432", _PG_IMAGE],
        check=True, capture_output=True,
    )
    port = subprocess.run(["docker", "port", _CONTAINER, "5432/tcp"], check=True,
                          capture_output=True, text=True).stdout.split()[0].rsplit(":", 1)[1]
    url = f"postgresql+psycopg://postgres:postgres@localhost:{port}/wordsworth"
    engine = make_engine(url)
    try:
        for _ in range(60):
            try:
                with engine.connect() as conn:
                    conn.execute(text("SELECT 1"))
                break
            except Exception:
                time.sleep(1)
        else:
            pytest.fail("postgres did not become ready")
    finally:
        engine.dispose()
    yield url
    subprocess.run(["docker", "rm", "-f", _CONTAINER], capture_output=True)


@pytest.fixture
def session_factory(database_url):
    engine = make_engine(database_url)
    Base.metadata.drop_all(engine)  # drops all known tables in FK order
    init_schema(engine)
    return make_session_factory(engine)


@pytest.fixture(scope="session")
def keyservice_database_url(database_url):
    """A second private database, next to wordsworth's -- design.md "Tests".
    ``KEYSERVICE_TEST_DATABASE_URL`` wins when set; otherwise a throwaway
    database is created on the same server as ``database_url`` and dropped
    afterwards."""
    env_url = os.environ.get("KEYSERVICE_TEST_DATABASE_URL")
    if env_url:
        yield env_url
        return

    dbname = f"wordsworth_keyservice_test_{uuid.uuid4().hex[:8]}"
    admin_engine = keyservice_db.make_engine(database_url)
    with admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(f'CREATE DATABASE "{dbname}"'))
    admin_engine.dispose()

    base = database_url.rsplit("/", 1)[0]
    yield f"{base}/{dbname}"

    admin_engine = keyservice_db.make_engine(database_url)
    with admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        # Every test's own engine (keyservice_session_factory) pools a
        # connection to this database and never disposes it until garbage
        # collection -- terminate those backends first, or DROP DATABASE
        # fails with "database is being accessed by other users".
        conn.execute(text(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = :dbname AND pid <> pg_backend_pid()"
        ), {"dbname": dbname})
        conn.execute(text(f'DROP DATABASE IF EXISTS "{dbname}"'))
    admin_engine.dispose()


@pytest.fixture
def keyservice_session_factory(keyservice_database_url):
    engine = keyservice_db.make_engine(keyservice_database_url)
    KeyServiceBase.metadata.drop_all(engine)
    keyservice_db.init_schema(engine)
    return keyservice_db.make_session_factory(engine)


@pytest.fixture
def legacy_copies(session_factory):
    """A database from before one-document-per-object release 2, where the same
    bytes could be two live documents -- as production was until 2026-09-24.
    Only the tests of cleaning up such copies need one; everything else runs
    against the constraint."""
    from sqlalchemy import text
    with session_factory() as s:
        s.execute(text("DROP INDEX IF EXISTS uq_documents_live_object_key"))
        s.commit()
    return session_factory


@pytest.fixture
def session(session_factory):
    with session_factory() as s:
        yield s


@pytest.fixture
def mem_index():
    from wordsworth.search_index import InMemoryIndex

    return InMemoryIndex()


@pytest.fixture
def fake_embedder():
    from wordsworth.embedder import DeterministicEmbedder

    return DeterministicEmbedder(dim=64)


@pytest.fixture
def mem_store():
    from wordsworth.object_store import InMemoryObjectStore

    return InMemoryObjectStore()


# --- PDF fixtures -----------------------------------------------------------

def _pdf(draw) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    draw(c)
    c.showPage()
    c.save()
    return buf.getvalue()


@pytest.fixture
def born_digital_pdf() -> bytes:
    text_line = "Dit is een born-digital document met een echte tekstlaag. " * 3
    return _pdf(lambda c: c.drawString(72, 800, text_line))


@pytest.fixture
def scanned_pdf() -> bytes:
    # A shape but no text -> extract_text() empty -> unprocessable_ocr.
    return _pdf(lambda c: c.rect(72, 72, 200, 200, fill=1))


@pytest.fixture
def corrupt_pdf() -> bytes:
    return b"this is definitely not a pdf at all"


# Valid BSN (elfproef) and the canonical valid Dutch IBAN, plus an email.
PII_BSN = "123456782"
PII_IBAN = "NL91ABNA0417164300"
PII_EMAIL = "jan.jansen@haarlem.nl"


@pytest.fixture
def born_digital_pii_pdf() -> bytes:
    line = f"Aanvrager BSN {PII_BSN} IBAN {PII_IBAN} email {PII_EMAIL} einde."
    return _pdf(lambda c: c.drawString(72, 800, line))
