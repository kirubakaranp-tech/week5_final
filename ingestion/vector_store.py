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
    if chunks:
        collection.add(
            ids=[chunk["id"] for chunk in chunks],
            documents=[chunk["text"] for chunk in chunks],
            metadatas=[chunk["metadata"] for chunk in chunks],
        )


def delete_source(source):
    get_collection().delete(where={"source": source})


def mark_synced(source, synced_at):
    collection = get_collection()
    found = collection.get(where={"source": source}, include=["metadatas"])
    if found["ids"]:
        metadatas = [dict(metadata, last_synced_at=synced_at) for metadata in found["metadatas"]]
        collection.update(ids=found["ids"], metadatas=metadatas)


def count_chunks(source=None):
    collection = get_collection()
    if source is None:
        return collection.count()
    return len(collection.get(where={"source": source}, include=[])["ids"])
