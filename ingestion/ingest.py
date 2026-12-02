import time
from datetime import datetime
from pathlib import Path

from config import allowed_roles_for, load_config
from ingestion import registry, vector_store
from ingestion.chunking import split_into_chunks
from ingestion.loaders import SUPPORTED_TYPES, created_date, load_document


def find_documents(folder):
    return sorted(path for path in Path(folder).iterdir()
                  if path.is_file() and path.suffix.lower() in SUPPORTED_TYPES and not path.name.startswith(("~$", ".")))


def make_chunks(path, config, synced_at):
    items = load_document(path)
    created = created_date(path)
    roles = allowed_roles_for(path.name, config)
    chunks = []
    for item in items:
        for text in split_into_chunks(item["text"], config["chunk_size"], config["chunk_overlap"]):
            number = len(chunks) + 1
            chunks.append({
                "id": f"{path.name}-{number}",
                "text": text,
                "metadata": {
                    "source": item["source"],
                    "page_or_section": item["page_or_section"],
                    "method": item["method"],
                    "file_type": path.suffix.lower().lstrip("."),
                    "created": created,
                    "last_synced_at": synced_at,
                    "allowed_roles": roles,
                    "chunk": number,
                },
            })
    ocr_pages = [item["page_or_section"] for item in items if item["method"] == "ocr"]
    return chunks, ocr_pages, created


def change_reason(path, entry, digest, config):
    if entry is None:
        return "new file"
    if entry["sha256"] != digest:
        return "content changed"
    if entry["allowed_roles"] != allowed_roles_for(path.name, config):
        return "allowed roles changed"
    if [entry["chunk_size"], entry["chunk_overlap"]] != [config["chunk_size"], config["chunk_overlap"]]:
        return "chunk settings changed"
    if vector_store.count_chunks(path.name) == 0:
        return "missing from the vector store"
    return None


def plural(count, word):
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def summary_line(result):
    parts = []
    if result["new"]:
        parts.append(f"indexed {plural(result['new'], 'file')}, {plural(result['new_chunks'], 'chunk')}")
    if result["changed"]:
        parts.append(f"re-indexed {plural(result['changed'], 'file')} ({plural(result['changed_chunks'], 'chunk')})")
    if result["unchanged"]:
        parts.append(f"{result['unchanged']} unchanged -> skipped")
    if result["removed"]:
        parts.append(f"removed {plural(result['removed'], 'file')}")
    return "; ".join(parts) or "no documents found"


def ingest_all(config=None):
    config = config or load_config()
    start = time.perf_counter()
    synced_at = datetime.now().isoformat(timespec="seconds")
    entries = registry.load_registry()
    paths = find_documents(config["data_folder"])
    files = []

    for path in paths:
        digest = registry.file_hash(path)
        entry = entries.get(path.name)
        reason = change_reason(path, entry, digest, config)

        if reason is None:
            vector_store.mark_synced(path.name, synced_at)
            entry["last_synced_at"] = synced_at
            files.append({"file": path.name, "status": "unchanged", "reason": "same sha256", "chunks": entry["chunks"]})
        else:
            chunks, ocr_pages, created = make_chunks(path, config, synced_at)
            vector_store.replace_chunks(path.name, chunks)
            entries[path.name] = {
                "sha256": digest,
                "chunks": len(chunks),
                "created": created,
                "allowed_roles": allowed_roles_for(path.name, config),
                "chunk_size": config["chunk_size"],
                "chunk_overlap": config["chunk_overlap"],
                "ocr_pages": ocr_pages,
                "indexed_at": synced_at,
                "last_synced_at": synced_at,
            }
            files.append({"file": path.name, "status": "new" if entry is None else "changed", "reason": reason,
                          "chunks": len(chunks), "ocr_pages": ocr_pages})
        registry.save_registry(entries)

    present = {path.name for path in paths}
    for name in sorted(set(entries) - present):
        vector_store.delete_source(name)
        del entries[name]
        files.append({"file": name, "status": "removed", "reason": "file deleted", "chunks": 0})
        registry.save_registry(entries)

    result = {
        "files": files,
        "new": sum(1 for file in files if file["status"] == "new"),
        "changed": sum(1 for file in files if file["status"] == "changed"),
        "unchanged": sum(1 for file in files if file["status"] == "unchanged"),
        "removed": sum(1 for file in files if file["status"] == "removed"),
        "new_chunks": sum(file["chunks"] for file in files if file["status"] == "new"),
        "changed_chunks": sum(file["chunks"] for file in files if file["status"] == "changed"),
        "chunks_in_store": vector_store.count_chunks(),
        "synced_at": synced_at,
        "seconds": round(time.perf_counter() - start, 1),
    }
    result["summary"] = summary_line(result)
    return result


def describe(file):
    if file["status"] == "unchanged":
        return "skipped (same sha256)"
    if file["status"] == "removed":
        return "chunks deleted (file no longer in the data folder)"
    detail = f"indexed {plural(file['chunks'], 'chunk')} ({file['reason']})"
    if file.get("ocr_pages"):
        detail += f", OCR used for {', '.join(file['ocr_pages'])}"
    return detail


def print_result(result):
    for file in result["files"]:
        print(f"  {file['file']:<26} {file['status']:<10} {describe(file)}")
    print(f"\nRun summary: {result['summary']}")
    print(f"Chunks in the vector store: {result['chunks_in_store']} | Time: {result['seconds']} s")


def main():
    config = load_config()
    print(f"Ingesting {config['data_folder']}/ ...")
    print_result(ingest_all(config))


if __name__ == "__main__":
    main()
