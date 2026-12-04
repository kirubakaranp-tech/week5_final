import hashlib
import json
from pathlib import Path

REGISTRY_FILE = Path("index_registry.json")


def file_hash(path):
    content = Path(path).read_bytes()
    return hashlib.sha256(content).hexdigest()


def load_registry():
    if not REGISTRY_FILE.exists():
        return {}
    with open(REGISTRY_FILE, encoding="utf-8") as file:
        return json.load(file)


def save_registry(registry):
    with open(REGISTRY_FILE, "w", encoding="utf-8") as file:
        json.dump(registry, file, indent=2)
