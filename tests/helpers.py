import chromadb
import pytest

from ingestion import loaders


class FakeEmbedding(chromadb.EmbeddingFunction):
    def __init__(self):
        pass

    def __call__(self, input):
        return [[float(len(text) % 11), float(text.lower().count("leave")), 1.0] for text in input]

    @staticmethod
    def name():
        return "fake"

    def get_config(self):
        return {}

    @staticmethod
    def build_from_config(config):
        return FakeEmbedding()


def tesseract_installed():
    try:
        loaders.pytesseract.get_tesseract_version()
        return True
    except loaders.pytesseract.TesseractNotFoundError:
        return False


needs_ocr = pytest.mark.skipif(not tesseract_installed(), reason="Tesseract is not installed (set TESSERACT_CMD in .env)")


class FakeCrossEncoder:
    def predict(self, pairs):
        scores = []
        for query, text in pairs:
            query_words = set(query.lower().split())
            scores.append(sum(1 for word in text.lower().split() if word in query_words))
        return scores


def database_reachable():
    from database.sql_tools import connect_readonly
    try:
        with connect_readonly():
            return True
    except Exception:
        return False


needs_db = pytest.mark.skipif(not database_reachable(), reason="PostgreSQL is not reachable (run python -m database.setup_db)")
