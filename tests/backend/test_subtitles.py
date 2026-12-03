import asyncio
import os
import shutil
from pathlib import Path
from urllib.parse import quote

import pytest

from file_nest import subtitles
from test_integration import client, upload


FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/captions.mkv"
needs_ffmpeg = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="FFmpeg subtitle tools"
)


@needs_ffmpeg
def test_private_and_protected_share_serve_only_authorized_text_tracks(client, monkeypatch):
    name = "字幕 #1.mkv"
    upload(client, name, FIXTURE.read_bytes())
    private = "/engine/files/" + quote(name)
    share = client.post("/api/shares", json={"kind": "files", "paths": [name], "password": "Test-caption"}).json()
    shared = f"/shared/{share['id']}/" + quote(name)
    monkeypatch.setattr(client.app.state.settings, "accel_prefix", "/_files")
    assert client.head(private + "?play").headers["x-accel-redirect"].startswith("/_files/")
    tracks = client.get(private + "?subtitles").json()["tracks"]
    assert [(t["id"], t["language"], t["default"]) for t in tracks] == [(1, "en", False), (2, "zh-Hans", True)]
    assert client.get(private + "?subtitles=0").status_code == 404
    assert client.get(private + "?subtitles=1").text.endswith("Second cue\n")
    response = client.get(private + "?subtitles=2")
    assert response.headers["content-type"].startswith("text/vtt")
    assert response.headers["cache-control"] == "no-store" and "x-accel-redirect" not in response.headers
    assert response.text.startswith("WEBVTT") and "拖动后的字幕" in response.text
    cookies = dict(client.cookies)
    client.cookies.clear()
    try:
        assert client.get(private + "?subtitles=2").status_code == 401
        for mode in ("?subtitles", "?subtitles=2"):
            assert client.get(shared + mode).status_code == 401
        assert client.post(f"/api/public/{share['id']}/unlock", json={"password": "Test-caption"}).is_success
        assert client.get(shared + "?subtitles=2").content == response.content
        assert client.get(f"/shared/{share['id']}/other.mkv?subtitles=2").status_code == 404
    finally:
        client.cookies.update(cookies)
        assert client.delete(f"/api/shares/{share['id']}").is_success
    assert client.get(shared + "?subtitles=2").status_code == 404


@needs_ffmpeg
async def test_concurrent_reads_reuse_tracks_until_the_source_changes(tmp_path, monkeypatch):
    media = tmp_path / "sample.mkv"
    shutil.copyfile(FIXTURE, media)
    service = subtitles.Subtitles()
    invoked = []
    run = subtitles._run

    async def counted(args, timeout, limit):
        invoked.append(args[0])
        return await run(args, timeout, limit)

    monkeypatch.setattr(subtitles, "_run", counted)
    info = media.stat()
    results = await asyncio.gather(*(service.response(media, info, "2") for _ in range(4)))
    assert len({r.body for r in results}) == 1
    assert invoked == [service.probe, service.ffmpeg]
    os.utime(media, ns=(info.st_atime_ns, info.st_mtime_ns + 2_000_000_000))
    assert (await service.response(media, media.stat(), "2")).body == results[0].body
    assert invoked == [service.probe, service.ffmpeg] * 2


def test_bitmap_subtitles_are_excluded():
    assert subtitles._tracks([{"index": 2, "codec_name": "hdmv_pgs_subtitle"}]) == []
