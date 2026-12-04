from search.indexes import bm25_search, by_score, vector_search

RRF_K = 60
CANDIDATES = 20


def reciprocal_rank_fusion(result_lists, k):
    scores = {}
    chunks = {}
    for results in result_lists:
        rank = 0
        for chunk in results:
            rank = rank + 1
            chunk_id = chunk["id"]
            if chunk_id not in scores:
                scores[chunk_id] = 0.0
                chunks[chunk_id] = chunk
            scores[chunk_id] = scores[chunk_id] + 1 / (RRF_K + rank)

    fused = []
    for chunk_id in scores:
        chunk = dict(chunks[chunk_id])
        chunk["score"] = scores[chunk_id]
        fused.append(chunk)
    fused.sort(key=by_score, reverse=True)
    return fused[:k]


def hybrid_search(query, k=5, candidates=CANDIDATES, role=None):
    keyword_results = bm25_search(query, candidates, role)
    meaning_results = vector_search(query, candidates, role)
    return reciprocal_rank_fusion([keyword_results, meaning_results], k)
