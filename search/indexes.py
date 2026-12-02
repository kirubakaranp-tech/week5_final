import re

from rank_bm25 import BM25Okapi

from ingestion import vector_store

STOPWORDS = {
    "a", "an", "and", "are", "about", "at", "be", "by", "can", "do", "does", "for", "from", "has", "have", "how",
    "i", "if", "in", "is", "it", "me", "my", "of", "on", "or", "say", "show", "the", "to", "was", "what", "when",
    "which", "who", "with",
}

_bm25_index = None


def tokenize(text):
    words = re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", text.lower())
    return [word for word in words if word not in STOPWORDS]


def make_chunk(chunk_id, text, metadata, score):
    return {"id": chunk_id, "text": text, "source": metadata["source"],
            "page_or_section": metadata["page_or_section"], "metadata": metadata, "score": score}


def load_chunks():
    found = vector_store.get_collection().get(include=["documents", "metadatas"])
    chunks = [make_chunk(chunk_id, text, metadata, 0.0)
              for chunk_id, text, metadata in zip(found["ids"], found["documents"], found["metadatas"])]
    if not chunks:
        raise RuntimeError("The vector store is empty. Run python -m ingestion.ingest first.")
    return chunks


class BM25Index:
    def __init__(self, chunks):
        self.chunks = chunks
        self.bm25 = BM25Okapi([tokenize(chunk["text"]) for chunk in chunks])

    def search(self, query, k):
        scores = self.bm25.get_scores(tokenize(query))
        order = sorted(range(len(scores)), key=lambda index: scores[index], reverse=True)
        return [dict(self.chunks[index], score=float(scores[index])) for index in order[:k] if scores[index] > 0]


def reset_bm25_index():
    global _bm25_index
    _bm25_index = None


def bm25_search(query, k=5):
    global _bm25_index
    if _bm25_index is None:
        _bm25_index = BM25Index(load_chunks())
    return _bm25_index.search(query, k)


def vector_search(query, k=5):
    collection = vector_store.get_collection()
    count = collection.count()
    if count == 0:
        raise RuntimeError("The vector store is empty. Run python -m ingestion.ingest first.")
    found = collection.query(query_texts=[query], n_results=min(k, count),
                             include=["documents", "metadatas", "distances"])
    return [make_chunk(chunk_id, text, metadata, 1 - distance)
            for chunk_id, text, metadata, distance in
            zip(found["ids"][0], found["documents"][0], found["metadatas"][0], found["distances"][0])]
