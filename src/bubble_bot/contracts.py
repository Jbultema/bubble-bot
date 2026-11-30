"""Small, strict public-evidence contracts shared by research and the dashboard."""

import hashlib
import json
import math
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import pandas as pd

AUTHORITY = {"advisory": True, "execution": False, "position_sizing": False, "risk_constraint": False}


def now():
    return datetime.now(UTC).isoformat()


def stamp(value):
    result = pd.Timestamp(value)
    if pd.isna(result) or result.tzinfo is None:
        raise ValueError("An explicit timezone is required")
    return result.tz_convert("UTC")


def finite(value):
    return isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def key(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n")
    temporary.replace(path)


def safe_url(value):
    parts = urlsplit(value)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise ValueError("Public evidence requires an HTTPS source without credentials")
    return value


def verify_run(folder):
    folder = Path(folder).resolve()
    meta = json.loads((folder / "manifest.json").read_text())
    if meta.get("authority") != AUTHORITY or not meta.get("artifacts"):
        raise ValueError("Invalid advisory manifest")
    for name, expected in meta["artifacts"].items():
        path = (folder / name).resolve()
        if not path.is_relative_to(folder) or not path.is_file() or digest(path) != expected:
            raise ValueError("Run evidence integrity failure: " + name)
    state = json.loads((folder / "state.json").read_text())
    if state.get("authority") != AUTHORITY or state.get("producer") != "bubble-bot":
        raise ValueError("Bubble Bot has no portfolio authority")
    return state
