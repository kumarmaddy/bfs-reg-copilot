"""What is running, for the status page and the metrics. Static facts only; no database access."""

from __future__ import annotations

import os

from bfs_reg_copilot.api.backend import guard_enabled
from bfs_reg_copilot.embed.models import BGE_M3
from bfs_reg_copilot.gateway.select import generator_label
from bfs_reg_copilot.ingest.chunking import CHUNKER_VERSION
from bfs_reg_copilot.rag.factory import DEFAULT_GENERATOR
from bfs_reg_copilot.rag.prompt import PROMPT_VERSION

RELEASE_ENV = "BFS_RELEASE"


def runtime_info() -> dict[str, str]:
    return {
        "release": os.environ.get(RELEASE_ENV, "dev"),
        "generator": generator_label(DEFAULT_GENERATOR),
        "embedding_model": BGE_M3.name,
        "prompt_version": PROMPT_VERSION,
        "chunker_version": CHUNKER_VERSION,
        "guard": "on" if guard_enabled() else "off",
    }
