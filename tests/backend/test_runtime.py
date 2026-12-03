import asyncio
import os
import sqlite3
import threading
import time
from pathlib import Path

import httpx
import pytest
from starlette.exceptions import HTTPException

from file_nest.app import SecurityHeaders, volume_file
from file_nest.config import Settings
from file_nest.storage import StorageCache
from file_nest.store import Store
from test_integration import client, upload


async def test_asgi_stream_retains_chunk_identity():
    chunk = b"file chunk"
    messages = []

    async def endpoint(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": chunk})

    async def send(message):
        messages.append(message)

    await SecurityHeaders(endpoint)({"type":"http", "method":"GET", "path":"/engine/files/a", "headers": []}, None, send)
    assert messages[1]["body"] is chunk
    assert dict(messages[0]["headers"])[b"cache-control"] == b"no-store"


async def test_cache_singleflight_and_mutation_during_scan(tmp_path, monkeypatch):
    from file_nest import storage
    settings = Settings(tmp_path, Path("dist"))
    settings.prepare()
    store = Store(tmp_path / "state/app.db")
    cache = StorageCache(tmp_path, store)
    started, finish = threading.Event(), threading.Event()
    original = storage.scan
    calls = 0

    def scan(*args):
        nonlocal calls
        calls += 1
        result = original(*args)
        if calls == 1:
            started.set()
            finish.wait(5)
        return result

    monkeypatch.setattr(storage, "scan", scan)
    try:
        requests = [asyncio.create_task(cache.get("owner")) for _ in range(8)]
        assert await asyncio.to_thread(started.wait, 3)
        (tmp_path / "files/new").write_bytes(b"three")
        cache.invalidate("owner")
        assert (await cache.get("owner"))[0]["used"] == 5
        finish.set()
        assert all(stats["used"] == 5 for stats, _ in await asyncio.gather(*requests))
        assert calls == 2
    finally:
        finish.set()
        store.close()


def test_sqlite_contention_indexes_and_pruning(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    db = tmp_path / "app.db"
    store = Store(db)
    try:
        assert store.db.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
        assert store.db.execute("PRAGMA synchronous").fetchone()[0] == 1
        indexes = {r["name"] for r in store.all("SELECT name FROM sqlite_master WHERE type='index'")}
        assert {"sessions_expires","shares_note","upload_targets_path"} <= indexes
        store.db.execute("BEGIN IMMEDIATE")
        with ThreadPoolExecutor(1) as pool:
            def writer():
                with sqlite3.connect(db, timeout=4) as connection:
                    connection.execute("INSERT INTO upload_targets VALUES ('owner','a','','a','a','f',1,0)")
            pending = pool.submit(writer)
            time.sleep(.05)
            store.db.execute("COMMIT")
            pending.result()
        store.next_cleanup = 0
        store.cleanup()
        assert not store.one("SELECT * FROM upload_targets")
    finally:
        store.close()


def test_volume_never_serves_external_link(tmp_path):
    root = tmp_path / "files"
    root.mkdir()
    separate = tmp_path / "state"
    separate.mkdir()
    (separate / "example").write_text("private")
    try:
        (root / "linked").symlink_to(separate, target_is_directory=True)
    except OSError:
        if os.name != "nt":
            raise
        import _winapi
        _winapi.CreateJunction(str(separate), str(root / "linked"))
    with pytest.raises(HTTPException) as error:
        volume_file(tmp_path, "owner", "linked/example")
    assert error.value.status_code == 404


@pytest.mark.skipif(os.name != "posix", reason="POSIX creation modes")
@pytest.mark.parametrize("prefix,mode", [("", 0o700), ("/_files", 0o750)])
def test_volume_creation_masks(tmp_path, prefix, mode):
    settings = Settings(tmp_path, Path("dist"), accel_prefix=prefix)
    mask = os.umask(0)
    try:
        settings.prepare()
        path = settings.volume_dir("new")
    finally:
        os.umask(mask)
    assert path.stat().st_mode & 0o777 == mode
    for private in ("state", "assets"):
        assert (tmp_path / private).stat().st_mode & 0o777 == 0o700


@pytest.mark.skipif(os.name != "posix", reason="Linux production event loop")
def test_native_process_starts_under_uvloop_with_private_state(tmp_path):
    import secrets
    from file_nest.engine import Engine
    uvloop = pytest.importorskip("uvloop")

    async def run():
        settings = Settings(tmp_path, Path("dist"))
        settings.prepare()
        engine = Engine(settings)
        try:
            await engine.initialize(secrets.token_urlsafe(20))
            assert (await engine.client.get(engine.url + "/?ls")).status_code == 200
            assert engine.process.returncode is None
            for name in ("copyparty.conf", "copyparty.log", "app.db", "sessions.db", "shares.db"):
                assert (tmp_path / "state" / name).stat().st_mode & 0o077 == 0
        finally:
            await engine.close()

    uvloop.run(run())


def test_literal_search_and_folder_archive_name(client):
    upload(client, "a_b%.txt", b"one")
    upload(client, "axb0.txt", b"two")
    for term in ("_", "%", 'missing"', "*"):
        found = [i["name"] for i in client.get("/api/search", params={"q":term}).json()["items"]]
        assert found == (["a_b%.txt"] if term in ("_","%") else [])
    assert client.post("/api/files/mkdir", json={"name":"Folder"}).is_success
    upload(client, "entry", b"entry", "Folder/")
    ticket = client.post("/api/archive", json={"paths":["Folder"]}).json()["url"]
    assert client.get(ticket).headers["content-disposition"].endswith("Folder.zip")


def test_archive_cap_and_disconnected_engine(client, monkeypatch):
    app = client.app.state
    urls = [client.post("/api/archive", json={"paths":["Folder"]}) for _ in range(11)]
    assert urls[0].is_success and urls[-1].status_code == 429

    async def disconnected(*args, **kwargs):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(app.engine.client, "send", disconnected)
    assert client.get(urls[0].json()["url"]).status_code == 502


def test_native_session_expiry_is_reflected_in_status(client, monkeypatch):
    engine = client.app.state.engine

    async def expired(*args, **kwargs):
        return httpx.Response(401)

    monkeypatch.setattr(engine.client, "request", expired)
    assert client.get("/api/files").status_code == 401
    assert not client.get("/api/status").json()["authenticated"]
