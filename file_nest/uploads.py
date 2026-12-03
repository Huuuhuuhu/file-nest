"""Assign names to upload intentions; Copyparty still owns transfer and deduplication."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

from starlette.exceptions import HTTPException

from .engine import safe_path
from .storage import account_root


def bind_target(store, data: Path, user_id: str, path: str, payload: dict) -> str | None:
    upload_id = payload.pop("uploadId", None)
    # Older clients retain the native resume protocol until refreshed.
    if upload_id is None:
        return None
    if not isinstance(upload_id, str) or not re.fullmatch(r"[a-f0-9-]{36}", upload_id):
        raise HTTPException(400, "上传任务无效，请重新选择文件")
    name = payload.get("name")
    if not isinstance(name, str) or not name or "/" in name or safe_path(name) != name:
        raise HTTPException(400, "文件名无效")
    if len(name.encode('utf-8')) > 240:
        raise HTTPException(400, "文件名过长，请缩短后上传")
    fingerprint = hashlib.sha256(json.dumps(
        [path, payload.get("size"), payload.get("lmod"), payload.get("hash")],
        ensure_ascii=True, separators=(',', ':'),
    ).encode()).hexdigest()
    old = store.one("SELECT * FROM upload_targets WHERE user_id=? AND id=?", (user_id, upload_id))
    if old:
        if old['fingerprint'] != fingerprint or name not in (old['original_name'], old['name']):
            raise HTTPException(409, "文件已变化，请重新添加上传任务")
        payload['name'] = old['name']
        store.db.execute("UPDATE upload_targets SET updated=? WHERE user_id=? AND id=?", (time.time(), user_id, upload_id))
        return upload_id
    root = account_root(data, user_id).resolve()
    directory = root / path
    if not directory.resolve().is_relative_to(root):
        raise HTTPException(400, "上传目录无效")
    reserved = {os.path.normcase(row['name']) for row in store.all(
        "SELECT name FROM upload_targets WHERE user_id=? AND path=? AND completed=0 AND updated>?",
        (user_id, path, time.time() - 30 * 86400),
    )}
    try:
        existing = {os.path.normcase(entry) for entry in os.listdir(directory)}
    except FileNotFoundError:
        raise HTTPException(404, "上传目录不存在")
    stem, extension = os.path.splitext(name)
    candidate = name
    for number in range(10000):
        if os.path.normcase(candidate) not in reserved and os.path.normcase(candidate) not in existing and os.path.normcase('.' + candidate + '.PARTIAL') not in existing:
            break
        candidate = f"{stem} ({number + 1}){extension}"
        if len(candidate.encode('utf-8')) > 255:
            raise HTTPException(400, "文件名过长，请缩短后上传")
    else:
        raise HTTPException(409, "同名文件过多，请更换文件名")
    store.db.execute(
        "INSERT INTO upload_targets (user_id,id,path,original_name,name,fingerprint,updated) VALUES (?,?,?,?,?,?,?)",
        (user_id, upload_id, path, name, candidate, fingerprint, time.time()),
    )
    payload['name'] = candidate
    return upload_id
