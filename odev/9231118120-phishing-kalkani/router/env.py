"""Tiny .env loader (no dependency on python-dotenv).

Looks for `.env` in this submission folder first, then in the repo root.
Real environment variables always win over file values. Values are never
printed or logged.
"""

from __future__ import annotations

import os
from pathlib import Path

SUBMISSION_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = SUBMISSION_DIR.parent.parent
ENV_FILES = (SUBMISSION_DIR / ".env", REPO_ROOT / ".env")

# Accepted names for the OpenRouter key (first match wins, case-insensitive).
KEY_NAMES = ("OPENROUTER_API_KEY", "OPEN_ROUTER_KEY", "OPENROUTER_KEY")


def _parse(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return out
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.lower().startswith("export "):
            line = line[7:]
        k, v = line.split("=", 1)
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        out[k.strip().upper()] = v
    return out


def load_config() -> dict[str, str]:
    cfg: dict[str, str] = {}
    for path in reversed(ENV_FILES):  # submission .env overrides repo-root .env
        cfg.update(_parse(path))
    for k, v in os.environ.items():
        cfg[k.upper()] = v
    return cfg


def get_api_key(cfg: dict[str, str] | None = None) -> str | None:
    cfg = cfg if cfg is not None else load_config()
    for name in KEY_NAMES:
        val = cfg.get(name, "").strip()
        if val and not val.startswith("your_"):
            return val
    return None
