"""Sanitize stored HTML and keep embedded image bytes under the note's ACL."""
from __future__ import annotations

import base64
import hashlib
from html import escape
from html.parser import HTMLParser
import re
from pathlib import Path

import nh3
from starlette.exceptions import HTTPException

from .config import private_write

TAGS = set("p br div span strong b em i u s strike del h1 h2 h3 h4 h5 h6 ul ol li blockquote pre code a table thead tbody tfoot tr td th hr img mark sub sup".split())
STYLES = set("color background-color font-weight font-style text-decoration text-align font-family font-size white-space vertical-align padding-left".split())
ASSET = re.compile(r"^[a-f0-9]{64}\.(?:png|jpg|gif|webp)$")


def image_extension(data: bytes) -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "webp"
    raise HTTPException(400, "文本图片只支持 PNG、JPEG、GIF、WebP")


def sanitize_html(value: str, assets: Path, created: set[str] | None = None) -> str:
    total = 0
    counted: set[str] = set()
    pending: dict[str, bytes] = {}
    errors: list[HTTPException] = []

    def count_asset(key: str, size: int) -> None:
        nonlocal total
        if key not in counted:
            counted.add(key)
            total += size
        if total > 12 * 1024 * 1024:
            raise HTTPException(413, "一条文本的内嵌图片总量不能超过 12 MB")

    def process_attribute(tag: str, name: str, val: str) -> str | None:
        if tag == "a" and name == "href":
            return val if re.match(r"^(?:https?://|mailto:|#)", val, re.I) else None
        if tag != "img" or name != "src":
            return val
        if val.startswith("data:image/"):
            try:
                header, encoded = val.split(",", 1)
                if not header.endswith(";base64"):
                    raise ValueError()
                blob = base64.b64decode(encoded, validate=True)
            except (ValueError, TypeError):
                raise HTTPException(400, "图片数据无效")
            key = hashlib.sha256(blob).hexdigest() + "." + image_extension(blob)
            count_asset(key, len(blob))
            pending[key] = blob
            return "asset:" + key
        if val.startswith("asset:"):
            key = val[6:]
        elif val.startswith("/api/notes/"):
            # Only previously saved images of this note may be referenced.
            key = val.rsplit("/", 1)[-1]
        else:
            raise HTTPException(400, "有图片尚未保存，请重新粘贴或移除后再保存")
        if not ASSET.fullmatch(key) or not (assets / key).is_file():
            raise HTTPException(400, "图片附件不存在")
        count_asset(key, (assets / key).stat().st_size)
        return "asset:" + key

    def attr(tag: str, name: str, val: str) -> str | None:
        # nh3 invokes Python from Rust and does not propagate callback exceptions.
        # Collect validation failures, then reject outside the FFI boundary.
        if errors:
            return None
        try:
            return process_attribute(tag, name, val)
        except HTTPException as exc:
            errors.append(exc)
            return None

    result = nh3.clean(
        value, tags=TAGS,
        attributes={"*": {"style"}, "a": {"href", "title"}, "img": {"src", "alt", "width", "height"}, "td": {"colspan", "rowspan"}, "th": {"colspan", "rowspan"}, "ol": {"start"}},
        attribute_filter=attr, url_schemes={"http", "https", "mailto", "data", "asset"},
        filter_style_properties=STYLES, link_rel="noopener noreferrer", strip_comments=True,
    )
    if errors:
        raise errors[0]
    for key, blob in pending.items():
        if not (assets / key).is_file():
            private_write(assets / key, blob)
            if created is not None:
                created.add(key)
    return result


def present_note(note: dict, public_id: str | None = None) -> dict:
    result = dict(note)
    result.pop("title", None)  # Legacy databases retain the unused column without discarding data.
    result.pop("user_id", None)
    base = f"/api/public/{public_id}/assets/" if public_id else f"/api/notes/{note['id']}/assets/"
    result["html"] = re.sub(r'\bsrc="asset:([a-f0-9]+\.(?:png|jpg|gif|webp))"', lambda m: 'src="' + base + m[1] + '"', result["html"])
    return result

class ExcerptParser(HTMLParser):
    """Copy complete sanitized tokens and close open elements at the excerpt boundary."""
    def __init__(self):
        super().__init__()
        self.parts, self.stack = [], []
        self.remaining = 280

    def handle_starttag(self, tag, attrs):
        if self.remaining and len(self.parts) < 100:
            self.parts.append(self.get_starttag_text())
            if tag not in ("br", "hr", "img"):
                self.stack.append(tag)

    def handle_endtag(self, tag):
        if self.stack and self.stack[-1] == tag:
            self.parts.append("</" + self.stack.pop() + ">")

    def handle_data(self, value):
        text = value[:self.remaining]
        if text:
            self.parts.append(escape(text, quote=False))
            self.remaining -= len(text)


def excerpt_html(prefix):
    parser = ExcerptParser()
    parser.feed(prefix)
    return "".join(parser.parts + ["</" + tag + ">" for tag in reversed(parser.stack)])
