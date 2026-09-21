"""Small account/profile adapter; passwords and file permissions use Copyparty."""
from __future__ import annotations

import base64
import binascii
import io
import re
import unicodedata
import warnings

from PIL import Image, ImageOps, UnidentifiedImageError
from starlette.exceptions import HTTPException


def username(value: object) -> tuple[str, str]:
    if not isinstance(value, str):
        raise HTTPException(400, "请填写用户名")
    name = unicodedata.normalize("NFKC", value).strip()
    if not 1 <= len(name) <= 32 or not re.fullmatch(r"[\w.\-]+", name):
        raise HTTPException(400, "用户名可用 1–32 个中文、字母、数字、下划线、点或短横线")
    return name, name.casefold()


def avatar(value: object) -> bytes | None:
    if value in (None, ""):
        return None
    if not isinstance(value, str) or len(value) > 2_800_000:
        raise HTTPException(400, "头像不能超过 2 MB")
    try:
        prefix, encoded = value.split(",", 1)
        if prefix not in {"data:image/png;base64", "data:image/jpeg;base64", "data:image/webp;base64", "data:image/gif;base64"}:
            raise ValueError()
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > 2 * 1024 * 1024:
            raise ValueError()
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as original:
                if original.format not in {"PNG", "JPEG", "WEBP", "GIF"} or original.width * original.height > 16_000_000:
                    raise ValueError()
                # Decode/re-encode, strip metadata, keep one frame, bound stored dimensions.
                image = ImageOps.exif_transpose(original).convert("RGBA")
                image = ImageOps.fit(image, (256, 256), method=Image.Resampling.LANCZOS)
                output = io.BytesIO()
                image.save(output, format="PNG")
                return output.getvalue()
    except (ValueError, OSError, UnidentifiedImageError, binascii.Error, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise HTTPException(400, "请选择有效的 PNG、JPEG、WebP 或 GIF 头像，最大 2 MB、1600 万像素") from exc


def profile(user: dict) -> dict:
    return {"id": user["id"], "username": user["username"], "avatar": bool(user["avatar"]), "updated": user["updated"]}
