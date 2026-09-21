"""Per-account file storage accounting and quota helpers."""
from __future__ import annotations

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


def _files(root: Path):
    if not root.is_dir():
        return
    for directory, directories, names in os.walk(root, followlinks=False):
        directories[:] = [name for name in directories if not (Path(directory) / name).is_symlink()]
        for name in names:
            path = Path(directory) / name
            if path.is_symlink():
                continue
            try:
                info = path.stat()
            except OSError:
                continue
            if stat.S_ISREG(info.st_mode):
                yield path, info.st_size


def snapshot(data: Path, user_id: str, quota: int) -> dict:
    breakdown = {key: {"key": key, "label": label, "bytes": 0, "files": 0} for key, label, _ in TYPE_GROUPS}
    used = 0
    files = 0
    for path, size in _files(account_root(data, user_id)):
        key = _EXTENSIONS.get(path.suffix.lower(), "other")
        breakdown[key]["bytes"] += size
        breakdown[key]["files"] += 1
        used += size
        files += 1
    try:
        disk = shutil.disk_usage(data)
        disk_info = {"total": disk.total, "used": disk.used, "free": disk.free, "simulated": False}
    except OSError:
        disk_info = {"total": None, "used": None, "free": None, "simulated": True}
    return {
        "used": used,
        "files": files,
        "quota": quota,
        "unlimited": quota <= 0,
        "breakdown": list(breakdown.values()),
        "disk": disk_info,
    }


def quota_error(snapshot_value: dict, incoming: int) -> str | None:
    quota = snapshot_value["quota"]
    if quota > 0 and snapshot_value["used"] + incoming > quota:
        return f"存储空间不足：当前已使用 {snapshot_value['used']} 字节，设置上限为 {quota} 字节。"
    return None
