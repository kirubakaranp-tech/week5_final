import pytest

from evaluation import compare_search
from ingestion.ingest import ingest_all
from search import hybrid, indexes, rerank
from search.hybrid import hybrid_search, reciprocal_rank_fusion
from search.indexes import bm25_search, tokenize, vector_search
from search.rerank import hybrid_rerank_search
from tests.helpers import FakeCrossEncoder, needs_ocr


@pytest.fixture
def indexed(project, tmp_path, monkeypatch):
    ingest_all(project)
    indexes.reset_bm25_index()
    monkeypatch.setattr(rerank, "_model", FakeCrossEncoder())
    monkeypatch.setattr(compare_search, "RESULTS_FILE", tmp_path / "search_comparison.md")
    yield project
    indexes.reset_bm25_index()


def chunk(chunk_id):
    return {"id": chunk_id, "text": chunk_id, "source": "x", "page_or_section": "y", "metadata": {}, "score": 0}


def test_tokenize_keeps_codes_and_drops_small_words():
    assert tokenize("What is policy HR-LV-01 about?") == ["policy", "hr-lv-01"]
    assert tokenize("Show leave request LR-1042 for E017") == ["leave", "request", "lr-1042", "e017"]


def test_rrf_puts_chunks_found_by_both_lists_first():
    fused = reciprocal_rank_fusion([[chunk("a"), chunk("b")], [chunk("c"), chunk("b")]], k=3)
    assert [item["id"] for item in fused] == ["b", "a", "c"]
    assert fused[0]["score"] == pytest.approx(1 / 62 + 1 / 62)
    assert fused[1]["score"] == pytest.approx(1 / 61)


def test_rrf_keeps_only_k():
    assert len(reciprocal_rank_fusion([[chunk(str(number)) for number in range(10)]], k=4)) == 4


def test_an_empty_store_gives_a_clear_message(project):
    indexes.reset_bm25_index()
    with pytest.raises(RuntimeError, match="Run python -m ingestion.ingest first"):
        bm25_search("HR-LV-01")
    with pytest.raises(RuntimeError, match="Run python -m ingestion.ingest first"):
        vector_search("HR-LV-01")


@needs_ocr
def test_bm25_finds_exact_codes_first(indexed):
    assert "LR-1042" in bm25_search("Show leave request LR-1042", 1)[0]["text"]
    assert bm25_search("What is extension 4357 for?", 1)[0]["page_or_section"] == "page 3"
    assert bm25_search("what is the", 5) == []


@needs_ocr
def test_hybrid_merges_both_lists(indexed, monkeypatch):
    seen = []
    real_bm25, real_vector = hybrid.bm25_search, hybrid.vector_search
    monkeypatch.setattr(hybrid, "bm25_search", lambda query, k: seen.append(("bm25", k)) or real_bm25(query, k))
    monkeypatch.setattr(hybrid, "vector_search", lambda query, k: seen.append(("vector", k)) or real_vector(query, k))
    results = hybrid_search("leave request LR-1042", k=5)
    assert seen == [("bm25", 20), ("vector", 20)]
    assert len(results) == 5
    assert "LR-1042" in results[0]["text"]


@needs_ocr
def test_reranker_takes_20_and_keeps_5(indexed, monkeypatch):
    sizes = []
    real_rerank = rerank.rerank
    monkeypatch.setattr(rerank, "rerank", lambda query, chunks, keep: sizes.append(len(chunks)) or real_rerank(query, chunks, keep))
    results = hybrid_rerank_search("remote work from home")
    assert sizes == [20]
    assert len(results) == 5
    assert [item["score"] for item in results] == sorted((item["score"] for item in results), reverse=True)


def test_rerank_of_nothing_is_nothing():
    assert rerank.rerank("question", []) == []


@needs_ocr
def test_compare_reports_the_4_methods(indexed, capsys):
    totals = compare_search.main()
    assert list(totals) == ["BM25", "Vector", "Hybrid", "Hybrid + rerank"]
    assert totals["BM25"] == 6
    output = capsys.readouterr().out
    assert "Hit rate @3: BM25 6/10 | Vector " in output
    report = compare_search.RESULTS_FILE.read_text(encoding="utf-8")
    assert report.count("| code |") == 5 and report.count("| meaning |") == 5
