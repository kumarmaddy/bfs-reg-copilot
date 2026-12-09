"""The real backend: the local database, bge-m3 and the local generator."""

from __future__ import annotations

import contextlib
import os
from collections.abc import Sequence
from typing import Final

from bfs_reg_copilot.api.schemas import Citation
from bfs_reg_copilot.api.service import Backend
from bfs_reg_copilot.embed.ollama import EmbedError
from bfs_reg_copilot.gateway.types import GatewayError
from bfs_reg_copilot.rag.factory import build_baseline
from bfs_reg_copilot.store import db
from bfs_reg_copilot.store.db import Conn
from bfs_reg_copilot.store.loader import corpus_fingerprint

# Failures of something we depend on. A bug in our own code is not in this list on purpose:
# it should surface as a 500, not be hidden as "try again".
DEPENDENCY_ERRORS: tuple[type[Exception], ...] = (GatewayError, EmbedError, db.Error)

# What each failure is called in logs and metrics, so an operator can tell which dependency failed
# (finding F-11). Fixed names only: an error's own text is never used as a label.
DEPENDENCY_NAMES: dict[type[Exception], str] = {
    GatewayError: "generator",
    EmbedError: "embedding_model",
    db.Error: "database",
}

# rc-1 and rc-2 were measured with the output guard on, so the service runs with it on. Set
# BFS_GUARD=0 only for an experiment: the guard is what withholds uncited answers.
GUARD_ENV: Final = "BFS_GUARD"


def guard_enabled() -> bool:
    return os.environ.get(GUARD_ENV, "1") != "0"


class DbProvenanceSource:
    def __init__(self, conn: Conn) -> None:
        self._conn = conn

    def lookup(self, chunk_ids: Sequence[str]) -> dict[str, Citation]:
        if not chunk_ids:
            return {}
        cur = self._conn.cursor()
        cur.execute(
            "SELECT chunk_id, source_id, section_path, page_title, final_url, retrieved_at,"
            " date_modified, raw_sha256 FROM chunks WHERE chunk_id = ANY(%s)",
            (list(chunk_ids),),
        )
        rows = cur.fetchall()
        self._conn.rollback()  # end the read transaction; this object only reads
        return {
            str(r[0]): Citation(
                chunk_id=str(r[0]),
                source_id=str(r[1]),
                section_path=[str(p) for p in r[2]],
                page_title=str(r[3]),
                url=str(r[4]),
                retrieved_at=r[5],
                date_modified=None if r[6] is None else str(r[6]),
                raw_sha256=str(r[7]),
            )
            for r in rows
        }


def check_database(conn: Conn) -> None:
    """Ask the database something trivial, so a dead connection fails here and not in a question.

    Readiness runs this while holding the service lock, so it cannot interrupt a question. It
    ends its own transaction, so it leaves nothing open.
    """
    try:
        cur = conn.cursor()
        cur.execute("SELECT 1")
        cur.fetchall()
    finally:
        # A dead connection cannot roll back; the error worth reporting is the first one.
        with contextlib.suppress(db.Error):
            conn.rollback()


def build_backend() -> Backend:
    conn = db.connect()
    try:
        pipeline = build_baseline(conn, guard=guard_enabled())
        fingerprint = corpus_fingerprint(conn)
    except BaseException:
        conn.close()
        raise
    return Backend(
        pipeline=pipeline,
        provenance=DbProvenanceSource(conn),
        close=conn.close,
        corpus_fingerprint=fingerprint,
        check_database=lambda: check_database(conn),
    )
