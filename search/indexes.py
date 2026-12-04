import re

from rank_bm25 import BM25Okapi

from ingestion import vector_store

STOPWORDS = {
    "a", "an", "and", "are", "about", "at", "be", "by", "can", "do", "does", "for", "from", "has", "have", "how",
    "i", "if", "in", "is", "it", "me", "my", "of", "on", "or", "say", "show", "the", "to", "was", "what", "when",
    "which", "who", "with",
}

bm25_model = None
bm25_chunks = []


def tokenize(text):
    words = re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", text.lower())
    tokens = []
    for word in words:
        if word not in STOPWORDS:
            tokens.append(word)
    return tokens


def allowed(chunk, role):
    if role is None:
        return True
    return role in chunk["metadata"].get("allowed_roles", [])


def make_chunk(chunk_id, text, metadata, score):
    return {"id": chunk_id, "text": text, "source": metadata["source"],
            "page_or_section": metadata["page_or_section"], "metadata": metadata, "score": score}


def by_score(chunk):
    return chunk["score"]


def load_chunks():
    found = vector_store.get_collection().get(include=["documents", "metadatas"])
    chunks = []
    for number in range(len(found["ids"])):
        chunks.append(make_chunk(found["ids"][number], found["documents"][number], found["metadatas"][number], 0.0))
    if not chunks:
        raise RuntimeError("The vector store is empty. Run python -m ingestion.ingest first.")
    return chunks


def build_bm25_index():
    global bm25_model, bm25_chunks
    bm25_chunks = load_chunks()
    tokenized = []
    for chunk in bm25_chunks:
        tokenized.append(tokenize(chunk["text"]))
    bm25_model = BM25Okapi(tokenized)


def reset_bm25_index():
    global bm25_model, bm25_chunks
    bm25_model = None
    bm25_chunks = []


def bm25_search(query, k=5, role=None):
    if bm25_model is None:
        build_bm25_index()
    scores = bm25_model.get_scores(tokenize(query))

    results = []
    for number in range(len(scores)):
        chunk = bm25_chunks[number]
        if scores[number] > 0 and allowed(chunk, role):
            result = dict(chunk)
            result["score"] = float(scores[number])
            results.append(result)
    results.sort(key=by_score, reverse=True)
    return results[:k]


def vector_search(query, k=5, role=None):
    collection = vector_store.get_collection()
    count = collection.count()
    if count == 0:
        raise RuntimeError("The vector store is empty. Run python -m ingestion.ingest first.")

    where = None
    if role:
        where = {"allowed_roles": {"$contains": role}}
    found = collection.query(query_texts=[query], n_results=min(k, count), where=where,
                             include=["documents", "metadatas", "distances"])

    results = []
    for number in range(len(found["ids"][0])):
        results.append(make_chunk(found["ids"][0][number], found["documents"][0][number],
                                  found["metadatas"][0][number], 1 - found["distances"][0][number]))
    return results
