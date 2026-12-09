"""Readiness that asks the database, and one retry after a connection went stale.

Fake pipelines and a fake connection: no database, no model, no network.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from bfs_reg_copilot.api.app import create_app
from bfs_reg_copilot.api.backend import check_database
from bfs_reg_copilot.api.schemas import Citation
from bfs_reg_copilot.api.service import AnswerService, Backend
from bfs_reg_copilot.eval.types import PipelineAnswer
from bfs_reg_copilot.gateway.types import GatewayError, Usage
from bfs_reg_copilot.store import db

CHUNK = "A-OSFI-E23:aaaaaaaaaaaa:s001:c001"
ASK = {"question": "What does E-23 say about inventories?"}


class Provenance:
    def lookup(self, chunk_ids: Sequence[str]) -> dict[str, Citation]:
        return {
            c: Citation(
                chunk_id=c,
                source_id="A-OSFI-E23",
                section_path=["E-23"],
                page_title="Guideline E-23",
                url="https://example.test/e23",
                retrieved_at=datetime(2026, 11, 1, tzinfo=UTC),
                date_modified=None,
                raw_sha256="a" * 64,
            )
            for c in chunk_ids
        }


class World:
    """One shared state for the fake backend, so a rebuilt backend sees the same database."""

    def __init__(self) -> None:
        self.database_up = True
        self.stale = False  # the connection we hold is dead, a fresh one would work
        self.builds = 0
        self.model_calls = 0
        self.fail_after_model = False
        self.ping_calls = 0


class Pipeline:
    def __init__(self, world: World, connection_is_stale: bool) -> None:
        self.world = world
        self.stale = connection_is_stale
        self.usage = Usage()

    def answer(self, question: str) -> PipelineAnswer:
        if self.stale or not self.world.database_up:
            raise db.Error("connection lost")
        self.usage.calls += 1
        self.world.model_calls += 1
        if self.world.fail_after_model:
            raise db.Error("lost while looking up citations")
        return PipelineAnswer(
            text="An answer.", refused=False, cited_chunks=(CHUNK,), retrieved_chunks=(CHUNK,)
        )

    def check_ready(self) -> None:
        return None


def _client(world: World) -> TestClient:
    def factory() -> Backend:
        world.builds += 1
        if not world.database_up:
            raise db.Error("cannot connect")
        pipeline = Pipeline(world, connection_is_stale=world.stale)
        world.stale = False  # a fresh connection replaces the dead one

        def ping() -> None:
            world.ping_calls += 1
            if pipeline.stale or not world.database_up:
                raise db.Error("connection lost")

        return Backend(pipeline, Provenance(), lambda: None, "663:abc", ping)

    service = AnswerService(
        factory,
        (GatewayError, db.Error),
        lock_timeout_s=5.0,
        ready_wait_s=0.05,
        dependency_names={GatewayError: "generator", db.Error: "database"},
    )
    return TestClient(create_app(service), raise_server_exceptions=False)


# ---------------------------------------------------------------------------- readiness


def test_readiness_asks_the_database_on_every_check() -> None:
    world = World()
    client = _client(world)
    assert client.get("/ready").status_code == 200
    assert client.get("/ready").status_code == 200
    assert world.ping_calls == 2


def test_readiness_notices_a_database_that_went_away_after_the_connection_was_open() -> None:
    world = World()
    client = _client(world)
    assert client.get("/ready").status_code == 200
    world.database_up = False
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json()["detail"] == "A dependency is unavailable."
    text = client.get("/metrics").text
    assert 'bfs_dependency_failures_total{dependency="database"} 1' in text
    assert "bfs_last_ready_ok 0" in text


def test_readiness_recovers_when_the_database_comes_back() -> None:
    world = World()
    client = _client(world)
    client.get("/ready")
    world.database_up = False
    assert client.get("/ready").status_code == 503
    world.database_up = True
    assert client.get("/ready").status_code == 200
    assert "bfs_last_ready_ok 1" in client.get("/metrics").text


class FakeCursor:
    def __init__(self, conn: FakeConn) -> None:
        self.conn = conn

    def execute(self, sql: str, params: Any = None) -> None:
        self.conn.statements.append(sql)
        if self.conn.dead:
            raise db.Error("server closed the connection")

    def fetchall(self) -> list[tuple[int]]:
        return [(1,)]


class FakeConn:
    def __init__(self, dead: bool = False) -> None:
        self.dead = dead
        self.statements: list[str] = []
        self.rollbacks = 0

    def cursor(self) -> FakeCursor:
        return FakeCursor(self)

    def rollback(self) -> None:
        self.rollbacks += 1
        if self.dead:
            raise db.Error("cannot roll back a dead connection")


def test_the_database_check_runs_one_trivial_query_and_leaves_no_transaction_open() -> None:
    conn = FakeConn()
    check_database(conn)
    assert conn.statements == ["SELECT 1"]
    assert conn.rollbacks == 1


def test_the_database_check_reports_the_first_error_not_the_cleanup_error() -> None:
    conn = FakeConn(dead=True)
    with pytest.raises(db.Error, match="server closed the connection"):
        check_database(conn)


# ---------------------------------------------------------------------------- one retry


def test_a_stale_connection_is_retried_once_and_the_caller_never_sees_it() -> None:
    world = World()
    world.stale = True  # the very first connection we build is dead
    client = _client(world)
    response = client.post("/ask", json=ASK)
    assert response.status_code == 200
    assert world.builds == 2  # the dead one, then a fresh one
    assert world.model_calls == 1  # one answer was paid for, not two
    assert 'bfs_dependency_failures_total{dependency="database"} 0' in client.get("/metrics").text


def test_a_database_that_is_really_down_fails_after_one_retry_not_forever() -> None:
    world = World()
    client = _client(world)
    assert client.post("/ask", json=ASK).status_code == 200
    world.database_up = False
    builds_before = world.builds
    response = client.post("/ask", json=ASK)
    assert response.status_code == 503
    assert world.builds - builds_before <= 2  # the retry builds once, then gives up
    assert 'bfs_dependency_failures_total{dependency="database"} 1' in client.get("/metrics").text


def test_a_failure_after_the_model_was_called_is_never_retried() -> None:
    world = World()
    world.fail_after_model = True
    client = _client(world)
    assert client.post("/ask", json=ASK).status_code == 503
    assert world.model_calls == 1  # a retry would have paid for a second answer
    assert world.builds == 1


def test_a_generator_failure_is_never_retried() -> None:
    world = World()

    class Down(Pipeline):
        def answer(self, question: str) -> PipelineAnswer:
            world.model_calls += 1
            raise GatewayError("model down")

    def factory() -> Backend:
        world.builds += 1
        return Backend(Down(world, False), Provenance(), lambda: None)

    service = AnswerService(
        factory, (GatewayError, db.Error), dependency_names={GatewayError: "generator"}
    )
    client = TestClient(create_app(service), raise_server_exceptions=False)
    assert client.post("/ask", json=ASK).status_code == 503
    assert world.model_calls == 1
    assert world.builds == 1


def test_a_pipeline_that_keeps_no_totals_is_not_retried() -> None:
    attempts: list[int] = []

    class Bare:
        def answer(self, question: str) -> PipelineAnswer:
            attempts.append(1)
            raise db.Error("connection lost")

        def check_ready(self) -> None:
            return None

    service = AnswerService(
        lambda: Backend(Bare(), Provenance(), lambda: None),
        (db.Error,),
        dependency_names={db.Error: "database"},
    )
    client = TestClient(create_app(service), raise_server_exceptions=False)
    assert client.post("/ask", json=ASK).status_code == 503
    assert len(attempts) == 1
