"""Encrypted private state. Requires cryptography and a dedicated Fernet key."""
import json
import os
import tempfile
from pathlib import Path
from cryptography.fernet import Fernet

def cipher():
    return Fernet(os.environ["STOCK_MONITOR_STATE_KEY"].encode("ascii"))

def load(path):
    path = Path(path)
    if not path.exists():
        return {"recipients": [], "rules": [], "notifications": {}}
    data = json.loads(cipher().decrypt(path.read_bytes()))
    if not isinstance(data, dict):
        raise ValueError("Invalid private state")
    return data

def save(path, data):
    path = Path(path)
    payload = cipher().encrypt(json.dumps(data, allow_nan=False).encode("utf-8"))
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(payload)
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
