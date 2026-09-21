from __future__ import annotations

import asyncio
import hmac
import json
import logging
import re
import secrets
import shutil
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote, unquote

import httpx
from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.exceptions import HTTPException
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, FileResponse, Response, StreamingResponse
from starlette.routing import Route, Mount
from starlette.staticfiles import StaticFiles

from .config import Settings
from .engine import Engine, checked, engine_path, safe_path, password_hash
from .store import Store
from .texts import ASSET, present_note, sanitize_html

COOKIE = "fn_session"
MAX_JSON = 20 * 1024 * 1024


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


def listing(data: dict, parent: str = "") -> list[dict]:
    result = []
    for group, directory in (("dirs", True), ("files", False)):
        for item in data.get(group, []):
            name = item.get("name") or unquote(item["href"].split("?", 1)[0]).rstrip("/")
            name = name.rsplit("/", 1)[-1]
            result.append({"name": name, "directory": directory, "size": item.get("sz", 0), "modified": item.get("ts", 0), "path": "/".join(filter(None, (parent.strip("/"), name)))})
    return result


class SecurityHeaders(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            allowed_origin = str(request.base_url).rstrip("/")
            if request.headers.get("x-file-nest") != "1" or (origin and origin != allowed_origin):
                return JSONResponse({"error": "请求来源验证失败，请刷新页面后重试"}, status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; connect-src 'self' https: http: data: blob:; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'"
        if request.url.path.startswith(("/api/", "/engine/", "/shared/")):
            response.headers["Cache-Control"] = "no-store"
        return response


def create_app(settings: Settings | None = None) -> Starlette:
    settings = settings or Settings.local()
    settings.prepare()
    store = Store(settings.data / "state/app.db")
    engine = Engine(settings)
    attempts: dict[str, list[float]] = {}
    archive_tickets: dict[str, dict] = {}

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

    def session_response(request, token: str, cookie: str = COOKIE, duration: int = 30 * 86400):
        response = JSONResponse({"ok": True})
        response.set_cookie(cookie, token, httponly=True, secure=request.url.scheme == "https", samesite="strict", max_age=duration)
        return response

    async def status(request):
        session = store.lookup(request.cookies.get(COOKIE, ""), "owner")
        return JSONResponse({"initialized": bool(settings.identity()), "authenticated": bool(session), "setupAllowed": settings.allow_setup, "ready": bool(engine.process and engine.process.returncode is None)})

    async def setup(request):
        if not settings.allow_setup or not request.client or request.client.host not in ("127.0.0.1", "::1", "testclient"):
            raise HTTPException(403, "请在服务器本地运行初始化命令")
        if request.url.hostname not in ("localhost", "127.0.0.1", "::1", "testserver"):
            raise HTTPException(403, "首次设置只能通过本机地址访问")
        data = await body(request, 4096)
        await engine.initialize(data.get("password", ""))
        token = await engine.login(data["password"])
        return session_response(request, store.session("owner", token))

    async def login(request):
        throttle(request)
        data = await body(request, 4096)
        if not settings.identity():
            raise HTTPException(409, "请先设置访问密码")
        token = await engine.login(data.get("password", ""))
        return session_response(request, store.session("owner", token))

    async def logout(request):
        value = request.cookies.get(COOKIE, "")
        store.db.execute("DELETE FROM sessions WHERE id=?", (store.digest(value),))
        response = JSONResponse({"ok": True})
        response.delete_cookie(COOKIE)
        return response

    async def files(request):
        session = owner(request)
        path = safe_path(request.query_params.get("path", ""))
        r = checked(await engine.request("GET", engine_path(path, True) + "?ls&dots", session["engine_token"]))
        return JSONResponse({"items": listing(r.json(), path), "path": path})

    async def mkdir(request):
        session = owner(request)
        data = await body(request, 8192)
        path = safe_path(data.get("path", ""))
        name = safe_path(data.get("name", ""))
        if not name or "/" in name:
            raise HTTPException(400, "请填写一个有效的文件夹名称")
        checked(await engine.request("POST", engine_path(path, True), session["engine_token"], files={"act": (None, "mkdir"), "name": (None, name)}))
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
        checked(await engine.request("POST", engine_path(src) + "?" + op + "=" + quote("/files/" + dst, safe=""), session["engine_token"]))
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
        checked(await engine.request("POST", "/files/?delete", session["engine_token"], json=["/files/" + p for p in paths]))
        return JSONResponse({"ok": True})

    async def search(request):
        session = owner(request)
        query = request.query_params.get("q", "").strip()
        if not query or len(query) > 200:
            return JSONResponse({"items": []})
        # Quote input for the engine's search syntax instead of executing raw operators.
        escaped = query.replace('"', '').replace("\\", "")
        r = checked(await engine.request("POST", "/files/?srch", session["engine_token"], json={"q": 'name like "*' + escaped + '*"', "n": 250}))
        items = []
        for item in r.json().get("hits", []):
            path = unquote(item["rp"]).removeprefix("files/")
            items.append({"name": path.rsplit("/", 1)[-1], "path": path, "size": item.get("sz", 0), "modified": item.get("ts", 0), "directory": False})
        return JSONResponse({"items": items, "truncated": len(items) >= 250})

    async def proxy(request, upstream: str, token: str = "", download: bool = False):
        await engine.ensure_ready()
        headers = {"Cookie": "", "PW": token}
        for key in ("range", "if-range", "content-type", "content-length", "x-up2k-hash", "x-up2k-wark", "x-up2k-subc"):
            if key in request.headers:
                headers[key] = request.headers[key]
        headers["Accept-Encoding"] = "identity"
        content = request.stream() if request.method not in ("GET", "HEAD") else None
        req = engine.client.build_request(request.method, engine.url + upstream, headers=headers, content=content)
        try:
            response = await engine.client.send(req, stream=True)
        except httpx.HTTPError:
            raise HTTPException(502, "传输暂时中断，请重试")
        if response.status_code >= 400:
            await response.aclose()
            raise HTTPException(response.status_code, "传输失败，内容可能已失效或没有访问权限")
        outgoing = {k: v for k, v in response.headers.items() if k.lower() in {"content-type", "content-length", "content-disposition", "content-range", "accept-ranges", "etag", "last-modified"}}
        if download:
            outgoing["content-type"] = "application/octet-stream"
            if "content-disposition" not in outgoing:
                outgoing["content-disposition"] = "attachment"
            elif "?zip" not in upstream:
                # Keep the RFC 5987 UTF-8 name. Older WebKit ports otherwise choose
                # Copyparty's lossy ASCII fallback instead of the Unicode URL name.
                extended = re.search(r"filename\*=([^;]+)", outgoing["content-disposition"], re.I)
                if extended:
                    outgoing["content-disposition"] = "attachment; filename*=" + extended[1]
        return StreamingResponse(response.aiter_raw(), status_code=response.status_code, headers=outgoing, background=BackgroundTask(response.aclose))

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
            if len(archive_tickets) >= 100:
                raise HTTPException(429, "下载任务过多，请稍后再试")
            key = secrets.token_urlsafe(24)
            archive_tickets[key] = {"owner": session["id"], "expires": time.time() + 300, "parent": parents.pop(), "names": [p.rpartition('/')[2] for p in paths]}
            return JSONResponse({"url": "/api/archive/" + key})
        ticket = archive_tickets.get(request.path_params["id"])
        if not ticket or ticket["expires"] < time.time() or ticket["owner"] != session["id"]:
            raise HTTPException(404, "下载链接已失效，请重新选择下载")
        await engine.ensure_ready()
        req = engine.client.build_request("POST", engine.url + engine_path(ticket["parent"], True) + "?zip", headers={"PW": session["engine_token"], "Cookie": "", "Accept-Encoding": "identity"}, files={"act": (None, "zip"), "files": (None, "\n".join(quote(n, safe="") for n in ticket["names"]))})
        response = await engine.client.send(req, stream=True)
        if response.status_code >= 400:
            await response.aclose()
            raise HTTPException(response.status_code, "打包下载失败，请重新选择内容")
        return StreamingResponse(response.aiter_raw(), media_type="application/zip", headers={"Content-Disposition": "attachment; filename=File-Nest.zip"}, background=BackgroundTask(response.aclose))

    async def owner_proxy(request):
        session = owner(request)
        path = safe_path(request.path_params.get("path", ""))
        trailing = request.url.path.endswith("/")
        url = engine_path(path, trailing)
        params = request.query_params
        if request.method in ("GET", "HEAD"):
            # All file reads are downloads. No uploaded HTML, preview or engine UI execution.
            url += "?zip" if "zip" in params else "?dl"
        return await proxy(request, url, session["engine_token"], request.method in ("GET", "HEAD"))

    def note_by_id(note_id):
        if not isinstance(note_id, str) or not re.fullmatch(r"[a-f0-9]{32}", note_id):
            raise HTTPException(404, "文本不存在或已删除")
        note = store.one("SELECT * FROM notes WHERE id=?", (note_id,))
        if not note:
            raise HTTPException(404, "文本不存在或已删除")
        return note

    async def notes(request):
        owner(request)
        if request.method == "GET":
            q = request.query_params.get("q", "")[:200]
            # Bound each preview; the full document is fetched only when opened.
            rows = store.all("SELECT id,kind,substr(text,1,200) AS excerpt,substr(html,1,6000) AS html,revision,created,updated FROM notes WHERE instr(lower(text),lower(?))>0 ORDER BY updated DESC", (q,))
            items = []
            for row in rows:
                item = present_note(row)
                item["previewHtml"] = item.pop("html")
                items.append(item)
            return JSONResponse({"items": items})
        return await save_note(request)

    async def save_note(request, note_id=None):
        owner(request)
        data = await body(request)
        previous = note_by_id(note_id) if note_id else None
        if previous and data.get("revision") != previous["revision"]:
            raise HTTPException(409, "这条文本已在其他页面更新，请重新打开后再修改")
        note_id = note_id or secrets.token_hex(16)
        kind, text, html = data.get("kind"), data.get("text", ""), data.get("html", "")
        if not isinstance(text, str) or not isinstance(html, str) or kind not in ("plain", "rich"):
            raise HTTPException(400, "文本格式无效")
        if len(text.encode("utf-8")) > 2 * 1024 * 1024:
            raise HTTPException(413, "文本正文不能超过 2 MB")
        assets = settings.data / "assets" / note_id
        if kind == "rich":
            html = sanitize_html(html, assets)
        else:
            html = ""
        now = time.time()
        if previous:
            row = store.db.execute("UPDATE notes SET kind=?,text=?,html=?,updated=?,revision=revision+1 WHERE id=? AND revision=?", (kind, text, html, now, note_id, previous["revision"]))
            if not row.rowcount:
                raise HTTPException(409, "文本已更新，请重新打开")
        else:
            store.db.execute("INSERT INTO notes (id,title,kind,text,html,created,updated) VALUES (?,?,?,?,?,?,?)", (note_id, "", kind, text, html, now, now))
        if assets.exists():
            for file in assets.iterdir():
                if ASSET.fullmatch(file.name) and "asset:" + file.name not in html:
                    file.unlink()
        return JSONResponse(present_note(note_by_id(note_id)), status_code=200 if previous else 201)

    async def note(request):
        owner(request)
        note_id = request.path_params["id"]
        value = note_by_id(note_id)
        if request.method == "GET":
            return JSONResponse(present_note(value))
        if request.method == "PUT":
            return await save_note(request, note_id)
        store.db.execute("DELETE FROM shares WHERE note_id=?", (note_id,))
        store.db.execute("DELETE FROM notes WHERE id=?", (note_id,))
        directory = settings.data / "assets" / note_id
        if re.fullmatch(r"[a-f0-9]{32}", note_id) and directory.is_dir():
            shutil.rmtree(directory)
        return JSONResponse({"ok": True})

    def asset_response(note, key):
        if not ASSET.fullmatch(key) or "asset:" + key not in note["html"]:
            raise HTTPException(404, "图片不存在")
        path = settings.data / "assets" / note["id"] / key
        if not path.is_file():
            raise HTTPException(404, "图片不存在")
        return FileResponse(path)

    async def asset(request):
        owner(request)
        return asset_response(note_by_id(request.path_params["id"]), request.path_params["key"])

    def get_share(key):
        share = store.one("SELECT * FROM shares WHERE id=?", (key,))
        if not share or (share["expires"] and share["expires"] <= time.time()):
            raise HTTPException(404, "分享已失效或不存在")
        return share

    def require_share(request, share):
        if share["password"] and not store.lookup(request.cookies.get("fn_share_" + share["id"], ""), "share:" + share["id"]):
            raise HTTPException(401, "请输入分享密码")

    def public_share(share):
        result = {k: share[k] for k in ("id", "kind", "title", "created", "expires")} | {"protected": bool(share["password"]), "paths": json.loads(share["paths"])}
        if share["kind"] == "note":
            result["title"] = "文本分享"
        return result

    async def shares(request):
        session = owner(request)
        if request.method == "GET":
            # Excerpts belong only to the authenticated owner's list, never locked public metadata.
            rows = store.all("SELECT shares.*, substr(notes.text,1,200) AS excerpt FROM shares LEFT JOIN notes ON shares.note_id=notes.id ORDER BY shares.created DESC")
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
            note_by_id(note_id)
            title = "文本分享"
        elif kind == "files":
            paths = data.get("paths", [])
            if not isinstance(paths, list) or not 1 <= len(paths) <= 1000:
                raise HTTPException(400, "请选择要分享的内容")
            paths = [safe_path(p) + ("/" if p.endswith("/") else "") for p in paths]
            title = paths[0].rstrip("/").rsplit("/", 1)[-1] if len(paths) == 1 else f"{len(paths)} 个文件"
            checked(await engine.request("POST", "/files/?share", session["engine_token"], json={"k": key, "vp": ["/files/" + p for p in paths], "perms": ["read", "get"], "exp": str(minutes), "pw": ""}))
        else:
            raise HTTPException(400, "分享类型无效")
        store.db.execute("INSERT INTO shares VALUES (?,?,?,?,?,?,?,?,?)", (key, kind, title, json.dumps(paths), note_id, hashed, salt, now, now + minutes * 60 if minutes else 0))
        return JSONResponse(public_share(get_share(key)), status_code=201)

    async def revoke_share(request):
        session = owner(request)
        key = request.path_params["id"]
        share = store.one("SELECT * FROM shares WHERE id=?", (key,))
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
            return JSONResponse({"share": public_share(share), "locked": True})
        if share["kind"] == "note":
            return JSONResponse({"share": public_share(share), "note": present_note(note_by_id(share["note_id"]), share["id"])})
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
        return asset_response(note_by_id(share["note_id"]), request.path_params["key"])

    async def public_download(request):
        share = get_share(request.path_params["id"])
        require_share(request, share)
        if share["kind"] != "files":
            raise HTTPException(404)
        path = safe_path(request.path_params.get("path", ""))
        url = "/s/" + share["id"] + "/" + quote(path, safe="/")
        if request.url.path.endswith("/") and path:
            url += "/"
        url += "?zip" if "zip" in request.query_params else "?dl"
        return await proxy(request, url, download=True)

    async def index(request):
        path = settings.dist / "index.html"
        if not path.exists():
            return Response("请先运行 npm run build，再启动 File Nest。", status_code=503)
        return FileResponse(path, headers={"Cache-Control": "no-cache"})

    async def http_error(request, exc):
        return JSONResponse({"error": str(exc.detail)}, status_code=exc.status_code, headers=exc.headers)

    routes = [
        Route("/api/status", status), Route("/api/setup", setup, methods=["POST"]),
        Route("/api/login", login, methods=["POST"]), Route("/api/logout", logout, methods=["POST"]),
        Route("/api/files", files), Route("/api/files/mkdir", mkdir, methods=["POST"]),
        Route("/api/files/move", move, methods=["POST"]), Route("/api/files/delete", delete_files, methods=["POST"]),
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
