import hashlib
import json
from pathlib import Path

REGISTRY_FILE = Path("index_registry.json")


def file_hash(path):
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_registry():
    if REGISTRY_FILE.exists():
        return json.loads(REGISTRY_FILE.read_text(encoding="utf-8"))
    return {}


def save_registry(registry):
    REGISTRY_FILE.write_text(json.dumps(registry, indent=2), encoding="utf-8")
