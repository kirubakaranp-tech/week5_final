import os
import uuid

from dotenv import load_dotenv
from qdrant_client import QdrantClient, models

load_dotenv()

QDRANT_URL = os.getenv("QDRANT_URL", "http://localhost:6333")
COLLECTION_NAME = "company_documents"
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
VECTOR_SIZE = 384

client = None
embedding_model = None


def get_client():
    global client
    if client is None:
        client = QdrantClient(location=QDRANT_URL)
        if not client.collection_exists(COLLECTION_NAME):
            vectors = models.VectorParams(size=VECTOR_SIZE, distance=models.Distance.COSINE)
            client.create_collection(COLLECTION_NAME, vectors_config=vectors)
    return client


def embed(texts):
    global embedding_model
    if embedding_model is None:
        from sentence_transformers import SentenceTransformer
        embedding_model = SentenceTransformer(EMBEDDING_MODEL)
    return embedding_model.encode(texts).tolist()


def make_filter(source=None, role=None):
    conditions = []
    if source:
        conditions.append(models.FieldCondition(key="source", match=models.MatchValue(value=source)))
    if role:
        conditions.append(models.FieldCondition(key="allowed_roles", match=models.MatchValue(value=role)))
    if not conditions:
        return None
    return models.Filter(must=conditions)


def read_payload(payload):
    metadata = dict(payload)
    chunk_id = metadata.pop("chunk_id")
    text = metadata.pop("text")
    return chunk_id, text, metadata


def replace_chunks(source, chunks):
    delete_source(source)
    if not chunks:
        return

    texts = []
    for chunk in chunks:
        texts.append(chunk["text"])
    vectors = embed(texts)

    points = []
    for number in range(len(chunks)):
        chunk = chunks[number]
        payload = dict(chunk["metadata"])
        payload["chunk_id"] = chunk["id"]
        payload["text"] = chunk["text"]
        point_id = str(uuid.uuid5(uuid.NAMESPACE_URL, chunk["id"]))
        points.append(models.PointStruct(id=point_id, vector=vectors[number], payload=payload))
    get_client().upsert(COLLECTION_NAME, points=points)


def delete_source(source):
    selector = models.FilterSelector(filter=make_filter(source=source))
    get_client().delete(COLLECTION_NAME, points_selector=selector)


def mark_synced(source, synced_at):
    get_client().set_payload(COLLECTION_NAME, payload={"last_synced_at": synced_at}, points=make_filter(source=source))


def count_chunks(source=None):
    return get_client().count(COLLECTION_NAME, count_filter=make_filter(source=source), exact=True).count


def all_chunks():
    chunks = []
    offset = None
    while True:
        points, offset = get_client().scroll(COLLECTION_NAME, limit=256, offset=offset, with_payload=True)
        for point in points:
            chunks.append(read_payload(point.payload))
        if offset is None:
            return chunks


def search(query, k=5, role=None):
    vector = embed([query])[0]
    found = get_client().query_points(COLLECTION_NAME, query=vector, limit=k, query_filter=make_filter(role=role),
                                      with_payload=True)
    results = []
    for point in found.points:
        chunk_id, text, metadata = read_payload(point.payload)
        results.append((chunk_id, text, metadata, point.score))
    return results
