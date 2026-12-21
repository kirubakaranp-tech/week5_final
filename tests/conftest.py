import shutil

import pytest

from config import load_config
from ingestion import registry, vector_store
from ingestion.ingest import ingest_all
from search import indexes, rerank
from tests.helpers import FakeCrossEncoder, fake_embed


@pytest.fixture
def project(tmp_path, monkeypatch):
    shutil.copytree("data", tmp_path / "data")
    monkeypatch.setattr(registry, "REGISTRY_FILE", tmp_path / "index_registry.json")
    monkeypatch.setattr(vector_store, "QDRANT_URL", ":memory:")
    monkeypatch.setattr(vector_store, "VECTOR_SIZE", 3)
    monkeypatch.setattr(vector_store, "client", None)
    monkeypatch.setattr(vector_store, "embed", fake_embed)
    config = load_config()
    config["data_folder"] = str(tmp_path / "data")
    return config


@pytest.fixture
def indexed(project, monkeypatch):
    ingest_all(project)
    indexes.reset_bm25_index()
    monkeypatch.setattr(rerank, "cross_encoder", FakeCrossEncoder())
    yield project
    indexes.reset_bm25_index()
