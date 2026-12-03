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
    share = client.post("/api/shares", json={"kind":"files","paths":["cover.png"],"password":"Test-Thumb"}).json()
    public = f"/api/public/{share['id']}/thumb/cover.png" + version
    assert client.get(public).status_code == 401
    assert client.post(f"/api/public/{share['id']}/unlock", json={"password":"Test-Thumb"}).is_success
    assert client.get(public).content == thumb.content
    assert client.delete("/api/shares/" + share["id"]).is_success
    assert client.get(public).status_code == 404
