"""Manage an unmodified, pinned Copyparty process. Never buffer file transfers."""
from __future__ import annotations

import asyncio
import json
import os
import secrets
import socket
import shutil
import sys
import time
from argparse import Namespace
from http.cookies import SimpleCookie
from urllib.parse import quote

import httpx
from copyparty.pwhash import PWHash
from starlette.exceptions import HTTPException

from .config import Settings, private_write
from .store import Store

STREAM_TIMEOUT = httpx.Timeout(connect=30, write=180, read=None, pool=30)
HASH_ALGORITHM = "scrypt,13,2,8,1,64"


def password_hash(password: str, salt: str) -> str:
    # Reuse Copyparty's exact password format; disable its plaintext cache here.
    return PWHash(Namespace(ah_alg=HASH_ALGORITHM, ah_salt=salt))._hash(password)


def valid_password(password: object) -> str:
    if not isinstance(password, str) or not 10 <= len(password.encode("utf-8")) <= 64:
        raise HTTPException(400, "密码需为 10–64 个 UTF-8 字节；大小写和空格会原样保留")
    if any(ord(c) < 32 for c in password):
        raise HTTPException(400, "密码不能包含换行或控制字符")
    return password


def safe_path(value: str) -> str:
    if not isinstance(value, str) or "\\" in value or any(ord(c) < 32 for c in value):
        raise HTTPException(400, "路径无效")
    if any(p in (".", "..", ".hist") or (os.name == "nt" and (":" in p or p.endswith((".", " ")))) for p in value.split("/")):
        raise HTTPException(400, "路径无效")
    return value.strip("/")


def volume(user_id: str) -> str:
    return "files" if user_id == "owner" else "u_" + user_id


def engine_path(path: str = "", directory: bool = False, user_id: str = "owner") -> str:
    return "/" + volume(user_id) + "/" + quote(path, safe="/") + ("/" if path and directory else "")


class Engine:
    def __init__(self, settings: Settings, store: Store | None = None):
        self.settings = settings
        self.process: asyncio.subprocess.Process | None = None
        self.url = ""
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(60, read=180), limits=httpx.Limits(max_connections=200, max_keepalive_connections=40), trust_env=False, follow_redirects=False)
        self.lock = asyncio.Lock()
        self.log = None
        self.log_task = None
        self.controller_hash = None
        self.owns_store = store is None
        self.store = store or Store(settings.data / "state/app.db")
        self.controller_token = ""
        self.next_reload_wakeup = 0.0
        identity = settings.identity()
        if identity:
            # Preserve the original account, sessions, physical paths and native shares.
            if "hash" in identity:
                now = time.time()
                self.store.db.execute("INSERT OR IGNORE INTO users (id,username,username_key,password,prefixed,updated,created) VALUES ('owner','admin','admin',?,0,?,?)", (identity["hash"], now, now))
                identity.pop("hash")
            identity.setdefault("controller", secrets.token_urlsafe(32))
            private_write(settings.identity_path, json.dumps(identity))

    async def initialize(self, password: str, username: str = "admin", avatar: bytes | None = None) -> None:
        async with self.lock:
            if self.settings.identity():
                raise HTTPException(409, "已经创建过账号，请直接登录或注册新账号")
            salt = secrets.token_hex(24)
            hashed = await asyncio.to_thread(password_hash, "owner:" + valid_password(password), salt)
            from .accounts import username as check_username
            name, key = check_username(username)
            now = time.time()
            self.store.db.execute("INSERT INTO users (id,username,username_key,password,avatar,updated,created) VALUES ('owner',?,?,?,?,?,?)", (name, key, hashed, avatar, now, now))
            private_write(self.settings.identity_path, json.dumps({"salt": salt, "controller": secrets.token_urlsafe(32)}))
            await self.start()

    async def start(self) -> None:
        identity = self.settings.identity()
        if not identity:
            return
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        data = self.settings.data
        await asyncio.to_thread(self.write_config, port)
        config_path = data / "state/copyparty.conf"
        descriptor = os.open(data / "state/copyparty.log", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        self.log = os.fdopen(descriptor, "ab")
        if os.name == "posix":
            os.fchmod(descriptor, 0o600)

        def limit_log():
            if os.fstat(self.log.fileno()).st_size >= 8 * 1024 * 1024:
                self.log.truncate(0)

        async def monitor_log():
            while True:
                await asyncio.sleep(60)
                await asyncio.to_thread(limit_log)

        limit_log()
        self.log_task = asyncio.create_task(monitor_log())
        command = [sys.executable, "-m", "copyparty", "-c", str(config_path)]
        if os.name == "posix":
            # uvloop does not accept Popen's umask keyword. exec preserves the child PID.
            command = ["/bin/sh", "-c", 'umask 077; exec "$@"', "copyparty", *command]
        self.process = await asyncio.create_subprocess_exec(
            *command, cwd=str(data / "state"), stdout=self.log, stderr=self.log,
        )
        self.url = f"http://127.0.0.1:{port}"
        deadline = asyncio.get_running_loop().time() + 120
        while asyncio.get_running_loop().time() < deadline:
            if self.process.returncode is not None:
                raise RuntimeError("Copyparty 启动失败，请检查数据目录 state/copyparty.log")
            try:
                r = await self.client.get(self.url + "/?ls", timeout=1)
                if r.status_code < 500:
                    return
            except httpx.HTTPError:
                pass
            await asyncio.sleep(0.1)
        raise RuntimeError("Copyparty 启动超时")

    def write_config(self, port: int) -> None:
        identity, data = self.settings.identity(), self.settings.data
        if self.controller_hash is None:
            self.controller_hash = password_hash(identity["controller"], identity["salt"])
        config = f"""[global]
  i: 127.0.0.1
  p: {port}
  e2d
  no-fastboot
  http-only
  no-athumb
  th-mt: 2
  {"no-vthumb" if not shutil.which("ffmpeg") else ""}
  no-mtag-ff
  no-robots
  no-html
  no-readme
  no-logues
  no-dav
  dotpart
  no-bauth
  usernames
  pw-urlp: A
  log-badpwd: 0
  # The gateway throttles the real client; all native requests share loopback.
  ban-pw: no
  ban-pwc: no
  ban-403: no
  ban-404: no
  ban-422: no
  ban-url: no
  rproxy: 0
  ah-alg: {HASH_ALGORITHM}
  ah-salt: {identity['salt']}
  shr: /s
  shr-db: {(data / 'state/shares.db').as_posix()}
  ses-db: {(data / 'state/sessions.db').as_posix()}
  hist: {(data / 'state/index').as_posix()}
  hash-mt: {min(4, os.cpu_count() or 1)}
  xvol
  {"reflink" if self.settings.reflink else "hardlink"}
  hardlink-only
  j: 1
  snap-wri: 30

[accounts]
  controller: {self.controller_hash}
"""
        users = self.store.all("SELECT id,password FROM users")
        for user in users:
            config += f"  {user['id']}: {user['password']}\n"
        # This private account only reloads config and is never exposed by the gateway.
        control = data / "state/control"
        control.mkdir(exist_ok=True, mode=0o700)
        config += f"""
[/control]
  {control.as_posix()}
  accs:
    a: controller
"""
        for user in users:
            user_id = user["id"]
            directory = self.settings.volume_dir(user_id)
            config += f"\n[/{volume(user_id)}]\n  {directory.as_posix()}\n  accs:\n    rwmd.: {user_id}\n"
        private_write(data / "state/copyparty.conf", config)

    async def refresh(self) -> None:
        """Called with the account lock held; native reload leaves transfers running."""
        await self.ensure_ready()
        await asyncio.to_thread(self.write_config, int(self.url.rsplit(":", 1)[1]))
        await self.reload_config()

    async def reload_config(self):
        if not self.controller_token:
            self.controller_token = await self.login(self.settings.identity()["controller"], "controller")
        checked(await self.request("GET", "/?reload=cfg", self.controller_token))

    async def stop(self) -> None:
        if self.process and self.process.returncode is None:
            self.process.terminate()
            try:
                await asyncio.wait_for(self.process.wait(), 5)
            except asyncio.TimeoutError:
                self.process.kill()
                await self.process.wait()
        if self.log_task:
            self.log_task.cancel()
            await asyncio.gather(self.log_task, return_exceptions=True)
            self.log_task = None
        if self.log:
            self.log.close()
            self.log = None

    async def close(self) -> None:
        await self.stop()
        await self.client.aclose()
        if self.owns_store:
            self.store.close()

    async def request(self, method: str, path: str, token: str = "", **kwargs) -> httpx.Response:
        await self.ensure_ready()
        headers = {"PW": token} if token else {}
        # Shared httpx client must never carry cookies between owners and public shares.
        headers["Cookie"] = ""
        headers.update(kwargs.pop("headers", {}))
        try:
            r = await self.client.request(method, self.url + path, headers=headers, **kwargs)
        except httpx.HTTPError as exc:
            raise HTTPException(502, "文件服务暂时不可用，请稍后重试") from exc
        self.store.upstream_status(token, r.status_code)
        return r

    async def ensure_ready(self) -> None:
        if not self.settings.identity():
            raise HTTPException(503, "文件服务尚未就绪")
        if not self.process or self.process.returncode is not None:
            async with self.lock:
                if not self.process or self.process.returncode is not None:
                    await self.stop()
                    try:
                        await self.start()
                    except RuntimeError as exc:
                        raise HTTPException(503, "文件服务重启失败，请检查运行日志") from exc

    async def login(self, password: str, account: str = "owner") -> str:
        if not isinstance(password, str) or len(password.encode("utf-8")) > 64:
            raise HTTPException(401, "密码不正确")
        user = self.store.one("SELECT prefixed FROM users WHERE id=?", (account,))
        native_name = account if user and user["prefixed"] else ""
        r = await self.request("POST", "/", files={"act": (None, "login"), "uname": (None, native_name), "cppwd": (None, password)})
        cookie = SimpleCookie()
        for value in r.headers.get_list("set-cookie"):
            cookie.load(value)
        item = cookie.get("cppwd")
        if not item or item.value == "x":
            raise HTTPException(401, "密码不正确")
        token = item.value
        check = await self.request("GET", "/?ls", token)
        if check.status_code != 200 or check.json().get("acct") != account:
            raise HTTPException(401, "密码不正确")
        return token


def checked(response: httpx.Response) -> httpx.Response:
    if response.status_code >= 400:
        messages = {400: "操作不成功，请检查名称或所选内容", 401: "登录已失效，请重新登录", 403: "没有访问权限", 404: "内容已被移动或删除", 409: "名称冲突，请换一个名称", 413: "内容超过允许大小", 507: "存储空间不足"}
        raise HTTPException(response.status_code, messages.get(response.status_code, "文件操作失败，请稍后重试"))
    return response
