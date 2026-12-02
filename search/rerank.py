from search.hybrid import hybrid_search

MODEL_NAME = "cross-encoder/ms-marco-MiniLM-L-6-v2"
RETRIEVE = 20
KEEP = 5

_model = None


def get_model():
    global _model
    if _model is None:
        from sentence_transformers import CrossEncoder
        _model = CrossEncoder(MODEL_NAME)
    return _model


def rerank(query, chunks, keep=KEEP):
    if not chunks:
        return []
    scores = get_model().predict([(query, chunk["text"]) for chunk in chunks])
    order = sorted(range(len(chunks)), key=lambda index: scores[index], reverse=True)
    return [dict(chunks[index], score=float(scores[index])) for index in order[:keep]]


def hybrid_rerank_search(query, keep=KEEP, retrieve=RETRIEVE, role=None):
    return rerank(query, hybrid_search(query, k=retrieve, role=role), keep)
