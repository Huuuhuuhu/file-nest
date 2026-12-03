"""Integration tests run an actual pinned Copyparty, never a fake file API."""
import base64
import hashlib
import json
import secrets
from pathlib import Path

import pytest
import httpx
from starlette.testclient import TestClient

from file_nest.app import create_app
from file_nest.config import Settings

PASSWORD = "Local-Test_Aa:9m-Qz"
HEADERS = {"X-File-Nest": "1"}


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    root = tmp_path_factory.mktemp("file-nest")
    dist = root / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("File Nest", encoding="utf-8")
    app = create_app(Settings(root / "data", dist, test_mode=True))
    with TestClient(app) as c:
        c.headers.update(HEADERS)
        response = c.post("/api/setup", json={"password": PASSWORD})
        assert response.status_code == 200, (response.text, (root / "data/state/copyparty.log").read_text("utf-8", errors="replace")[-2500:])
        yield c


def upload(c, name: str, content: bytes, folder="", upload_id=None):
    hashes = [base64.urlsafe_b64encode(hashlib.sha512(content[i:i+1048576]).digest()[:33]).decode() for i in range(0, len(content), 1048576)]
    req = {"name": name, "size": len(content), "lmod": 1780000000, "hash": hashes}
    if upload_id:
        req["uploadId"] = upload_id
    url = "/engine/files/" + folder
    handshake = c.post(url, json=req)
    assert handshake.status_code == 200, handshake.text
    state = handshake.json()
    for hash_ in state["hash"]:
        index = hashes.index(hash_)
        r = c.post(url, content=content[index*1048576:(index+1)*1048576], headers={"X-Up2k-Hash": hash_, "X-Up2k-Wark": state["wark"], "Content-Type": "application/octet-stream"})
        assert r.status_code == 200, r.text
    req["name"] = state["name"]
    finish = c.post(url, json=req)
    assert finish.status_code == 200, finish.text
    assert finish.json()["hash"] == []
    return state["name"]


def test_distinct_uploads_keep_numbered_copies_and_retries_are_idempotent(client):
    import uuid
    content = b"same bytes should still create a separate named copy"
    first, second, third = [str(uuid.uuid4()) for _ in range(3)]
    assert upload(client, "copies.txt", content, upload_id=first) == "copies.txt"
    assert upload(client, "copies.txt", content, upload_id=second) == "copies (1).txt"
    assert upload(client, "copies (1).txt", content, upload_id=second) == "copies (1).txt"
    assert upload(client, "copies.txt", b"different bytes", upload_id=third) == "copies (2).txt"
    assert client.get('/engine/files/copies.txt?dl').content == content
    assert client.get('/engine/files/copies (1).txt?dl').content == content
    assert client.get('/engine/files/copies (2).txt?dl').content == b"different bytes"
    assert len([i for i in client.get('/api/files').json()['items'] if i['name'].startswith('copies')]) == 3


def test_upload_name_binding_survives_store_reopen_and_rejects_changed_content(client):
    import uuid
    from file_nest.store import Store
    from file_nest.uploads import bind_target
    task = str(uuid.uuid4())
    content = b"resume me"
    h = base64.urlsafe_b64encode(hashlib.sha512(content).digest()[:33]).decode()
    payload = {'uploadId': task, 'name': 'pending.txt', 'size': len(content), 'lmod': 1780000000, 'hash': [h]}
    state = client.post('/engine/files/', json=payload).json()
    assert state['hash'] == [h]
    reopened = Store(client.app.state.settings.data / 'state/app.db')
    try:
        retry = dict(payload)
        assert bind_target(reopened, client.app.state.settings.data, 'owner', '', retry) == task
        assert retry['name'] == 'pending.txt'
    finally:
        reopened.close()
    changed = {**payload, 'size': 99}
    assert client.post('/engine/files/', json=changed).status_code == 409
    invalid = {**payload, 'uploadId': str(uuid.uuid4()), 'name': '../escape.txt'}
    assert client.post('/engine/files/', json=invalid).status_code == 400
    assert upload(client, 'pending.txt', content, upload_id=task) == 'pending.txt'


def test_upload_cannot_request_replacing_existing_content(client):
    upload(client, 'protected.txt', b'keep this')
    h = base64.urlsafe_b64encode(hashlib.sha512(b'new').digest()[:33]).decode()
    r = client.post('/engine/files/', json={'name':'protected.txt', 'size':3, 'lmod':1780000000, 'hash':[h], 'replace':True})
    assert r.status_code == 200
    assert r.json()['name'] != 'protected.txt'
    assert client.get('/engine/files/protected.txt?dl').content == b'keep this'


def test_auth_password_case_and_session(client):
    assert client.get("/api/status").json()["authenticated"]
    assert client.post("/api/setup", json={"password": PASSWORD}).status_code == 409


def test_private_access_and_csrf(client):
    saved = dict(client.cookies)
    client.cookies.clear()
    for path in ("/api/files", "/api/notes", "/api/shares", "/engine/files/a?dl"):
        assert client.get(path).status_code == 401
    assert client.post("/api/login", json={"password": PASSWORD.lower()}).status_code == 401
    r = client.post("/api/login", json={"password": PASSWORD})
    assert r.status_code == 200
    assert "HttpOnly" in r.headers["set-cookie"]
    assert PASSWORD not in r.headers["set-cookie"]
    assert client.post("/api/files/mkdir", json={"name": "unsafe"}, headers={"origin": "https://attacker.invalid"}).status_code == 403
    assert client.post("/api/files/mkdir", json={"name": "unsafe"}, headers={"x-file-nest": ""}).status_code == 403


def test_up2k_resume_integrity_range_and_download(client):
    content = secrets.token_bytes(2 * 1048576 + 71)
    hashes = [base64.urlsafe_b64encode(hashlib.sha512(content[i:i+1048576]).digest()[:33]).decode() for i in range(0, len(content), 1048576)]
    req = {"name": "续传 AA-test.bin", "size": len(content), "lmod": 1780000000, "hash": hashes}
    first = client.post("/engine/files/", json=req)
    assert first.status_code == 200, first.text
    state = first.json()
    r = client.post("/engine/files/", content=content[:1048576], headers={"X-Up2k-Hash": hashes[0], "X-Up2k-Wark": state["wark"], "Content-Type": "application/octet-stream"})
    assert r.status_code == 200, r.text
    resumed = client.post("/engine/files/", json=req).json()
    assert set(resumed["hash"]) == set(hashes[1:])
    upload(client, req["name"], content)
    downloaded = client.get("/engine/files/续传 AA-test.bin?dl")
    assert downloaded.content == content
    assert "attachment" in downloaded.headers["content-disposition"]
    ranged = client.get("/engine/files/续传 AA-test.bin?dl", headers={"Range": "bytes=10-29"})
    assert ranged.status_code == 206 and ranged.content == content[10:30]


def test_empty_repeated_chunk_conflicts_and_unsafe_filenames(client):
    upload(client, "empty.txt", b"")
    repeated = b"b" * 3 * 1048576
    upload(client, "repeated.bin", repeated)
    assert client.get("/engine/files/repeated.bin?dl").content == repeated
    first = upload(client, "same.txt", b"first")
    second = upload(client, "same.txt", b"second")
    assert first != second
    assert client.get("/engine/files/same.txt?dl").content == b"first"
    invalid = client.post('/engine/files/', json={"name": "<script>alert(1)</script>.txt", "size": 0, "lmod": 0, "hash": []})
    assert invalid.status_code == 400  # Slashes in a file name are invalid on both platforms.


def test_storage_breakdown_disk_info_and_quota(client):
    before = client.get("/api/storage")
    assert before.status_code == 200, before.text
    initial = before.json()
    assert initial["used"] == sum(item["bytes"] for item in initial["breakdown"])
    assert initial["files"] == sum(item["files"] for item in initial["breakdown"])
    assert initial["disk"]["total"] is not None
    limit = initial["used"] + 1
    assert client.put("/api/storage", json={"limit": limit}).status_code == 200
    body = {"name": "over-quota.txt", "size": 2, "lmod": 1780000000, "hash": ["AA"]}
    rejected = client.post("/engine/files/", json=body)
    assert rejected.status_code == 507, rejected.text
    assert client.put("/api/storage", json={"limit": 0}).status_code == 200
    assert client.put("/api/storage", json={"limit": initial["used"] - 1}).status_code == 409


def test_file_operations_and_search(client):
    assert client.post("/api/files/mkdir", json={"path": "", "name": "资料"}).status_code == 200
    upload(client, "A%20 #文档.md", b"## source", "资料/")
    listing = client.get("/api/files?path=资料")
    assert listing.status_code == 200, listing.text
    assert any(i["name"] == "A%20 #文档.md" for i in listing.json()["items"])
    r = client.post("/api/files/move", json={"from": "资料/A%20 #文档.md", "to": "资料/重命名.md"})
    assert r.status_code == 200, r.text
    assert client.get("/engine/files/资料/重命名.md?dl").content == b"## source"
    search = client.get("/api/search?q=重命名")
    assert search.status_code == 200, search.text
    assert any(i["name"] == "重命名.md" for i in search.json()["items"]), search.text
    assert client.post("/api/files/move", json={"from": "资料/重命名.md", "to": "copy.md", "copy": True}).status_code == 200
    assert client.post("/api/files/delete", json={"paths": ["copy.md"]}).status_code == 200
    assert client.get("/engine/files/copy.md?dl").status_code == 404
    assert client.post("/api/files/mkdir", json={"path": "../state", "name": "no"}).status_code == 400


def test_selected_archive_keeps_only_selected_files(client):
    import io
    import zipfile
    upload(client, "打包 甲.txt", b"A")
    upload(client, "打包%乙.txt", b"B")
    ticket = client.post('/api/archive', json={"paths": ["打包 甲.txt", "打包%乙.txt"]})
    assert ticket.status_code == 200, ticket.text
    url = ticket.json()["url"]
    response = client.get(url)
    assert response.status_code == 200, response.text[:100]
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert set(archive.namelist()) == {"打包 甲.txt", "打包%乙.txt"}
    cookie = dict(client.cookies)
    client.cookies.clear()
    assert client.get(url).status_code == 401
    client.cookies.update(cookie)


def test_plain_text_exact_roundtrip_and_revision(client):
    source = "## Aa:Title\r\n\n\t- Item  \n```py\nx = '<script>'\n```\n\n"
    r = client.post("/api/notes", json={"kind": "plain", "text": source, "html": ""})
    assert r.status_code == 201, r.text
    note = r.json()
    assert 'title' not in note
    assert client.app.state.store.one('SELECT title FROM notes WHERE id=?', (note['id'],))['title'] == ''
    assert note["text"] == source and note["html"] == ""
    assert client.get("/api/notes/" + note["id"]).json()["text"] == source
    note["text"] += "new"
    assert client.put("/api/notes/" + note["id"], json=note).status_code == 200
    assert client.put("/api/notes/" + note["id"], json=note).status_code == 409
    assert any(n["id"] == note["id"] for n in client.get("/api/notes?q=Aa:Title").json()["items"])
    preview = next(n for n in client.get('/api/notes').json()['items'] if n['id'] == note['id'])
    assert preview['previewHtml'] == '' and preview['excerpt'] == note['text'][:200]


def test_legacy_titles_are_not_displayed_searched_or_exposed_in_note_shares(client):
    response = client.post('/api/notes', json={'kind': 'plain', 'text': '保留完整正文', 'html': ''})
    note = response.json()
    client.app.state.store.db.execute('UPDATE notes SET title=? WHERE id=?', ('旧标题独有关键词', note['id']))
    assert 'title' not in client.get('/api/notes/' + note['id']).json()
    assert client.get('/api/notes?q=旧标题独有关键词').json()['items'] == []
    assert client.put('/api/notes/' + note['id'], json=note).json()['text'] == '保留完整正文'
    share = client.post('/api/shares', json={'kind': 'note', 'noteId': note['id'], 'password': 'Title-Test-Aa'}).json()
    assert share['title'] == '文本分享'
    owner_share = next(s for s in client.get('/api/shares').json()['items'] if s['id'] == share['id'])
    assert owner_share['excerpt'] == '保留完整正文'
    locked = client.get('/api/public/' + share['id']).json()
    assert locked['locked'] and 'excerpt' not in locked['share'] and 'note' not in locked
    assert '旧标题独有关键词' not in json.dumps(locked, ensure_ascii=False)


def test_file_moves_keep_existing_targets_and_reject_recursive_destinations(client):
    assert client.post('/api/files/mkdir', json={'name': '移动目标'}).status_code == 200
    assert client.post('/api/files/mkdir', json={'path': '移动目标', 'name': '子目录'}).status_code == 200
    upload(client, '禁止覆盖.txt', b'source')
    upload(client, '禁止覆盖.txt', b'existing', '移动目标/')
    result = client.post('/api/files/move', json={'from': '禁止覆盖.txt', 'to': '移动目标/禁止覆盖.txt'})
    assert result.status_code >= 400
    assert client.get('/engine/files/禁止覆盖.txt?dl').content == b'source'
    assert client.get('/engine/files/移动目标/禁止覆盖.txt?dl').content == b'existing'
    for copy in (False, True):
        assert client.post('/api/files/move', json={'from': '移动目标', 'to': '移动目标/子目录/移动目标', 'copy': copy}).status_code == 400
    assert client.get('/api/files?path=移动目标').status_code == 200


def test_rich_text_sanitization_images_and_share(client):
    png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/l9sAAAAASUVORK5CYII=")
    html = '<h2>标题</h2><p><strong>粗体</strong><span style="color:red;position:fixed">红字</span></p><table><tr><td>一</td><td>二</td></tr></table><script>alert(1)</script><img onerror="alert(1)" src="data:image/png;base64,' + base64.b64encode(png).decode() + '">'
    response = client.post("/api/notes", json={"title": "富文本", "kind": "rich", "text": "标题\n粗体红字\n一\t二", "html": html})
    assert response.status_code == 201, response.text
    note = response.json()
    assert "<strong>" in note["html"] and "<table>" in note["html"]
    assert "<script" not in note["html"] and "onerror" not in note["html"] and "position" not in note["html"]
    asset = note["html"].split('src="')[1].split('"')[0]
    preview = next(n for n in client.get('/api/notes').json()['items'] if n['id'] == note['id'])
    assert '<h2>标题</h2>' in preview['previewHtml'] and asset in preview['previewHtml']
    assert '<script' not in preview['previewHtml'] and 'onerror' not in preview['previewHtml']
    assert client.get(asset).content == png
    saved_cookies = dict(client.cookies)
    client.cookies.clear()
    assert client.get(asset).status_code == 401
    client.cookies.update(saved_cookies)
    share = client.post("/api/shares", json={"kind": "note", "noteId": note["id"], "minutes": 60, "password": "Note-Test-Aa"})
    assert share.status_code == 201, share.text
    key = share.json()["id"]
    assert client.get('/api/public/' + key).json()["locked"]
    assert client.post('/api/public/' + key + '/unlock', json={"password": "bad"}).status_code == 401
    assert client.post('/api/public/' + key + '/unlock', json={"password": "Note-Test-Aa"}).status_code == 200
    public = client.get('/api/public/' + key).json()
    assert public["note"]["text"] == note["text"]
    public_asset = public["note"]["html"].split('src="')[1].split('"')[0]
    assert client.get(public_asset).content == png
    assert client.delete('/api/notes/' + note["id"]).status_code == 200
    assert client.get('/api/public/' + key).status_code == 404
    assert client.get(asset).status_code == 404


def test_note_list_previews_do_not_expand_to_full_documents(client):
    text = '大段正文' * 10000
    html = '<h2>长文</h2><p>' + text + '</p>'
    response = client.post('/api/notes', json={'kind': 'rich', 'text': text, 'html': html})
    assert response.status_code == 201
    note = response.json()
    preview = next(n for n in client.get('/api/notes').json()['items'] if n['id'] == note['id'])
    assert len(preview['excerpt']) == 200 and len(preview['previewHtml']) <= 6000
    assert preview['previewHtml'].startswith('<h2>长文</h2>')
    assert 'text' not in preview and 'html' not in preview
    full = client.get('/api/notes/' + note['id']).json()
    assert full['html'] == html and full['text'] == text


def test_native_file_share_scope_direct_download_and_revoke(client):
    upload(client, "shared.txt", b"only this")
    upload(client, "private.txt", b"not shared")
    r = client.post('/api/shares', json={"kind": "files", "paths": ["shared.txt"], "minutes": 0})
    assert r.status_code == 201, r.text
    share = r.json()
    key = share["id"]
    saved = dict(client.cookies)
    client.cookies.clear()
    public = client.get('/api/public/' + key)
    assert public.status_code == 200, public.text
    assert [i["name"] for i in public.json()["items"]] == ["shared.txt"]
    assert client.get('/shared/' + key + '/shared.txt?dl').content == b"only this"
    assert client.get('/shared/' + key + '/private.txt?dl').status_code in (403, 404)
    assert client.get('/api/files').status_code == 401
    client.cookies.update(saved)
    assert client.delete('/api/shares/' + key).status_code == 200
    assert client.get('/shared/' + key + '/shared.txt?dl').status_code == 404


def test_folder_share_zip_password_gate_and_expiry(client):
    r = client.post('/api/shares', json={"kind": "files", "paths": ["资料/"], "minutes": 1, "password": "Aa-share"})
    assert r.status_code == 201, r.text
    key = r.json()["id"]
    assert client.get('/shared/' + key + '/?zip').status_code == 401
    assert client.post('/api/public/' + key + '/unlock', json={"password": "Aa-share"}).status_code == 200
    zipped = client.get('/shared/' + key + '/?zip')
    assert zipped.status_code == 200 and zipped.content[:2] == b"PK", zipped.text[:100]
    client.app.state.store.db.execute("UPDATE shares SET expires=1 WHERE id=?", (key,))
    assert client.get('/shared/' + key + '/?zip').status_code == 404


def test_logout_revokes_session(client):
    cookie = client.cookies.get('fn_session')
    assert client.post('/api/logout').status_code == 200
    client.cookies.set('fn_session', cookie)
    assert client.get('/api/notes').status_code == 401


def test_malformed_input_fails_cleanly(client):
    assert client.post('/api/login', json={"password": PASSWORD}).status_code == 200
    assert client.post('/api/notes', json={"kind": "plain", "text": []}).status_code == 400
    assert client.post('/api/shares', json={"kind": "note", "noteId": {}}).status_code == 404
    assert client.post('/api/notes', json={"kind": "rich", "text": "x", "html": '<img src="http://127.0.0.1:80/private">'}).status_code == 400
    r = client.post('/api/notes', json={"kind": "rich", "text": "x", "html": '<a href="data:text/html;base64,PHNjcmlwdD4=">x</a>'})
    assert r.status_code == 201 and 'data:' not in r.json()['html']


def test_login_abuse_is_limited_per_client_without_banning_the_gateway(client):
    async def exercise():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=client.app, client=('203.0.113.10', 1)), base_url='http://testserver', headers=HEADERS) as source:
            for attempt in range(12):
                assert (await source.post('/api/login', json={'password': f'Wrong-Password-{attempt}'})).status_code == 401
            assert (await source.post('/api/login', json={'password': PASSWORD})).status_code == 429
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=client.app, client=('203.0.113.11', 2)), base_url='http://testserver', headers=HEADERS) as other:
            assert (await other.post('/api/login', json={'password': PASSWORD})).status_code == 200
            assert (await other.get('/api/files')).status_code == 200
    client.portal.call(exercise)
    assert client.get('/api/files').status_code == 200


def test_existing_and_new_note_images_share_one_size_limit(client):
    # A GIF permits trailing padding. Keep each request below the JSON limit,
    # then check that a subsequent edit includes the existing asset's bytes.
    gif = base64.b64decode('R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7')
    first = gif + bytes(7 * 1024 * 1024)
    html = '<img src="data:image/gif;base64,' + base64.b64encode(first).decode() + '">'
    response = client.post('/api/notes', json={'kind': 'rich', 'text': 'image', 'html': html})
    assert response.status_code == 201, response.text
    note = response.json()
    second = gif + bytes(6 * 1024 * 1024)
    note['html'] += '<img src="data:image/gif;base64,' + base64.b64encode(second).decode() + '">'
    assert client.put('/api/notes/' + note['id'], json=note).status_code == 413
    saved = client.get('/api/notes/' + note['id']).json()
    assert saved['revision'] == 1 and saved['html'] == response.json()['html']
    assert len(list((client.app.state.settings.data / 'assets' / note['id']).iterdir())) == 1
