import base64
import hashlib

from test_integration import client


def test_quota_bounds_and_reservation_retry(client):
    import uuid
    assert client.put("/api/storage", json={"limit": 1 << 90}).status_code == 400
    assert client.put("/api/storage", json={"limit": 1 << 62}).is_success
    used = client.get("/api/storage").json()["used"]
    data = b"reservation-check" * 9999
    size = len(data)
    assert client.put("/api/storage", json={"limit": used + size}).is_success
    task = str(uuid.uuid4())
    chunk = base64.urlsafe_b64encode(hashlib.sha512(data).digest()[:33]).decode()
    payload = {"uploadId": task, "name": "reservation.bin", "size": size, "hash": [chunk], "lmod": 1780000000}
    try:
        assert client.post("/engine/files/", json=payload).is_success
        import time
        time.sleep(3.1)  # Include the native sparse partial in the next scan.
        assert client.post("/engine/files/", json=payload).is_success
        other = dict(payload, uploadId=str(uuid.uuid4()), name="second-reservation.bin")
        assert client.post("/engine/files/", json=other).status_code == 507
        assert client.delete("/api/uploads/" + task).is_success
        assert not client.app.state.store.one("SELECT id FROM quota_reservations WHERE id=?", (task,))
    finally:
        client.put("/api/storage", json={"limit": 0})

def test_native_thumbnail_and_safe_previews(client):
    from PIL import Image
    from io import BytesIO
    from test_integration import upload
    out = BytesIO()
    Image.new("RGB", (48, 24), "navy").save(out, "PNG")
    upload(client, "cover.png", out.getvalue())
    entry = next(i for i in client.get("/api/files").json()["items"] if i["name"] == "cover.png")
    version = f"?v={entry['modified']}-{entry['size']}"
    thumb = client.get("/api/thumb/cover.png" + version)
    assert thumb.status_code == 200 and thumb.content[:2] == b"\xff\xd8"
    assert "immutable" in thumb.headers["cache-control"]
    assert client.get("/api/thumb/cover.png?v=old").headers["cache-control"] == "no-store"
    upload(client, "literal.html", b"<p>literal</p>")
    result = client.get("/engine/files/literal.html?preview")
    assert result.content == b"<p>literal</p>" and result.headers["content-type"].startswith("text/plain")
    from file_nest.app import file_entry
    assert file_entry("guide.HTM", 2 * 1024 * 1024, 0)["previewKind"] == "html"
    assert "previewKind" not in file_entry("large.html", 2 * 1024 * 1024 + 1, 0)
    share = client.post("/api/shares", json={"kind":"files","paths":["cover.png"],"password":"Test-Thumb"}).json()
    public = f"/api/public/{share['id']}/thumb/cover.png" + version
    assert client.get(public).status_code == 401
    assert client.post(f"/api/public/{share['id']}/unlock", json={"password":"Test-Thumb"}).is_success
    assert client.get(public).content == thumb.content
    assert client.delete("/api/shares/" + share["id"]).is_success
    assert client.get(public).status_code == 404

def test_html_viewer_limits_map_resources_and_keeps_an_opaque_origin(client):
    viewer = client.get("/api/html-viewer")
    assert viewer.status_code == 200 and viewer.headers["content-type"].startswith("text/html")
    assert viewer.headers["referrer-policy"] == "no-referrer"
    directives = {}
    for part in viewer.headers["content-security-policy"].split(";"):
        directive, *sources = part.split()
        directives[directive] = set(sources)
    amap, tiles = "https://*.amap.com", "https://*.autonavi.com"
    assert "allow-same-origin" not in directives["sandbox"]
    assert directives == {
        "sandbox": {"allow-scripts", "allow-modals", "allow-popups", "allow-popups-to-escape-sandbox"},
        "default-src": {"'none'"}, "base-uri": {"'none'"}, "form-action": {"'none'"},
        "frame-ancestors": {"'self'"}, "frame-src": {"'none'"},
        "script-src": {"'unsafe-inline'", "'unsafe-eval'", "blob:", "https://webapi.amap.com", amap},
        "worker-src": {"blob:"}, "child-src": {"blob:"},
        "style-src": {"'unsafe-inline'", amap},
        "img-src": {"data:", "blob:", amap, tiles}, "connect-src": {"data:", "blob:", amap, tiles},
        "font-src": {"data:", amap}, "media-src": {"data:", "blob:"},
    }


def test_concurrent_handshakes_share_one_quota(client):
    import asyncio
    import httpx
    import uuid
    from test_integration import HEADERS
    account = client.post("/api/register", json={"username":"quota-concurrency","password":"Local-Quota-Test"})
    assert account.is_success
    size = 1024 * 1024
    assert client.put("/api/storage", json={"limit":size}).is_success
    cookies = dict(client.cookies)

    async def race():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=client.app), base_url="http://testserver", cookies=cookies, headers=HEADERS) as caller:
            def handshake(n):
                chunk = base64.urlsafe_b64encode(hashlib.sha512(bytes([n])*size).digest()[:33]).decode()
                return caller.post("/engine/files/", json={"uploadId":str(uuid.uuid4()),"name":f"{n}.bin","size":size,"hash":[chunk],"lmod":1780000000})
            results = await asyncio.gather(handshake(1),handshake(2))
            assert sorted(r.status_code for r in results) == [200,507]
    client.portal.call(race)

def test_new_name_reuses_native_chunks(client):
    import uuid
    from test_integration import upload
    assert client.put("/api/storage", json={"limit":0}).is_success
    data = b"identical native chunks in different named entries"
    upload(client, "duplicate-a.bin", data, upload_id=str(uuid.uuid4()))
    h = base64.urlsafe_b64encode(hashlib.sha512(data).digest()[:33]).decode()
    result = client.post("/engine/files/", json={"uploadId":str(uuid.uuid4()), "name":"duplicate-b.bin", "size":len(data),"lmod":1780000000,"hash":[h]})
    assert result.json()["hash"] == []
    assert client.get("/engine/files/duplicate-b.bin?dl").content == data
