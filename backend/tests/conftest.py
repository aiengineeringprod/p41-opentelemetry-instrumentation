"""Shared fixtures. Integration tests use a real PostgreSQL test database (TEST_DATABASE_URL).
Spans are captured by an in-memory exporter so tests can assert names, parents and attributes."""

import asyncio
import os

import asyncpg
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.contracts import Principal
from app.main import create_app
from app.telemetry import attach_memory_exporter

TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL", "postgresql+asyncpg://postgres@127.0.0.1:55465/p41_test",
)
KEYS = {
    "steward-key-0123456789abcdefghijklmnop": Principal(tenant_id="learning-lab", caller_id="local-steward", role="steward"),
    "operator-key-0123456789abcdefghijklmno": Principal(tenant_id="learning-lab", caller_id="local-operator", role="operator"),
    "reader-key-0123456789abcdefghijklmnopq": Principal(tenant_id="learning-lab", caller_id="local-reader", role="reader"),
    "partner-key-0123456789abcdefghijklmnopq": Principal(
        tenant_id="partner-tenant", caller_id="partner-engineer", role="operator"),
}
STEWARD = "steward-key-0123456789abcdefghijklmnop"
OPERATOR = "operator-key-0123456789abcdefghijklmno"
READER = "reader-key-0123456789abcdefghijklmnopq"
PARTNER = "partner-key-0123456789abcdefghijklmnopq"


@pytest.fixture(scope="session", autouse=True)
def _fresh_schema():
    """Drop the test tables once per session so idempotency keys and counts are deterministic."""
    dsn = TEST_DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://")

    async def drop() -> None:
        connection = await asyncpg.connect(dsn)
        try:
            await connection.execute(
                "DROP TABLE IF EXISTS run_audit_v1, run_spans_v1, side_effects_v1, runs_v1 CASCADE")
        finally:
            await connection.close()

    asyncio.run(drop())
    yield


@pytest.fixture(scope="session")
def memory_exporter():
    return attach_memory_exporter()


@pytest.fixture(autouse=True)
def _clear_spans(memory_exporter):
    memory_exporter.clear()
    yield


@pytest.fixture
def settings() -> Settings:
    return Settings(
        database_url=TEST_DATABASE_URL,
        auth_keys=KEYS,
        attempt_timeout_seconds=0.2,
        backoff_base_seconds=0.01,
    )


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def headers(key: str) -> dict[str, str]:
    return {"X-API-Key": key}
