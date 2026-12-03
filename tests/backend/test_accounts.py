"""Account isolation exercises the real Copyparty accounts and volume permissions."""
import base64
import io
import json
import sqlite3
import time
from pathlib import Path

import httpx
import pytest
from PIL import Image
from starlette.testclient import TestClient

from file_nest.app import create_app
from file_nest.config import Settings, private_write
from file_nest.engine import password_hash, volume
from file_nest.store import Store
from test_integration import upload, HEADERS

PASSWORD = "Accounts-Test_Aa:9m-Qz"


@pytest.fixture(scope="module")
def accounts(tmp_path_factory):
    root = tmp_path_factory.mktemp("accounts")
    app = create_app(Settings(root, Path("dist"), test_mode=True))
    with TestClient(app) as client:
        client.headers.update(HEADERS)
        a = client.post("/api/setup", json={"username": "Alice", "password": PASSWORD})
        assert a.status_code == 200, a.text
        alice = dict(client.cookies)
        b = client.post("/api/register", json={"username": "Bob", "password": PASSWORD})
        assert b.status_code == 200, b.text
        bob = dict(client.cookies)
        yield client, alice, bob, b.json()["user"]["id"]


def switch(client, cookies):
    client.cookies.clear()
    client.cookies.update(cookies)


def test_native_accounts_upload_search_moves_and_files_are_isolated(accounts):
    c, alice, bob, bob_id = accounts
    switch(c, alice)
    upload(c, "private-alice.txt", b"alice")
    switch(c, bob)
    assert c.get("/api/files").json()["items"] == []
    assert c.get("/engine/files/private-alice.txt?dl").status_code == 404
    assert c.get("/api/search?q=private-alice").json()["items"] == []
    upload(c, "private-bob.txt", b"bob")
    assert c.get("/engine/files/private-bob.txt?dl").content == b"bob"
    assert c.post("/api/files/mkdir", json={"name": "中文目录"}).status_code == 200
    assert c.post("/api/files/move", json={"from": "private-bob.txt", "to": "中文目录/新名字.txt"}).status_code == 200
    assert c.get("/engine/files/中文目录/新名字.txt?dl").content == b"bob"
    assert any(x["path"] == "中文目录/新名字.txt" for x in c.get("/api/search?q=新名字").json()["items"])
    store, engine = c.app.state.store, c.app.state.engine
    native = store.lookup(c.cookies["fn_session"], "owner")["engine_token"]
    # Direct native request must also deny Alice's volume, independent of gateway mapping.
    with httpx.Client(trust_env=False) as h:
        assert h.get(engine.url + "/files/?ls", headers={"PW": native}).status_code == 403
        assert h.get(engine.url + "/control/?ls", headers={"PW": native}).status_code == 403
    assert c.get("/api/files", headers={"X-File-Nest-User": "owner"}).status_code == 401
    for path in ("../files/private-alice.txt", "%2e%2e%2ffiles/private-alice.txt", "..%5cfiles%5cprivate-alice.txt"):
        assert c.get("/engine/files/" + path + "?dl").status_code in (400, 404)
    assert (c.app.state.settings.data / "users" / bob_id / "files/中文目录/新名字.txt").read_bytes() == b"bob"


def test_notes_assets_shares_archives_are_scoped(accounts):
    c, alice, bob, _ = accounts
    switch(c, alice)
    note = c.post("/api/notes", json={"kind": "plain", "text": "Alice secret", "html": ""}).json()
    share = c.post("/api/shares", json={"kind": "note", "noteId": note["id"]}).json()
    file_share = c.post("/api/shares", json={"kind": "files", "paths": ["private-alice.txt"]}).json()
    archive = c.post("/api/archive", json={"paths": ["private-alice.txt"]}).json()["url"]
    switch(c, bob)
    assert c.get("/api/notes").json()["items"] == []
    assert c.get("/api/shares").json()["items"] == []
    for method in (c.get, c.delete):
        assert method("/api/notes/" + note["id"]).status_code == 404
    assert c.put("/api/notes/" + note["id"], json={"revision": 1, "kind": "plain", "text": "attack"}).status_code == 404
    assert c.get(f"/api/notes/{note['id']}/assets/{'a'*64}.png").status_code == 404
    assert c.delete("/api/shares/" + share["id"]).status_code == 404
    assert c.post("/api/shares", json={"kind": "note", "noteId": note["id"]}).status_code == 404
    assert c.get(archive).status_code == 404
    # Deliberately shared content is available; private APIs remain isolated.
    assert c.get("/api/public/" + share["id"]).json()["note"]["text"] == "Alice secret"
    assert c.get(f"/shared/{file_share['id']}/private-alice.txt").content == b"alice"
    upload(c, "bob-shared.txt", b"bob shared")
    shared = c.post("/api/shares", json={"kind": "files", "paths": ["bob-shared.txt"]})
    assert shared.status_code == 201, shared.text
    c.cookies.clear()
    assert c.get(f"/shared/{shared.json()['id']}/bob-shared.txt").content == b"bob shared"
    assert c.get("/api/me/avatar").status_code == 401


def test_profile_avatar_validation_username_conflicts(accounts):
    c, alice, bob, _ = accounts
    switch(c, bob)
    assert c.put("/api/me", json={"username": "ALICE"}).status_code == 409
    assert c.post("/api/register", json={"username": "ａｌｉｃｅ", "password": PASSWORD}).status_code == 409
    fake = "data:image/png;base64," + base64.b64encode(b"<svg onload='alert(1)'/>").decode()
    assert c.put("/api/me", json={"username": "Bob", "avatar": fake}).status_code == 400
    data = io.BytesIO()
    Image.new("RGB", (20, 30), (30, 110, 220)).save(data, format="PNG")
    picture = "data:image/png;base64," + base64.b64encode(data.getvalue()).decode()
    response = c.put("/api/me", json={"username": "小明", "avatar": picture})
    assert response.status_code == 200 and response.json()["avatar"], response.text
    avatar = c.get("/api/me/avatar")
    assert avatar.headers["content-type"] == "image/png"
    assert Image.open(io.BytesIO(avatar.content)).size == (256, 256)
    switch(c, alice)
    assert c.get("/api/me/avatar").status_code == 404
    switch(c, bob)
    assert c.put("/api/me", json={"username": "Bob", "avatar": ""}).json()["avatar"] is False


def test_password_changes_revoke_only_own_sessions(accounts):
    c, alice, bob, _ = accounts
    switch(c, bob)
    assert c.post("/api/me/password", json={"currentPassword": "wrong", "password": PASSWORD + "2"}).status_code == 400
    result = c.post("/api/me/password", json={"currentPassword": PASSWORD, "password": PASSWORD + "2"})
    assert result.status_code == 200, result.text
    assert c.get("/api/files").status_code == 200
    switch(c, bob)
    assert c.get("/api/files").status_code == 401
    switch(c, alice)
    assert c.get("/api/files").status_code == 200
    c.cookies.clear()
    assert c.post("/api/login", json={"username": "Bob", "password": PASSWORD}).status_code == 401
    assert c.post("/api/login", json={"username": "Bob", "password": PASSWORD + "2"}).status_code == 200
    assert c.get("/engine/files/中文目录/新名字.txt?dl").content == b"bob"


def test_legacy_migration_preserves_password_files_notes_and_sessions(tmp_path):
    settings = Settings(tmp_path, Path("dist"))
    settings.prepare()
    private_write(settings.identity_path, json.dumps({"salt": "legacy-test-salt", "hash": password_hash(PASSWORD, "legacy-test-salt")}))
    (tmp_path / "files/legacy.txt").write_text("original data", encoding="utf-8")
    note_id = "a" * 32
    # Exact former schema: migration must add ownership without discarding rows.
    old_session = "legacy-session-for-test"
    with sqlite3.connect(tmp_path / "state/app.db") as old:
        old.executescript("""
            CREATE TABLE notes (id TEXT PRIMARY KEY,title TEXT NOT NULL,kind TEXT NOT NULL,text TEXT NOT NULL,html TEXT NOT NULL,revision INTEGER NOT NULL DEFAULT 1,created REAL NOT NULL,updated REAL NOT NULL);
            CREATE TABLE sessions (id TEXT PRIMARY KEY,scope TEXT NOT NULL,engine_token TEXT NOT NULL,expires REAL NOT NULL);
            CREATE TABLE shares (id TEXT PRIMARY KEY,kind TEXT NOT NULL,title TEXT NOT NULL,paths TEXT NOT NULL DEFAULT '[]',note_id TEXT,password TEXT NOT NULL DEFAULT '',salt TEXT NOT NULL DEFAULT '',created REAL NOT NULL,expires REAL NOT NULL DEFAULT 0);
        """)
        old.execute("INSERT INTO notes (id,title,kind,text,html,created,updated) VALUES (?,'Old title','plain','old note','',1,1)", (note_id,))
        old.execute("INSERT INTO sessions VALUES (?,'owner','',?)", (Store.digest(old_session), time.time() + 86400))
        old.execute("INSERT INTO shares VALUES ('legacy-share','note','Old title','[]',?,'','',1,0)", (note_id,))
    for _ in range(2):
        with TestClient(create_app(settings)) as c:
            c.headers.update(HEADERS)
            c.cookies.set("fn_session", old_session)
            assert c.get("/api/status").json()["user"]["username"] == "admin"
            c.cookies.clear()
            assert c.post("/api/login", json={"username": "admin", "password": PASSWORD}).status_code == 200
            assert c.get("/engine/files/legacy.txt?dl").text == "original data"
            assert c.get("/api/notes/" + note_id).json()["text"] == "old note"
            assert c.get("/api/public/legacy-share").json()["note"]["text"] == "old note"
    assert "hash" not in settings.identity()
