from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
import stat
import re
import secrets
import shutil
import sqlite3
import time
from contextlib import asynccontextmanager
from pathlib import Path, PurePosixPath
from weakref import WeakValueDictionary
from urllib.parse import quote, unquote

import httpx
from anyio import CancelScope
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.responses import JSONResponse, FileResponse, Response, StreamingResponse
from starlette.routing import Route, Mount
from starlette.staticfiles import StaticFiles

from .config import Settings
from .engine import STREAM_TIMEOUT, Engine, checked, engine_path, safe_path, password_hash, valid_password, volume
from .accounts import username, avatar, profile
from .store import Store
from .texts import ASSET, excerpt_html, present_note, sanitize_html
from .storage import account_root, quota_error, StorageCache
from .subtitles import Subtitles
from .uploads import bind_target

COOKIE = "fn_session"
MAX_JSON = 20 * 1024 * 1024
# Use stable ebook types across Windows/Linux instead of OS MIME registries.
# Do not claim a TXT encoding: downloads preserve the uploaded bytes verbatim.
DOWNLOAD_TYPES = {
    ".txt": "text/plain",
    ".epub": "application/epub+zip",
    ".pdf": "application/pdf",
    ".mobi": "application/x-mobipocket-ebook",
    ".azw3": "application/vnd.amazon.mobi8-ebook",
    ".zip": "application/zip",
}
MEDIA_TYPES = {
    ".mp4": "video/mp4", ".m4v": "video/mp4", ".webm": "video/webm",
    ".mov": "video/quicktime", ".mkv": "video/x-matroska", ".ogv": "video/ogg",
    ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".m4b": "audio/mp4",
    ".aac": "audio/aac", ".wav": "audio/wav", ".flac": "audio/flac",
    ".ogg": "audio/ogg", ".oga": "audio/ogg", ".opus": "audio/ogg", ".weba": "audio/webm",
}


IMAGE_TYPES = {".png": "image/png", ".apng": "image/apng", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
               ".gif": "image/gif", ".webp": "image/webp", ".avif": "image/avif", ".svg": "image/svg+xml",
               ".bmp": "image/bmp", ".ico": "image/x-icon"}
HTML_EXTENSIONS = {".htm", ".html"}
TEXT_EXTENSIONS = set(".txt .md .log .csv .tsv .json .xml .yaml .yml .toml .ini .conf .css .js .mjs .ts .tsx .jsx .vue .py .rs .go .java .kt .c .h .cpp .hpp .cs .sh .sql .rb .php .srt .vtt".split()) | HTML_EXTENSIONS


async def body(request: Request, limit: int = MAX_JSON) -> dict:
    data = bytearray()
    async for part in request.stream():
        data.extend(part)
        if len(data) > limit:
            raise HTTPException(413, "内容太大，请减少内嵌图片或改用文件上传")
    try:
        result = json.loads(data)
        if not isinstance(result, dict):
            raise ValueError()
        return result
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(400, "请求格式无效")


def file_entry(path: str, size: int, modified: int, directory: bool = False) -> dict:
    name = path.rsplit("/", 1)[-1]
    entry = {"name": name, "path": path, "size": size, "modified": modified, "directory": directory}
    if not directory and (mime := MEDIA_TYPES.get(PurePosixPath(name).suffix.lower())):
        entry["mediaKind"] = mime.split("/", 1)[0]
    if not directory:
        ext = PurePosixPath(name).suffix.lower()
        if ext in IMAGE_TYPES:
            entry["previewKind"] = "image"
        elif ext == ".pdf":
            entry["previewKind"] = "pdf"
        elif ext in TEXT_EXTENSIONS and size <= 2 * 1024 * 1024:
            entry["previewKind"] = "html" if ext in HTML_EXTENSIONS else "text"
    return entry


def listing(data: dict, parent: str = "") -> list[dict]:
    result = []
    for group, directory in (("dirs", True), ("files", False)):
        for item in data.get(group, []):
            name = item.get("name") or unquote(item["href"].split("?", 1)[0]).rstrip("/")
            name = name.rsplit("/", 1)[-1]
            path = "/".join(filter(None, (parent.strip("/"), name)))
            result.append(file_entry(path, item.get("sz", 0), item.get("ts", 0), directory))
    return result


class EngineStream(StreamingResponse):
    def __init__(self, upstream: httpx.Response, **kwargs):
        self.upstream = upstream
        super().__init__(upstream.aiter_raw(), status_code=upstream.status_code, **kwargs)

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            # Seeks and closing a player routinely cancel a response mid-stream.
            with CancelScope(shield=True):
                await self.upstream.aclose()


IMMUTABLE = {"Cache-Control": "private, max-age=31536000, immutable", "Vary": "Cookie"}


class SecurityHeaders:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request = Request(scope)

        async def send_headers(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "no-referrer"
                headers.setdefault("X-Frame-Options", "DENY")
                headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
                headers.setdefault("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; connect-src 'self' https: http: data: blob:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'")
                if scope["path"].startswith(("/api/", "/engine/", "/shared/")):
                    headers.setdefault("Cache-Control", "no-store")
                if message["status"] == 416 and headers.get("content-range", "").startswith("*/"):
                    headers["Content-Range"] = "bytes " + headers["content-range"]
            await send(message)

        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if request.headers.get("x-file-nest") != "1" or (origin and origin != str(request.base_url).rstrip("/")):
                return await JSONResponse({"error": "请求来源验证失败，请刷新页面后重试"}, status_code=403)(scope, receive, send_headers)
        await self.app(scope, receive, send_headers)


def volume_file(data, user_id, path):
    root = account_root(data, user_id)
    try:
        full = (root / path).resolve(strict=True)
        relative = full.relative_to(root)
        if ".hist" in relative.parts:
            raise ValueError
        info = full.stat()
    except (OSError, ValueError, RuntimeError):
        raise HTTPException(404, "文件不存在或已移动")
    return full, info


def mapped_share_path(share, path):
    selected = json.loads(share["paths"])
    if len(selected) == 1 and selected[0].endswith("/"):
        return selected[0] + path
    matches = [item for item in selected if not item.endswith("/") and item.rsplit("/", 1)[-1] == path]
    if len(matches) == 1 and all(not item.endswith("/") for item in selected):
        return matches[0]
    return None


def create_app(settings: Settings | None = None) -> Starlette:
    settings = settings or Settings.local()
    settings.prepare()
    store = Store(settings.data / "state/app.db")
    engine = Engine(settings, store)
    account_lock = asyncio.Lock()
    attempts: dict[str, list[float]] = {}
    archive_tickets: dict[str, dict] = {}
    storage_cache = StorageCache(settings.data, store)
    subtitles = Subtitles()
    locks = WeakValueDictionary()

    def lock(key):
        return locks.setdefault(key, asyncio.Lock())

    async def recover_config():
        try:
            await engine.refresh()
        except Exception:
            logging.getLogger(__name__).exception("恢复文件服务配置失败")


    @asynccontextmanager
    async def lifespan(app):
        try:
            await engine.start()
            yield
        finally:
            await engine.close()
            store.close()

    def owner(request: Request) -> dict:
        session = store.lookup(request.cookies.get(COOKIE, ""), "owner")
        if not session:
            raise HTTPException(401, "请先登录")
        return session

    def throttle(request: Request, key: str = "login"):
        now = time.monotonic()
        remote = request.client.host if request.client else "local"
        key = remote + ":" + key
        if len(attempts) > 2048:
            for old in list(attempts):
                if not attempts[old] or attempts[old][-1] < now - 300:
                    attempts.pop(old, None)
        recent = [t for t in attempts.get(key, []) if now - t < 300]
        if len(recent) >= 12:
            raise HTTPException(429, "尝试次数过多，请五分钟后再试")
        attempts[key] = recent + [now]

    def session_response(request, token: str, cookie: str = COOKIE, duration: int = 30 * 86400, user: dict | None = None):
        response = JSONResponse({"ok": True} | ({"user": profile(user)} if user else {}))
        response.set_cookie(cookie, token, httponly=True, secure=request.url.scheme == "https", samesite="strict", max_age=duration)
        return response

    async def status(request):
        session = store.lookup(request.cookies.get(COOKIE, ""), "owner")
        user = store.one("SELECT * FROM users WHERE id=?", (session["user_id"],)) if session else None
        return JSONResponse({"initialized": bool(settings.identity()), "authenticated": bool(user), "user": profile(user) if user else None, "setupAllowed": settings.allow_setup, "ready": bool(engine.process and engine.process.returncode is None)})

    async def setup(request):
        if not settings.allow_setup or (not settings.test_mode and (not request.client or request.client.host not in ("127.0.0.1", "::1"))):
            raise HTTPException(403, "请在服务器本地运行初始化命令")
        if not settings.test_mode and request.url.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise HTTPException(403, "首次设置只能通过本机地址访问")
        data = await body(request, 2_810_000)
        name, _ = username(data.get("username", "admin"))
        picture = await asyncio.to_thread(avatar, data.get("avatar"))
        await engine.initialize(data.get("password", ""), name, picture)
        token = await engine.login(data["password"])
        return session_response(request, store.session("owner", token), user=store.one("SELECT * FROM users WHERE id='owner'"))

    async def register(request):
        throttle(request, "register")
        if not settings.identity():
            raise HTTPException(409, "请先在本机创建首个账号")
        data = await body(request, 2_810_000)
        name, key = username(data.get("username"))
        password = valid_password(data.get("password"))
        picture = await asyncio.to_thread(avatar, data.get("avatar"))
        user_id, now = secrets.token_hex(16), time.time()
        hashed = await asyncio.to_thread(password_hash, user_id + ":" + password, settings.identity()["salt"])
        async with account_lock:
            try:
                store.db.execute("INSERT INTO users (id,username,username_key,password,avatar,updated,created) VALUES (?,?,?,?,?,?,?)", (user_id, name, key, hashed, picture, now, now))
            except sqlite3.IntegrityError:
                raise HTTPException(409, "这个用户名已被使用")
            try:
                await engine.refresh()
                token = await engine.login(password, user_id)
            except Exception:
                store.db.execute("DELETE FROM users WHERE id=?", (user_id,))
                await recover_config()
                raise
            return session_response(request, store.session("owner", token, user_id=user_id), user=store.one("SELECT * FROM users WHERE id=?", (user_id,)))

    async def login(request):
        throttle(request)
        data = await body(request, 4096)
        if not settings.identity():
            raise HTTPException(409, "请先创建账号")
        try:
            _, key = username(data.get("username", "admin"))
        except HTTPException:
            raise HTTPException(401, "用户名或密码不正确")
        async with lock(("login", key)):
            user = store.one("SELECT * FROM users WHERE username_key=?", (key,))
            if not user:
                await asyncio.to_thread(password_hash, "invalid-login", settings.identity()["salt"])
                raise HTTPException(401, "用户名或密码不正确")
            try:
                token = await engine.login(data.get("password", ""), user["id"])
            except HTTPException as exc:
                if exc.status_code == 401:
                    raise HTTPException(401, "用户名或密码不正确") from exc
                raise
            current = store.one("SELECT * FROM users WHERE id=?", (user["id"],))
            if not current or current["password"] != user["password"]:
                raise HTTPException(401, "账号已更新，请重新登录")
            return session_response(request, store.session("owner", token, user_id=user["id"]), user=current)

    async def me(request):
        session = owner(request)
        user_id = session["user_id"]
        if request.method == "GET":
            return JSONResponse(profile(store.one("SELECT * FROM users WHERE id=?", (user_id,))))
        data = await body(request, 2_810_000)
        name, key = username(data.get("username"))
        picture = await asyncio.to_thread(avatar, data["avatar"]) if "avatar" in data else None
        user = store.one("SELECT * FROM users WHERE id=?", (user_id,))
        try:
            store.db.execute("UPDATE users SET username=?,username_key=?,avatar=?,updated=? WHERE id=?", (name, key, picture if "avatar" in data else user["avatar"], time.time(), user_id))
        except sqlite3.IntegrityError:
            raise HTTPException(409, "这个用户名已被使用")
        return JSONResponse(profile(store.one("SELECT * FROM users WHERE id=?", (user_id,))))

    async def my_avatar(request):
        user = store.one("SELECT id,avatar,updated FROM users WHERE id=?", (owner(request)["user_id"],))
        if not user["avatar"]:
            raise HTTPException(404, "尚未设置头像")
        version = f"{user['id']}-{user['updated']}"
        return Response(user["avatar"], media_type="image/png", headers=IMMUTABLE if request.query_params.get("v") == version else {})

    def quota(user_id):
        return store.one("SELECT storage_limit FROM users WHERE id=?", (user_id,))["storage_limit"]

    async def storage(request):
        user_id = owner(request)["user_id"]
        if request.method == "PUT":
            limit = (await body(request, 4096)).get("limit")
            if type(limit) is not int or not 0 <= limit <= 1 << 62:
                raise HTTPException(400, "存储上限须在 0 到 2⁶² 字节之间")
            async with lock(("storage", user_id)):
                stats, held = await storage_cache.usage(user_id)
                if limit and limit < stats["used"] + held:
                    raise HTTPException(409, "存储上限不能小于当前使用及上传中的空间")
                store.db.execute("UPDATE users SET storage_limit=? WHERE id=?", (limit, user_id))
        else:
            stats, _ = await storage_cache.get(user_id)
            limit = quota(user_id)
        return JSONResponse(stats | {"quota": limit, "unlimited": not limit})

    async def change_password(request):
        session = owner(request)
        throttle(request, "password:" + session["user_id"])
        data = await body(request, 4096)
        password = valid_password(data.get("password"))
        user_id = session["user_id"]
        async with account_lock, lock(("login", store.one("SELECT username_key FROM users WHERE id=?", (user_id,))["username_key"])):
            user = store.one("SELECT * FROM users WHERE id=?", (user_id,))
            try:
                await engine.login(data.get("currentPassword", ""), user_id)
            except HTTPException as exc:
                if exc.status_code == 401:
                    raise HTTPException(400, "当前密码不正确") from exc
                raise
            hashed = await asyncio.to_thread(password_hash, user_id + ":" + password, settings.identity()["salt"])
            store.db.execute("UPDATE users SET password=?,prefixed=1 WHERE id=?", (hashed, user_id))
            try:
                await engine.refresh()
                token = await engine.login(password, user_id)
            except Exception:
                store.db.execute("UPDATE users SET password=?,prefixed=? WHERE id=?", (user["password"], user["prefixed"], user_id))
                await recover_config()
                raise
            store.db.execute("DELETE FROM sessions WHERE scope='owner' AND user_id=?", (user_id,))
            return session_response(request, store.session("owner", token, user_id=user_id), user=user)

    async def logout(request):
        value = request.cookies.get(COOKIE, "")
        store.db.execute("DELETE FROM sessions WHERE id=?", (store.digest(value),))
        response = JSONResponse({"ok": True})
        response.delete_cookie(COOKIE)
        return response

    async def files(request):
        session = owner(request)
        path = safe_path(request.query_params.get("path", ""))
        r = checked(await engine.request("GET", engine_path(path, True, session["user_id"]) + "?ls&dots", session["engine_token"]))
        return JSONResponse({"items": listing(r.json(), path), "path": path})

    async def mkdir(request):
        session = owner(request)
        data = await body(request, 8192)
        path = safe_path(data.get("path", ""))
        name = safe_path(data.get("name", ""))
        if not name or "/" in name:
            raise HTTPException(400, "请填写一个有效的文件夹名称")
        if data.get("ensure") is True:
            current = checked(await engine.request("GET", engine_path(path, True, session["user_id"]) + "?ls&dots", session["engine_token"]))
            if any(entry["name"] == name and entry["directory"] for entry in listing(current.json(), path)):
                return JSONResponse({"ok": True})
        checked(await engine.request("POST", engine_path(path, True, session["user_id"]), session["engine_token"], files={"act": (None, "mkdir"), "name": (None, name)}))
        storage_cache.invalidate(session["user_id"])
        return JSONResponse({"ok": True})

    async def move(request):
        session = owner(request)
        data = await body(request, 8192)
        src, dst = safe_path(data.get("from", "")), safe_path(data.get("to", ""))
        if not src or not dst:
            raise HTTPException(400, "不能移动根目录")
        if src == dst or dst.startswith(src + "/"):
            raise HTTPException(400, "不能移动或复制到自身或自己的子文件夹")
        op = "copy" if data.get("copy") else "move"
        checked(await engine.request("POST", engine_path(src, user_id=session["user_id"]) + "?" + op + "=" + quote("/" + volume(session["user_id"]) + "/" + dst, safe=""), session["engine_token"]))
        storage_cache.invalidate(session["user_id"])
        return JSONResponse({"ok": True})

    async def delete_files(request):
        session = owner(request)
        data = await body(request, 64 * 1024)
        paths = data.get("paths", [])
        if not isinstance(paths, list) or not 1 <= len(paths) <= 1000:
            raise HTTPException(400, "请选择要删除的内容")
        paths = [safe_path(p) for p in paths]
        if any(not p for p in paths):
            raise HTTPException(400, "不能删除根目录")
        root = engine_path(user_id=session["user_id"])
        checked(await engine.request("POST", root + "?delete", session["engine_token"], json=[root + p for p in paths]))
        storage_cache.invalidate(session["user_id"])
        return JSONResponse({"ok": True})

    def literal_search(user_id, query):
        root = account_root(settings.data, user_id)
        needle = query.casefold()
        pending, hits = [root], []
        while pending:
            try:
                with os.scandir(pending.pop()) as entries:
                    for entry in entries:
                        if entry.name == ".hist" or entry.name.endswith(".PARTIAL"):
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            pending.append(entry.path)
                        elif needle in entry.name.casefold():
                            relative = os.path.relpath(entry.path, root).replace(os.sep, "/")
                            try:
                                _, info = volume_file(settings.data, user_id, relative)
                            except HTTPException:
                                continue
                            if stat.S_ISREG(info.st_mode):
                                hits.append(file_entry(relative, info.st_size, int(info.st_mtime)))
                                if len(hits) > 250:
                                    return hits
            except FileNotFoundError:
                continue
        return hits

    async def search(request):
        session = owner(request)
        query = request.query_params.get("q", "").strip()
        if not query or len(query) > 200:
            return JSONResponse({"items": []})
        # Copyparty LIKE has no literal escape for SQLite's % and _ wildcards.
        if any(char in query for char in ('%', '_', '"', '*', '\\')):
            items = await asyncio.to_thread(literal_search, session["user_id"], query)
            return JSONResponse({"items": items[:250], "truncated": len(items) > 250})
        r = checked(await engine.request("POST", engine_path(user_id=session["user_id"]) + "?srch", session["engine_token"],
                                         json={"q": 'name like "*' + query + '*"', "n": 250}))
        items = []
        for item in r.json().get("hits", []):
            prefix = volume(session["user_id"]) + "/"
            raw_path = unquote(item["rp"])
            if not raw_path.startswith(prefix):
                continue
            path = raw_path.removeprefix(prefix)
            items.append(file_entry(path, item.get("sz", 0), item.get("ts", 0)))
        return JSONResponse({"items": items, "truncated": len(items) >= 250})

    async def direct(request, user_id, path):
        full, info = await asyncio.to_thread(volume_file, settings.data, user_id, path)
        playback = "play" in request.query_params
        suffix = PurePosixPath(path).suffix.lower()
        if playback and (suffix not in MEDIA_TYPES or not stat.S_ISREG(info.st_mode) or request.url.path.endswith("/")):
            raise HTTPException(415, "此文件不支持在线播放")
        if not stat.S_ISREG(info.st_mode):
            raise HTTPException(404, "请选择一个文件")
        if "subtitles" in request.query_params:
            return await subtitles.response(full, info, request.query_params["subtitles"])
        headers = {"Content-Type": MEDIA_TYPES[suffix] if playback else DOWNLOAD_TYPES.get(suffix, "application/octet-stream"),
                   "Content-Disposition": "inline" if playback else "attachment; filename*=UTF-8''" + quote(PurePosixPath(path).name, safe="")}
        if playback:
            headers["X-Accel-Buffering"] = "no"
        if "preview" in request.query_params:
            preview = file_entry(path, info.st_size, 0).get("previewKind")
            if not preview:
                raise HTTPException(415, "此文件不支持预览")
            headers.update({"Content-Disposition": "inline",
                            "Content-Type": IMAGE_TYPES[suffix] if preview == "image" else "application/pdf" if preview == "pdf" else "text/plain; charset=utf-8",
                            "Content-Security-Policy": "sandbox; default-src 'none'; frame-ancestors 'self'",
                            "X-Frame-Options": "SAMEORIGIN"})
        if settings.accel_prefix and "preview" not in request.query_params:
            headers["X-Accel-Redirect"] = settings.accel_prefix + "/" + quote(full.relative_to(settings.data).as_posix(), safe="/")
            return Response(headers=headers)
        return FileResponse(full, headers=headers, stat_result=info)

    async def proxy(request, upstream: str, token: str = ""):
        reading = request.method in ("GET", "HEAD")
        playback_type = None
        if reading:
            archive = "zip" in request.query_params
            suffix = PurePosixPath(unquote(upstream)).suffix.lower()
            if "play" in request.query_params:
                playback_type = MEDIA_TYPES.get(suffix)
                if not playback_type or archive or upstream.endswith("/"):
                    raise HTTPException(415, "此文件不支持在线播放")
            # Request the raw file, including for playback. Never forward engine UI options.
            upstream += "?zip" if archive else "?dl"
        await engine.ensure_ready()
        headers = {"Cookie": "", "PW": token}
        for key in ("range", "if-range", "content-type", "content-length", "x-up2k-hash", "x-up2k-wark", "x-up2k-subc"):
            if key in request.headers:
                headers[key] = request.headers[key]
        headers["Accept-Encoding"] = "identity"
        content = request.stream() if request.method not in ("GET", "HEAD") else None
        req = engine.client.build_request(request.method, engine.url + upstream, headers=headers, content=content, timeout=STREAM_TIMEOUT)
        try:
            response = await engine.client.send(req, stream=True)
        except httpx.HTTPError:
            raise HTTPException(502, "传输暂时中断，请重试")
        store.upstream_status(token, response.status_code)
        if response.status_code >= 400:
            await response.aclose()
            error_headers = {}
            if response.status_code == 416 and "content-range" in response.headers:
                error_headers["Content-Range"] = response.headers["content-range"]
            status = 404 if not token and response.status_code == 401 else response.status_code
            raise HTTPException(status, "传输失败，内容可能已失效或没有访问权限", headers=error_headers)
        outgoing = {k: v for k, v in response.headers.items() if k.lower() in {"content-type", "content-length", "content-disposition", "content-range", "accept-ranges", "etag", "last-modified"}}
        if playback_type:
            # A directory can also end in .mp4. Only a real ?dl file carries attachment metadata.
            if response.status_code not in (200, 206) or not outgoing.get("content-disposition", "").startswith("attachment"):
                await response.aclose()
                raise HTTPException(415, "此文件不支持在线播放")
            outgoing.update({"content-type": playback_type, "content-disposition": "inline", "x-accel-buffering": "no"})
        elif reading:
            outgoing["content-type"] = "application/zip" if archive else DOWNLOAD_TYPES.get(suffix, "application/octet-stream")
            if "content-disposition" not in outgoing:
                outgoing["content-disposition"] = "attachment"
            elif not archive:
                # Keep the RFC 5987 UTF-8 name. Older WebKit ports otherwise choose
                # Copyparty's lossy ASCII fallback instead of the Unicode URL name.
                # Legacy Android ignores filename* and uses that same URL name;
                # the matching MIME above prevents its TXT -> BIN substitution.
                extended = re.search(r"filename\*=([^;]+)", outgoing["content-disposition"], re.I)
                if extended:
                    outgoing["content-disposition"] = "attachment; filename*=" + extended[1]
        return EngineStream(response, headers=outgoing)

    async def archive(request):
        session = owner(request)
        if request.method == "POST":
            data = await body(request, 128 * 1024)
            paths = data.get("paths", [])
            if not isinstance(paths, list) or not 1 <= len(paths) <= 1000:
                raise HTTPException(400, "请选择要下载的内容")
            paths = [safe_path(p) for p in paths]
            if any(not p for p in paths):
                raise HTTPException(400, "路径无效")
            parents = {p.rpartition('/')[0] for p in paths}
            if len(parents) != 1:
                raise HTTPException(400, "打包下载需要选择同一文件夹中的内容")
            for old in list(archive_tickets):
                if archive_tickets[old]["expires"] < time.time():
                    archive_tickets.pop(old)
            if sum(t["user"] == session["user_id"] for t in archive_tickets.values()) >= 10:
                raise HTTPException(429, "下载任务过多，请稍后再试")
            key = secrets.token_urlsafe(24)
            archive_tickets[key] = {"owner": session["id"], "user": session["user_id"], "expires": time.time() + 300, "parent": parents.pop(), "names": [p.rpartition('/')[2] for p in paths]}
            return JSONResponse({"url": "/api/archive/" + key})
        ticket = archive_tickets.get(request.path_params["id"])
        if not ticket or ticket["expires"] < time.time() or ticket["owner"] != session["id"]:
            raise HTTPException(404, "下载链接已失效，请重新选择下载")
        await engine.ensure_ready()
        req = engine.client.build_request("POST", engine.url + engine_path(ticket["parent"], True, session["user_id"]) + "?zip", headers={"PW": session["engine_token"], "Cookie": "", "Accept-Encoding": "identity"}, timeout=STREAM_TIMEOUT, files={"act": (None, "zip"), "files": (None, "\n".join(quote(n, safe="") for n in ticket["names"]))})
        try:
            response = await engine.client.send(req, stream=True)
        except httpx.HTTPError as exc:
            raise HTTPException(502, "打包服务暂时不可用，请重试") from exc
        store.upstream_status(session["engine_token"], response.status_code)
        if response.status_code >= 400:
            await response.aclose()
            raise HTTPException(response.status_code, "打包下载失败，请重新选择内容")
        name = "File-Nest.zip"
        if len(ticket["names"]) == 1:
            folder = ticket["names"][0]
            if (account_root(settings.data, session["user_id"]) / ticket["parent"] / folder).is_dir():
                name = folder + ".zip"
        return EngineStream(response, media_type="application/zip", headers={"Content-Disposition": "attachment; filename*=UTF-8''" + quote(name, safe="")})

    async def owner_proxy(request):
        session = owner(request)
        path = safe_path(request.path_params.get("path", ""))
        trailing = request.url.path.endswith("/")
        url = engine_path(path, trailing, session["user_id"])
        user_id = session["user_id"]
        if request.method in ("GET", "HEAD") and "zip" not in request.query_params:
            return await direct(request, user_id, path)
        if request.method == "POST" and request.headers.get("content-type", "").split(";")[0] == "application/json":
            payload = await body(request, 512 * 1024)
            payload.pop("replace", None)
            size = payload.get("size")
            if type(size) is not int or not 0 <= size <= 1 << 62:
                raise HTTPException(400, "文件大小无效")
            task_id = payload.get("uploadId") or store.digest(json.dumps([path, payload.get("name"), size, payload.get("hash")]))
            if not isinstance(task_id, str):
                raise HTTPException(400, "上传任务无效")
            async with lock(("upload", user_id, task_id)):
                async with lock(("storage", user_id)):
                    store.cleanup()
                    upload_id = await asyncio.to_thread(bind_target, store, settings.data, user_id, path, payload)
                    name = payload.get("name")
                    if upload_id is None and (not isinstance(name, str) or "/" in name or not safe_path(name)):
                        raise HTTPException(400, "文件名无效")
                    target = "/".join(filter(None, (path, name)))
                    limit = quota(user_id)
                    if limit:
                        stats, credits = await storage_cache.get(user_id)
                        reserved = sum(max(0, r["size"] - credits.get(r["path"], 0)) for r in storage_cache.reservations(user_id) if r["id"] != task_id)
                        existing = store.one("SELECT completed FROM upload_targets WHERE user_id=? AND id=?", (user_id, task_id))
                        already_stored = existing and existing["completed"] and (account_root(settings.data, user_id) / target).is_file()
                        incoming = 0 if already_stored else max(0, size - credits.get(target, 0))
                        message = quota_error(stats | {"quota": limit}, reserved + incoming)
                        if message:
                            raise HTTPException(507, message)
                    store.db.execute("INSERT OR REPLACE INTO quota_reservations VALUES (?,?,?,?,?)",
                                     (user_id, task_id, target, size, time.time() + 86400))
                deadline = time.monotonic() + 15
                try:
                    while True:
                        response = await engine.request("POST", url, session["engine_token"], json=payload)
                        if response.status_code != 503 or time.monotonic() >= deadline:
                            break
                        # A share change during native fs-reload can leave the rescan
                        # scheduler asleep. Wake it once, shared across waiting uploads.
                        now = time.monotonic()
                        if now > deadline - 10 and now >= engine.next_reload_wakeup and "fs-reload" in response.text:
                            engine.next_reload_wakeup = now + 60
                            async with account_lock:
                                await engine.reload_config()
                        await asyncio.sleep(0.15)
                    result = checked(response).json()
                except HTTPException:
                    store.db.execute("DELETE FROM quota_reservations WHERE user_id=? AND id=?", (user_id, task_id))
                    raise
                prefix = "/" + volume(user_id) + "/"
                if not result.get("purl", "").startswith(prefix):
                    raise HTTPException(502, "上传服务返回了无效路径")
                result["purl"] = "/files/" + result["purl"][len(prefix):]
                completed = not result.get("hash")
                if upload_id:
                    store.db.execute("UPDATE upload_targets SET name=?,completed=?,updated=? WHERE user_id=? AND id=?",
                                     (result["name"], int(completed), time.time(), user_id, task_id))
                if completed:
                    store.db.execute("DELETE FROM quota_reservations WHERE user_id=? AND id=?", (user_id, task_id))
                    storage_cache.invalidate(user_id)
                elif result["name"] != name:
                    store.db.execute("UPDATE quota_reservations SET path=? WHERE user_id=? AND id=?",
                                     ("/".join(filter(None, (path, result["name"]))), user_id, task_id))
                    storage_cache.invalidate(user_id)
                return JSONResponse(result)
        if request.method == "POST" and not request.headers.get("x-up2k-hash"):
            raise HTTPException(400, "请选择分块上传")
        return await proxy(request, url, session["engine_token"])

    async def cancel_upload(request):
        user_id, task_id = owner(request)["user_id"], request.path_params["id"]
        async with lock(("upload", user_id, task_id)):
            store.db.execute("DELETE FROM quota_reservations WHERE user_id=? AND id=?", (user_id, task_id))
            store.db.execute("DELETE FROM upload_targets WHERE user_id=? AND id=? AND completed=0", (user_id, task_id))
            storage_cache.invalidate(user_id)
        return JSONResponse({"ok": True})

    def note_by_id(note_id, user_id):
        if not isinstance(note_id, str) or not re.fullmatch(r"[a-f0-9]{32}", note_id):
            raise HTTPException(404, "文本不存在或已删除")
        note = store.one("SELECT * FROM notes WHERE id=? AND user_id=?", (note_id, user_id))
        if not note:
            raise HTTPException(404, "文本不存在或已删除")
        return note

    async def notes(request):
        session = owner(request)
        if request.method == "GET":
            q = request.query_params.get("q", "")[:200]
            # Bound each preview; the full document is fetched only when opened.
            sql = "SELECT id,kind,substr(text,1,200) AS excerpt,substr(html,1,6000) AS prefix,revision,created,updated FROM notes WHERE user_id=?"
            args = [session["user_id"]]
            if q:
                sql += " AND instr(lower(text),lower(?))>0"
                args.append(q)
            rows = store.all(sql + " ORDER BY updated DESC", args)
            items = []
            for row in rows:
                row["html"] = excerpt_html(row.pop("prefix"))
                item = present_note(row)
                item["previewHtml"] = item.pop("html")
                items.append(item)
            return JSONResponse({"items": items})
        return await save_note(request)

    async def save_note(request, note_id=None):
        session = owner(request)
        data = await body(request)
        async with lock(("note", note_id or secrets.token_hex(16))):
            return await write_note(session, data, note_id)

    async def write_note(session, data, note_id):
        previous = note_by_id(note_id, session["user_id"]) if note_id else None
        if previous and data.get("revision") != previous["revision"]:
            raise HTTPException(409, "这条文本已在其他页面更新，请重新打开后再修改")
        note_id = note_id or secrets.token_hex(16)
        kind, text, html = data.get("kind"), data.get("text", ""), data.get("html", "")
        if not isinstance(text, str) or not isinstance(html, str) or kind not in ("plain", "rich"):
            raise HTTPException(400, "文本格式无效")
        if len(text.encode("utf-8")) > 2 * 1024 * 1024:
            raise HTTPException(413, "文本正文不能超过 2 MB")
        assets = settings.data / "assets" / note_id
        created_assets = set()
        if kind == "rich":
            html = await asyncio.to_thread(sanitize_html, html, assets, created_assets)
        else:
            html = ""
        now = time.time()
        if previous:
            row = store.db.execute("UPDATE notes SET kind=?,text=?,html=?,updated=?,revision=revision+1 WHERE id=? AND revision=?", (kind, text, html, now, note_id, previous["revision"]))
            if not row.rowcount:
                winner = store.one("SELECT html FROM notes WHERE id=?", (note_id,))
                for key in created_assets:
                    if winner is None or "asset:" + key not in winner["html"]:
                        (assets / key).unlink(missing_ok=True)
                raise HTTPException(409, "文本已更新，请重新打开")
        else:
            store.db.execute("INSERT INTO notes (id,title,kind,text,html,created,updated,user_id) VALUES (?,?,?,?,?,?,?,?)", (note_id, "", kind, text, html, now, now, session["user_id"]))
        if assets.exists():
            for file in assets.iterdir():
                if ASSET.fullmatch(file.name) and "asset:" + file.name not in html:
                    file.unlink()
        return JSONResponse(present_note(note_by_id(note_id, session["user_id"])), status_code=200 if previous else 201)

    async def note(request):
        session = owner(request)
        note_id = request.path_params["id"]
        if request.method == "GET":
            return JSONResponse(present_note(note_by_id(note_id, session["user_id"])))
        if request.method == "PUT":
            return await save_note(request, note_id)
        async with lock(("note", note_id)):
            note_by_id(note_id, session["user_id"])
            store.db.execute("DELETE FROM shares WHERE note_id=?", (note_id,))
            store.db.execute("DELETE FROM notes WHERE id=?", (note_id,))
            directory = settings.data / "assets" / note_id
            if directory.is_dir():
                shutil.rmtree(directory)
        return JSONResponse({"ok": True})

    def asset_response(note, key, public=False):
        if not ASSET.fullmatch(key) or "asset:" + key not in note["html"]:
            raise HTTPException(404, "图片不存在")
        path = settings.data / "assets" / note["id"] / key
        if not path.is_file():
            raise HTTPException(404, "图片不存在")
        return FileResponse(path, headers=IMMUTABLE if not public else {})

    async def asset(request):
        session = owner(request)
        return asset_response(note_by_id(request.path_params["id"], session["user_id"]), request.path_params["key"])

    def get_share(key):
        share = store.one("SELECT * FROM shares WHERE id=?", (key,))
        if not share or (share["expires"] and share["expires"] <= time.time()):
            raise HTTPException(404, "分享已失效或不存在")
        return share

    def require_share(request, share):
        if share["password"] and not store.lookup(request.cookies.get("fn_share_" + share["id"], ""), "share:" + share["id"]):
            raise HTTPException(401, "请输入分享密码")

    def public_share(share, locked=False):
        result = {k: share[k] for k in ("id", "kind", "title", "created", "expires")} | {"protected": bool(share["password"]), "paths": json.loads(share["paths"])}
        if locked:
            result.update(title="加密文件分享" if share["kind"] == "files" else "文本分享", paths=[])
        elif share["kind"] == "note":
            result["title"] = "文本分享"
        return result

    async def shares(request):
        session = owner(request)
        if request.method == "GET":
            # Excerpts belong only to the authenticated owner's list, never locked public metadata.
            rows = store.all("SELECT shares.*, substr(notes.text,1,200) AS excerpt FROM shares LEFT JOIN notes ON shares.note_id=notes.id AND shares.user_id=notes.user_id WHERE shares.user_id=? ORDER BY shares.created DESC", (session["user_id"],))
            return JSONResponse({"items": [public_share(s) | {"excerpt": s["excerpt"] or ""} for s in rows]})
        data = await body(request, 128 * 1024)
        kind = data.get("kind")
        key = secrets.token_urlsafe(18)
        minutes = data.get("minutes", 7 * 1440)
        if not isinstance(minutes, int) or not 0 <= minutes <= 5256000:
            raise HTTPException(400, "有效期无效")
        password = data.get("password", "")
        if not isinstance(password, str) or len(password.encode()) > 64:
            raise HTTPException(400, "分享密码过长")
        salt = secrets.token_hex(24) if password else ""
        hashed = await asyncio.to_thread(password_hash, password, salt) if password else ""
        now, paths, note_id = time.time(), [], None
        if kind == "note":
            note_id = data.get("noteId")
            note_by_id(note_id, session["user_id"])
            title = "文本分享"
        elif kind == "files":
            paths = data.get("paths", [])
            if not isinstance(paths, list) or not 1 <= len(paths) <= 1000:
                raise HTTPException(400, "请选择要分享的内容")
            paths = [safe_path(p) + ("/" if p.endswith("/") else "") for p in paths]
            title = paths[0].rstrip("/").rsplit("/", 1)[-1] if len(paths) == 1 else f"{len(paths)} 个文件"
            root = engine_path(user_id=session["user_id"])
            checked(await engine.request("POST", root + "?share", session["engine_token"], json={"k": key, "vp": [root + p for p in paths], "perms": ["read", "get"], "exp": str(minutes), "pw": ""}))
        else:
            raise HTTPException(400, "分享类型无效")
        store.db.execute("INSERT INTO shares (id,kind,title,paths,note_id,password,salt,created,expires,user_id) VALUES (?,?,?,?,?,?,?,?,?,?)", (key, kind, title, json.dumps(paths), note_id, hashed, salt, now, now + minutes * 60 if minutes else 0, session["user_id"]))
        return JSONResponse(public_share(get_share(key)), status_code=201)

    async def revoke_share(request):
        session = owner(request)
        key = request.path_params["id"]
        share = store.one("SELECT * FROM shares WHERE id=? AND user_id=?", (key, session["user_id"]))
        if not share:
            raise HTTPException(404, "分享不存在")
        # Remove public authorization first, even if the engine is temporarily unavailable.
        store.db.execute("DELETE FROM shares WHERE id=?", (key,))
        store.db.execute("DELETE FROM sessions WHERE scope=?", ("share:" + key,))
        if share["kind"] == "files":
            try:
                await engine.request("POST", "/?eshare=rm&skey=" + quote(key), session["engine_token"])
            except HTTPException:
                logging.getLogger(__name__).warning("Engine share cleanup deferred; public access already revoked")
        return JSONResponse({"ok": True})

    async def public(request):
        share = get_share(request.path_params["id"])
        unlocked = not share["password"] or bool(store.lookup(request.cookies.get("fn_share_" + share["id"], ""), "share:" + share["id"]))
        if not unlocked:
            return JSONResponse({"share": public_share(share, locked=True), "locked": True})
        if share["kind"] == "note":
            return JSONResponse({"share": public_share(share), "note": present_note(note_by_id(share["note_id"], share["user_id"]), share["id"])})
        path = safe_path(request.query_params.get("path", ""))
        url = "/s/" + share["id"] + "/" + quote(path, safe="/") + ("/" if path else "") + "?ls"
        r = checked(await engine.request("GET", url))
        return JSONResponse({"share": public_share(share), "items": listing(r.json(), path)})

    async def unlock(request):
        share = get_share(request.path_params["id"])
        throttle(request, share["id"])
        data = await body(request, 4096)
        password = data.get("password", "")
        if not isinstance(password, str) or len(password.encode()) > 64:
            raise HTTPException(401, "分享密码不正确")
        hashed = await asyncio.to_thread(password_hash, password, share["salt"])
        if not share["password"] or not hmac.compare_digest(hashed, share["password"]):
            raise HTTPException(401, "分享密码不正确")
        token = store.session("share:" + share["id"], duration=86400)
        return session_response(request, token, "fn_share_" + share["id"], 86400)

    async def public_asset(request):
        share = get_share(request.path_params["id"])
        require_share(request, share)
        if share["kind"] != "note":
            raise HTTPException(404)
        return asset_response(note_by_id(share["note_id"], share["user_id"]), request.path_params["key"], public=True)

    async def public_download(request):
        share = get_share(request.path_params["id"])
        require_share(request, share)
        if share["kind"] != "files":
            raise HTTPException(404)
        path = safe_path(request.path_params.get("path", ""))
        if "zip" not in request.query_params:
            mapped = mapped_share_path(share, path)
            if mapped is not None:
                return await direct(request, share["user_id"], mapped)
        if "subtitles" in request.query_params:
            raise HTTPException(404, "分享中没有此字幕")
        if "preview" in request.query_params:
            # Authorize an ambiguous mapping via the share listing and native file route.
            parent = path.rpartition("/")[0]
            base = "/s/" + share["id"] + "/"
            directory = base + (quote(parent) + "/" if parent else "")
            items = listing(checked(await engine.request("GET", directory + "?ls")).json(), parent)
            item = next((item for item in items if item["path"] == path), None)
            if not item or not item.get("previewKind"):
                raise HTTPException(404, "文件无法预览")
            response = await proxy(request, base + quote(path))
            ext = PurePosixPath(path).suffix.lower()
            response.headers.update({"Content-Disposition": "inline", "Content-Type": IMAGE_TYPES.get(ext, "application/pdf" if ext == ".pdf" else "text/plain; charset=utf-8"),
                                     "Content-Security-Policy": "sandbox; default-src 'none'; frame-ancestors 'self'",
                                     "X-Frame-Options": "SAMEORIGIN"})
            return response
        url = "/s/" + share["id"] + "/" + quote(path, safe="/")
        if request.url.path.endswith("/") and path:
            url += "/"
        return await proxy(request, url)

    async def thumbnail(request):
        path = safe_path(request.path_params["path"])
        key = request.path_params.get("id")
        if key:
            share = get_share(key)
            require_share(request, share)
            if share["kind"] != "files":
                raise HTTPException(404)
            user_id, token = share["user_id"], ""
            upstream = "/s/" + key + "/" + quote(path)
            mapped = mapped_share_path(share, path)
        else:
            session = owner(request)
            user_id, token = session["user_id"], session["engine_token"]
            mapped, upstream = path, engine_path(path, user_id=user_id)
        ext = PurePosixPath(path).suffix.lower()
        if ext not in IMAGE_TYPES and not MEDIA_TYPES.get(ext, "").startswith("video/"):
            raise HTTPException(404, "没有缩略图")
        headers = {}
        if mapped is not None:
            _, info = await asyncio.to_thread(volume_file, settings.data, user_id, mapped)
            if not stat.S_ISREG(info.st_mode):
                raise HTTPException(404)
            if request.query_params.get("v") == f"{int(info.st_mtime)}-{info.st_size}":
                headers = IMMUTABLE
        result = checked(await engine.request("GET", upstream + "?th=j", token))
        mime = result.headers.get("content-type", "").split(";")[0]
        if mime not in ("image/jpeg", "image/webp", "image/png"):
            raise HTTPException(404, "没有缩略图")
        return Response(result.content, media_type=mime, headers=headers)

    async def html_viewer(request):
        # This document may run inline scripts, but has an opaque origin even if opened directly.
        return FileResponse(Path(__file__).with_name("html_viewer.html"), media_type="text/html", headers={
            "Content-Security-Policy": (
                "sandbox allow-scripts allow-modals allow-popups allow-popups-to-escape-sandbox; "
                "default-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'; "
                "script-src 'unsafe-inline' 'unsafe-eval' blob: https://webapi.amap.com https://*.amap.com; "
                "worker-src blob:; child-src blob:; frame-src 'none'; "
                "style-src 'unsafe-inline' https://*.amap.com; "
                "img-src data: blob: https://*.amap.com https://*.autonavi.com; "
                "connect-src data: blob: https://*.amap.com https://*.autonavi.com; "
                "font-src data: https://*.amap.com; media-src data: blob:"
            ),
            "X-Frame-Options": "SAMEORIGIN",
            "Cache-Control": "no-cache",
        })

    async def index(request):
        path = settings.dist / "index.html"
        if not path.exists():
            return Response("请先运行 npm run build，再启动 File Nest。", status_code=503)
        return FileResponse(path, headers={"Cache-Control": "no-cache"})

    async def http_error(request, exc):
        return JSONResponse({"error": str(exc.detail)}, status_code=exc.status_code, headers=exc.headers)

    routes = [
        Route("/api/status", status), Route("/api/setup", setup, methods=["POST"]),
        Route("/api/html-viewer", html_viewer),
        Route("/api/login", login, methods=["POST"]), Route("/api/logout", logout, methods=["POST"]),
        Route("/api/register", register, methods=["POST"]),
        Route("/api/me", me, methods=["GET", "PUT"]), Route("/api/me/avatar", my_avatar),
        Route("/api/uploads/{id}", cancel_upload, methods=["DELETE"]),
        Route("/api/storage", storage, methods=["GET", "PUT"]),
        Route("/api/me/password", change_password, methods=["POST"]),
        Route("/api/files", files), Route("/api/files/mkdir", mkdir, methods=["POST"]),
        Route("/api/files/move", move, methods=["POST"]), Route("/api/files/delete", delete_files, methods=["POST"]),
        Route("/api/thumb/{path:path}", thumbnail), Route("/api/public/{id}/thumb/{path:path}", thumbnail),
        Route("/api/search", search), Route("/api/notes", notes, methods=["GET", "POST"]),
        Route("/api/archive", archive, methods=["POST"]), Route("/api/archive/{id}", archive),
        Route("/api/notes/{id}/assets/{key}", asset), Route("/api/notes/{id}", note, methods=["GET", "PUT", "DELETE"]),
        Route("/api/shares", shares, methods=["GET", "POST"]), Route("/api/shares/{id}", revoke_share, methods=["DELETE"]),
        Route("/api/public/{id}", public), Route("/api/public/{id}/unlock", unlock, methods=["POST"]),
        Route("/api/public/{id}/assets/{key}", public_asset),
        Route("/engine/files/{path:path}", owner_proxy, methods=["GET", "HEAD", "POST"]),
        Route("/shared/{id}/{path:path}", public_download, methods=["GET", "HEAD"]),
        Route("/", index), Route("/s/{id}", index),
        Mount("/", StaticFiles(directory=str(settings.dist), check_dir=False)),
    ]
    app = Starlette(routes=routes, lifespan=lifespan, exception_handlers={HTTPException: http_error})
    app.add_middleware(SecurityHeaders)
    app.state.settings, app.state.store, app.state.engine = settings, store, engine
    return app
