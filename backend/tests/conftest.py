"""Test configuration: isolated temporary database, demo (mock) LLM mode, BM25-only retrieval (no downloads)."""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

import pytest

_TMP = tempfile.mkdtemp(prefix="docagent-tests-")
os.environ.update({
    "LLM_PROVIDER": "mock",
    "GROQ_API_KEY": "",
    "RAG_EMBEDDINGS": "off",
    "DATA_DIR": _TMP,
    "DATABASE_URL": f"sqlite:///{Path(_TMP, 'test.db').as_posix()}",
    "DOCUMENT_RETENTION_HOURS": "0",
})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c


def wait_document(client, doc_id: str, timeout: float = 20) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        doc = client.get(f"/api/documents/{doc_id}").json()
        if doc["status"] != "processing":
            return doc
        time.sleep(0.1)
    raise AssertionError("document still processing")


def wait_run(client, run_id: str, timeout: float = 30) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        run = client.get(f"/api/runs/{run_id}").json()
        if run["status"] != "processing":
            return run
        time.sleep(0.1)
    raise AssertionError("run did not finish")


def last_assistant(client, conv_id: str) -> dict:
    conv = client.get(f"/api/conversations/{conv_id}").json()
    return [m for m in conv["messages"] if m["role"] == "assistant"][-1]
