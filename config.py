from pathlib import Path

import yaml

CONFIG_FILE = Path("config.yaml")
REQUIRED = ["data_folder", "chunk_size", "chunk_overlap", "roles", "default_roles", "file_roles"]


def load_config(path=CONFIG_FILE):
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"{path} not found. Run the commands from the project folder.")
    with open(path, encoding="utf-8") as file:
        config = yaml.safe_load(file) or {}
    check_config(config)
    return config


def check_roles(name, roles, known_roles):
    if not roles:
        raise ValueError(f"Roles for {name} must be a non-empty list from {known_roles}, got {roles}")
    for role in roles:
        if role not in known_roles:
            raise ValueError(f"Roles for {name} must be a non-empty list from {known_roles}, got {roles}")


def check_config(config):
    for name in REQUIRED:
        if name not in config:
            raise ValueError(f"Missing setting(s) in config.yaml: {name}")
    if config["chunk_overlap"] < 0 or config["chunk_overlap"] >= config["chunk_size"]:
        raise ValueError("chunk_overlap must be 0 or more and smaller than chunk_size")

    check_roles("default_roles", config["default_roles"], config["roles"])
    file_roles = config["file_roles"] or {}
    for file_name in file_roles:
        check_roles(file_name, file_roles[file_name], config["roles"])


def allowed_roles_for(file_name, config):
    file_roles = config["file_roles"] or {}
    if file_name in file_roles:
        return list(file_roles[file_name])
    return list(config["default_roles"])
