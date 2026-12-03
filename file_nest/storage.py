"""Per-account file storage accounting and quota helpers."""
from __future__ import annotations

import asyncio
import time
import os
import shutil
import stat
from pathlib import Path


TYPE_GROUPS = (
    ("image", "图片", {".apng", ".avif", ".bmp", ".gif", ".jpeg", ".jpg", ".png", ".svg", ".webp"}),
    ("video", "视频", {".avi", ".m4v", ".mkv", ".mov", ".mp4", ".webm", ".wmv"}),
    ("audio", "音频", {".aac", ".flac", ".m4a", ".mp3", ".ogg", ".wav", ".wma"}),
    ("archive", "压缩包", {".7z", ".bz2", ".gz", ".rar", ".tar", ".tgz", ".xz", ".zip"}),
    ("document", "文档", {".csv", ".doc", ".docx", ".md", ".pdf", ".ppt", ".pptx", ".rtf", ".txt", ".xls", ".xlsx"}),
    ("code", "代码", {".c", ".cpp", ".css", ".go", ".html", ".java", ".js", ".json", ".py", ".rs", ".sh", ".sql", ".ts", ".tsx", ".vue", ".xml", ".yaml", ".yml"}),
    ("other", "其他", set()),
)
_EXTENSIONS = {extension: key for key, _label, extensions in TYPE_GROUPS for extension in extensions}


def account_root(data: Path, user_id: str) -> Path:
    return data / "files" if user_id == "owner" else data / "users" / user_id / "files"


def scan(data: Path, user_id: str, tracked: set[str]):
    breakdown = {k: {"key": k, "label": label, "bytes": 0, "files": 0} for k, label, _ in TYPE_GROUPS}
    credits = {}
    used = files = 0
    root = account_root(data, user_id)
    pending = [(root, "")]
    while pending:
        directory, prefix = pending.pop()
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    relative = prefix + entry.name
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            pending.append((entry.path, relative + "/"))
                            continue
                        info = entry.stat(follow_symlinks=False)
                    except FileNotFoundError:
                        continue
                    if not stat.S_ISREG(info.st_mode):
                        continue
                    size = info.st_size
                    key = _EXTENSIONS.get(os.path.splitext(entry.name)[1].lower(), "other")
                    breakdown[key]["bytes"] += size
                    breakdown[key]["files"] += 1
                    used += size
                    files += 1
                    target = relative
                    if entry.name.startswith(".") and entry.name.endswith(".PARTIAL"):
                        target = prefix + entry.name[1:-8]
                    if target in tracked:
                        credits[target] = credits.get(target, 0) + size
        except FileNotFoundError:
            continue
    try:
        disk = shutil.disk_usage(data)
        disk_info = {"total": disk.total, "used": disk.used, "free": disk.free, "simulated": False}
    except OSError:
        disk_info = {"total": None, "used": None, "free": None, "simulated": True}
    return {
        "used": used,
        "files": files,
        "breakdown": list(breakdown.values()),
        "disk": disk_info,
    }, credits


def quota_error(snapshot_value: dict, incoming: int) -> str | None:
    quota = snapshot_value["quota"]
    if quota > 0 and snapshot_value["used"] + incoming > quota:
        return f"存储空间不足：当前已使用 {snapshot_value['used']} 字节，设置上限为 {quota} 字节。"
    return None

class StorageCache:
    def __init__(self, data, store):
        self.data, self.store = data, store
        self.entries = {}
        self.flights = {}

    def invalidate(self, user_id):
        self.entries.pop(user_id, None)
        self.flights.pop(user_id, None)

    def reservations(self, user_id):
        return self.store.all("SELECT id,path,size FROM quota_reservations WHERE user_id=? AND expires>?",
                              (user_id, time.time()))

    async def get(self, user_id):
        while True:
            cached = self.entries.get(user_id)
            if cached and cached[0] > time.monotonic():
                return cached[1]
            task = self.flights.get(user_id)
            if task is None:
                tracked = {r["path"] for r in self.reservations(user_id)}
                task = asyncio.create_task(asyncio.to_thread(scan, self.data, user_id, tracked))
                self.flights[user_id] = task
            try:
                result = await asyncio.shield(task)
            except Exception:
                if self.flights.get(user_id) is task:
                    self.flights.pop(user_id)
                raise
            if self.flights.get(user_id) is task:
                self.entries[user_id] = time.monotonic() + 3, result
                self.flights.pop(user_id)
                return result

    async def usage(self, user_id):
        stats, credits = await self.get(user_id)
        held = sum(max(0, r["size"] - credits.get(r["path"], 0)) for r in self.reservations(user_id))
        return stats, held
