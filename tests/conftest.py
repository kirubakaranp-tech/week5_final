import shutil

import pytest

from config import load_config
from ingestion import registry, vector_store
from ingestion.ingest import ingest_all
from search import indexes, rerank
from tests.helpers import FakeCrossEncoder, FakeEmbedding


@pytest.fixture
def project(tmp_path, monkeypatch):
    shutil.copytree("data", tmp_path / "data")
    monkeypatch.setattr(registry, "REGISTRY_FILE", tmp_path / "index_registry.json")
    monkeypatch.setattr(vector_store, "CHROMA_FOLDER", tmp_path / "chroma_db")
    monkeypatch.setattr(vector_store, "embedding_function", FakeEmbedding())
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
