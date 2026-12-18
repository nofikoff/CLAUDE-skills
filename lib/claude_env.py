"""Credentials of the ~/.claude scripts: one untracked KEY=VALUE file, `.env` at the repo root.

The root `.gitignore` is a whitelist, so `.env` stays out of git without a rule of its own;
`.env.example` beside it lists the keys. A process environment variable wins over the file.
"""
import os
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


def read(path: Path = ENV_FILE) -> dict[str, str]:
    """Parse KEY=VALUE lines; a missing file is an empty mapping, since the environment may carry the keys."""
    values: dict[str, str] = {}
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return values
    for line in lines:
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip("\"'")
    return values


def get(key: str, path: Path = ENV_FILE) -> str:
    return (os.environ.get(key) or read(path).get(key, "")).strip()
