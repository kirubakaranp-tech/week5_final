from search.indexes import bm25_search, vector_search

RRF_K = 60
CANDIDATES = 20


def reciprocal_rank_fusion(result_lists, k):
    scores = {}
    chunks = {}
    for results in result_lists:
        for rank, chunk in enumerate(results, start=1):
            scores[chunk["id"]] = scores.get(chunk["id"], 0.0) + 1 / (RRF_K + rank)
            chunks.setdefault(chunk["id"], chunk)
    best = sorted(scores, key=lambda chunk_id: scores[chunk_id], reverse=True)[:k]
    return [dict(chunks[chunk_id], score=scores[chunk_id]) for chunk_id in best]


def hybrid_search(query, k=5, candidates=CANDIDATES, role=None):
    return reciprocal_rank_fusion([bm25_search(query, candidates, role), vector_search(query, candidates, role)], k)
