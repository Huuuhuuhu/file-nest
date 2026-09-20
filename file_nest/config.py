from __future__ import annotations

import json
import os
from pathlib import Path
from dataclasses import dataclass


def private_write(path: Path, data: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    flags = os.O_CREAT | os.O_TRUNC | os.O_WRONLY
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data.encode("utf-8") if isinstance(data, str) else data)
    if os.name != "nt":
        path.chmod(0o600)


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
