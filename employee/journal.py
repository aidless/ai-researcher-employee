"""Append-only journal (jsonl + sha chain). Offline verifiable."""
from __future__ import annotations

import hashlib
import json
import os


def _entry_hash(prev: str, payload: dict) -> str:
    body = prev + json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(body.encode()).hexdigest()


def _tail_hash(log_path: str) -> str:
    """Last entry's hash, read from the end of the file (O(last line), not O(file))."""
    size = os.path.getsize(log_path)
    if size == 0:
        return "GENESIS"
    with open(log_path, "rb") as f:
        pos, buf = size, b""
        while pos > 0:
            step = min(4096, pos)
            pos -= step
            f.seek(pos)
            buf = f.read(step) + buf
            lines = [ln for ln in buf.split(b"\n") if ln.strip()]
            # >=2 non-empty lines means the last line's leading newline is inside buf
            if len(lines) >= 2 or pos == 0:
                if not lines:
                    return "GENESIS"
                try:
                    return json.loads(lines[-1].decode())["hash"]
                except (ValueError, KeyError):  # 崩溃留下的半行：拒绝在坏链后面追加
                    raise RuntimeError(f"journal tail is corrupt: {log_path}") from None
    return "GENESIS"


def append(log_path: str, kind: str, payload: dict) -> dict:
    prev = _tail_hash(log_path) if os.path.exists(log_path) else "GENESIS"
    entry = {"kind": kind, "payload": payload, "prev": prev}
    entry["hash"] = _entry_hash(prev, {"kind": kind, "payload": payload})
    os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)
    sep = b""
    if os.path.exists(log_path) and os.path.getsize(log_path) > 0:
        with open(log_path, "rb") as f:  # 上次写若在行尾被打断，先补换行，别把两行粘成一行
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":
                sep = b"\n"
    with open(log_path, "ab") as f:
        f.write(sep + (json.dumps(entry, ensure_ascii=False) + "\n").encode())
    return entry


def verify(log_path: str) -> tuple[bool, int]:
    """Replay the chain. Returns (ok, n_entries)."""
    prev = "GENESIS"
    n = 0
    with open(log_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
                kind, payload = entry["kind"], entry["payload"]
            except (ValueError, KeyError, TypeError):  # 半行/坏行 = 不可信，不抛异常
                return False, n
            if entry.get("prev") != prev:
                return False, n
            want = _entry_hash(prev, {"kind": kind, "payload": payload})
            if entry.get("hash") != want:
                return False, n
            prev = entry["hash"]
            n += 1
    return True, n
