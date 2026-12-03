from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from dataclasses import dataclass


def private_write(path: Path, data: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".write-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data.encode("utf-8") if isinstance(data, str) else data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        if os.name != "nt":
            path.chmod(0o600)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


@dataclass
class Settings:
    data: Path
    dist: Path
    allow_setup: bool = True

    accel_prefix: str = ""
    test_mode: bool = False
    reflink: bool = False

    @classmethod
    def local(cls) -> "Settings":
        root = Path(__file__).resolve().parent.parent
        return cls(Path(os.environ.get("FILE_NEST_DATA", root / ".local")).resolve(), root / "dist",
                   accel_prefix=os.environ.get("FILE_NEST_ACCEL_PREFIX", "").rstrip("/"),
                   reflink=os.environ.get("FILE_NEST_REFLINK", "").lower() in ("1", "true", "yes"))

    def prepare(self) -> None:
        if self.accel_prefix and (not self.accel_prefix.startswith("/") or not all(
            part and part.strip(".") and all(c.isascii() and (c.isalnum() or c in "_-") for c in part)
            for part in self.accel_prefix[1:].split("/")
        )):
            raise ValueError("FILE_NEST_ACCEL_PREFIX 必须是内部 URL 路径")
        self.data.mkdir(parents=True, exist_ok=True, mode=0o700)
        for name in ("state", "assets"):
            path = self.data / name
            path.mkdir(exist_ok=True, mode=0o700)
            if os.name == "posix":
                path.chmod(0o700)
        (self.data / "users").mkdir(exist_ok=True, mode=0o710 if self.accel_prefix else 0o700)
        self.volume_dir("owner")

    def volume_dir(self, user_id: str) -> Path:
        parent = self.data
        if user_id != "owner":
            parent = parent / "users" / user_id
            parent.mkdir(exist_ok=True, mode=0o710 if self.accel_prefix else 0o700)
        path = parent / "files"
        path.mkdir(exist_ok=True, mode=0o750 if self.accel_prefix else 0o700)
        return path

    @property
    def identity_path(self) -> Path:
        return self.data / "state" / "identity.json"

    def identity(self) -> dict | None:
        return json.loads(self.identity_path.read_text("utf-8")) if self.identity_path.exists() else None
