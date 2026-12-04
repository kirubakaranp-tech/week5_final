from pathlib import Path

import chromadb
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

CHROMA_FOLDER = Path("chroma_db")
COLLECTION_NAME = "company_documents"

embedding_function = DefaultEmbeddingFunction()


def get_collection():
    client = chromadb.PersistentClient(path=str(CHROMA_FOLDER))
    return client.get_or_create_collection(COLLECTION_NAME, embedding_function=embedding_function)


def replace_chunks(source, chunks):
    collection = get_collection()
    collection.delete(where={"source": source})
    if not chunks:
        return

    ids = []
    texts = []
    metadatas = []
    for chunk in chunks:
        ids.append(chunk["id"])
        texts.append(chunk["text"])
        metadatas.append(chunk["metadata"])
    collection.add(ids=ids, documents=texts, metadatas=metadatas)


def delete_source(source):
    get_collection().delete(where={"source": source})


def mark_synced(source, synced_at):
    collection = get_collection()
    found = collection.get(where={"source": source}, include=["metadatas"])
    if not found["ids"]:
        return
    for metadata in found["metadatas"]:
        metadata["last_synced_at"] = synced_at
    collection.update(ids=found["ids"], metadatas=found["metadatas"])


def count_chunks(source=None):
    collection = get_collection()
    if source is None:
        return collection.count()
    found = collection.get(where={"source": source}, include=[])
    return len(found["ids"])
