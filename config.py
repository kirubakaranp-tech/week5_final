from pathlib import Path

import yaml

CONFIG_FILE = Path("config.yaml")
REQUIRED = ["data_folder", "chunk_size", "chunk_overlap", "roles", "default_roles", "file_roles"]


def load_config(path=CONFIG_FILE):
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"{path} not found. Run the commands from the project folder.")
    config = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    check_config(config)
    return config


def check_config(config):
    missing = [name for name in REQUIRED if name not in config]
    if missing:
        raise ValueError(f"Missing setting(s) in config.yaml: {', '.join(missing)}")
    if not 0 <= config["chunk_overlap"] < config["chunk_size"]:
        raise ValueError("chunk_overlap must be 0 or more and smaller than chunk_size")

    role_lists = {"default_roles": config["default_roles"], **(config["file_roles"] or {})}
    for name, roles in role_lists.items():
        unknown = [role for role in roles if role not in config["roles"]]
        if not roles or unknown:
            raise ValueError(f"Roles for {name} must be a non-empty list from {config['roles']}, got {roles}")


def allowed_roles_for(file_name, config):
    return list((config["file_roles"] or {}).get(file_name, config["default_roles"]))
