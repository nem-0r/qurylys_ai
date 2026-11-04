"""Integration fixtures: a throwaway Postgres database migrated with Alembic."""

import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import pymupdf
import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from qurylys.api.deps import get_enqueuer, get_storage
from qurylys.api.main import app
from qurylys.core.config import get_settings
from qurylys.db.session import get_db
from qurylys.storage import LocalStorage

BACKEND = Path(__file__).resolve().parents[2]
# Override per agent/CI job to avoid concurrent runs dropping each other's database.
TEST_DB = os.environ.get("QURYLYS_TEST_DB", "qurylys_test")


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    base = make_url(get_settings().database_url)
    admin = create_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)"))
        conn.execute(text(f"CREATE DATABASE {TEST_DB}"))
    url = base.set(database=TEST_DB)
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.set_main_option(
        "sqlalchemy.url", url.render_as_string(hide_password=False).replace("%", "%%")
    )
    command.upgrade(cfg, "head")
    eng = create_engine(url)
    yield eng
    eng.dispose()
    with admin.connect() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)"))
    admin.dispose()


@pytest.fixture
def session_factory(engine: Engine) -> Iterator[sessionmaker[Session]]:
    with engine.begin() as conn:
        # throwaway DB: bypass the research TRUNCATE guards (superuser only)
        conn.execute(text("SET LOCAL session_replication_role = replica"))
        conn.execute(
            text(
                "TRUNCATE project, document, document_page, processing_job, job_attempt, job_stage,"
                " extraction_run, extracted_field, field_evidence, field_review,"
                " idempotency_record CASCADE"
            )
        )
    yield sessionmaker(bind=engine, expire_on_commit=False)


@pytest.fixture
def storage(tmp_path: Path) -> LocalStorage:
    return LocalStorage(tmp_path / "storage")


class RecordingEnqueuer:
    def __init__(self) -> None:
        self.calls: list[uuid.UUID] = []
        self.fail = False

    def __call__(self, job_id: uuid.UUID) -> None:
        if self.fail:
            raise ConnectionError("broker down")
        self.calls.append(job_id)


@pytest.fixture
def enqueuer() -> RecordingEnqueuer:
    return RecordingEnqueuer()


@pytest.fixture
def client(
    session_factory: sessionmaker[Session], storage: LocalStorage, enqueuer: RecordingEnqueuer
) -> Iterator[TestClient]:
    def _db() -> Iterator[Session]:
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_storage] = lambda: storage
    app.dependency_overrides[get_enqueuer] = lambda: enqueuer
    yield TestClient(app)
    app.dependency_overrides.clear()


def make_pdf(text_content: str = "hello") -> bytes:
    doc = pymupdf.open()  # type: ignore[no-untyped-call]
    doc.new_page(width=595, height=842).insert_text((72, 100), text_content)
    data: bytes = doc.tobytes()
    return data


@pytest.fixture
def project_id(client: TestClient) -> str:
    r = client.post("/api/v1/projects", json={"name": "ЖК Нурлы"})
    assert r.status_code == 201
    return str(r.json()["id"])
