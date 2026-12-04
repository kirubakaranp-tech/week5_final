from search.hybrid import hybrid_search
from search.indexes import by_score

MODEL_NAME = "cross-encoder/ms-marco-MiniLM-L-6-v2"
RETRIEVE = 20
KEEP = 5

cross_encoder = None


def get_model():
    global cross_encoder
    if cross_encoder is None:
        from sentence_transformers import CrossEncoder
        cross_encoder = CrossEncoder(MODEL_NAME)
    return cross_encoder


def rerank(query, chunks, keep=KEEP):
    if not chunks:
        return []
    pairs = []
    for chunk in chunks:
        pairs.append((query, chunk["text"]))
    scores = get_model().predict(pairs)

    reranked = []
    for number in range(len(chunks)):
        chunk = dict(chunks[number])
        chunk["score"] = float(scores[number])
        reranked.append(chunk)
    reranked.sort(key=by_score, reverse=True)
    return reranked[:keep]


def hybrid_rerank_search(query, keep=KEEP, retrieve=RETRIEVE, role=None):
    candidates = hybrid_search(query, k=retrieve, role=role)
    return rerank(query, candidates, keep)
