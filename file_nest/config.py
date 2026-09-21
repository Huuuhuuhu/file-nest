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

    @classmethod
    def local(cls) -> "Settings":
        root = Path(__file__).resolve().parent.parent
        return cls(Path(os.environ.get("FILE_NEST_DATA", root / ".local")).resolve(), root / "dist")

    def prepare(self) -> None:
        for name in ("", "files", "state", "assets"):
            (self.data / name).mkdir(parents=True, exist_ok=True, mode=0o700)

    @property
    def identity_path(self) -> Path:
        return self.data / "state" / "identity.json"

    def identity(self) -> dict | None:
        return json.loads(self.identity_path.read_text("utf-8")) if self.identity_path.exists() else None
