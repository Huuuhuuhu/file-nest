"""Download metadata exercises the real engine on private and shared routes."""
import io
import re
import zipfile
from urllib.parse import quote, unquote

import pytest

from test_integration import client, upload


def legacy_android_txt_name(url, disposition, mime):
    """Model Android 10 URLUtil's TXT naming branch, not an Android device test.

    AOSP core/java/android/webkit/URLUtil.java (android-10.0.0_r1): older
    releases ignore filename*, fall back to the decoded URL, then replace
    a known extension when its MIME differs. Only TXT/BIN are needed here.
    """
    match = re.fullmatch(r'attachment;\s*filename\s*=\s*("?)([^"]*)\1\s*', disposition, re.I)
    name = match[2] if match else unquote(url).split('?', 1)[0].rsplit('/', 1)[-1]
    first_dot = name.find('.')
    extension = name[first_dot:]
    if name.rsplit('.', 1)[-1] == 'txt' and mime != 'text/plain':
        extension = {'application/octet-stream': '.bin'}.get(mime, extension)
    return name[:first_dot] + extension


@pytest.mark.parametrize('name,mime', [
    ('book.txt', 'text/plain'),
    ('牧神记.txt', 'text/plain'),
    ('小说 100% #1.TXT', 'text/plain'),
    ('book.epub', 'application/epub+zip'),
    ('book.pdf', 'application/pdf'),
    ('book.mobi', 'application/x-mobipocket-ebook'),
    ('book.azw3', 'application/vnd.amazon.mobi8-ebook'),
    ('unrecognized.custom-format', 'application/octet-stream'),
    ('no-extension', 'application/octet-stream'),
    ('active.html', 'application/octet-stream'),
    ('active.svg', 'application/octet-stream'),
])
def test_private_and_public_download_metadata(client, name, mime):
    # Include non-UTF-8 bytes: headers must not trigger decoding/transcoding.
    content = b'original bytes\r\n\xff\x00' + name.encode('utf-8')
    upload(client, name, content)
    encoded = quote(name, safe='')
    private_url = '/engine/files/' + encoded + '?dl'
    share = client.post('/api/shares', json={'kind': 'files', 'paths': [name], 'minutes': 0})
    assert share.status_code == 201
    shared_url = '/shared/' + share.json()['id'] + '/' + encoded + '?dl'
    cookies = dict(client.cookies)
    try:
        for url in (private_url, shared_url):
            if url == shared_url:
                client.cookies.clear()
                assert client.get(private_url).status_code == 401
            response = client.get(url)
            assert response.status_code == 200
            assert response.content == content
            assert response.headers['content-type'] == mime
            assert response.headers['content-length'] == str(len(content))
            assert response.headers['x-content-type-options'] == 'nosniff'
            disposition = response.headers['content-disposition']
            assert disposition.startswith('attachment;')
            extended = re.search(r"filename\*=UTF-8''([^;]+)", disposition, re.I)
            assert extended and unquote(extended[1]) == name
            if name.endswith('.txt'):
                assert legacy_android_txt_name(url, disposition, mime) == name
                # The old response demonstrably causes the reported .bin name.
                assert legacy_android_txt_name(url, disposition, 'application/octet-stream').endswith('.bin')
            head = client.head(url)
            assert head.status_code == 200 and head.content == b''
            for header in ('content-type', 'content-disposition', 'content-length', 'accept-ranges'):
                assert head.headers[header] == response.headers[header]
            ranged = client.get(url, headers={'Range': 'bytes=2-9'})
            assert ranged.status_code == 206 and ranged.content == content[2:10]
            assert ranged.headers['content-type'] == mime
            assert ranged.headers['content-range'] == f'bytes 2-9/{len(content)}'
            assert ranged.headers['content-disposition'] == disposition
    finally:
        client.cookies.clear()
        client.cookies.update(cookies)
        assert client.delete('/api/shares/' + share.json()['id']).status_code == 200
    assert client.get(shared_url).status_code == 404


def test_directory_named_txt_still_downloads_as_zip(client):
    folder = '书库.txt'
    assert client.post('/api/files/mkdir', json={'name': folder}).status_code == 200
    upload(client, '正文.txt', b'book text', folder + '/')
    share = client.post('/api/shares', json={'kind': 'files', 'paths': [folder + '/'], 'minutes': 0}).json()
    urls = ['/engine/files/' + quote(folder) + '/?zip', '/shared/' + share['id'] + '/?zip']
    cookies = dict(client.cookies)
    try:
        for url in urls:
            if url.startswith('/shared/'):
                client.cookies.clear()
            response = client.get(url)
            assert response.status_code == 200
            assert response.headers['content-type'] == 'application/zip'
            assert response.headers['content-disposition'].startswith('attachment;')
            assert '.zip' in response.headers['content-disposition']
            with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
                assert any(archive.read(n) == b'book text' for n in archive.namelist() if not n.endswith('/'))
    finally:
        client.cookies.clear()
        client.cookies.update(cookies)
        client.delete('/api/shares/' + share['id'])


def test_password_protected_book_download_requires_unlock(client):
    upload(client, 'locked.txt', b'private book')
    share = client.post('/api/shares', json={'kind': 'files', 'paths': ['locked.txt'], 'password': 'Book-Password-Aa'}).json()
    url = '/shared/' + share['id'] + '/locked.txt?dl'
    cookies = dict(client.cookies)
    client.cookies.clear()
    try:
        metadata = client.get('/api/public/' + share['id']).json()
        assert metadata['locked'] and metadata['share']['paths'] == []
        assert 'locked.txt' not in str(metadata)
        assert client.get(url).status_code == 401
        assert client.head(url).status_code == 401
        assert client.post('/api/public/' + share['id'] + '/unlock', json={'password': 'Book-Password-Aa'}).status_code == 200
        response = client.get(url)
        assert response.content == b'private book'
        assert response.headers['content-type'] == 'text/plain'
        client.app.state.store.db.execute('UPDATE shares SET expires=1 WHERE id=?', (share['id'],))
        assert client.get(url).status_code == 404
    finally:
        client.cookies.clear()
        client.cookies.update(cookies)
        client.delete('/api/shares/' + share['id'])


@pytest.mark.parametrize('name,mime,kind', [
    ('片段 #1.MP4', 'video/mp4', 'video'), ('录音 100%.m4a', 'audio/mp4', 'audio'),
])
def test_media_playback_range_and_share_access(client, name, mime, kind):
    content = bytes(range(256)) * 100
    upload(client, name, content)
    encoded = quote(name, safe='')
    private_url = '/engine/files/' + encoded + '?play&user=owner'
    assert client.get(private_url + '-other').status_code == 401
    for endpoint in ('/api/files', '/api/search?q=' + encoded):
        entry = next(i for i in client.get(endpoint).json()['items'] if i['name'] == name)
        assert entry['mediaKind'] == kind
    share = client.post('/api/shares', json={'kind': 'files', 'paths': [name], 'password': 'Playback-Test'}).json()
    public_url = f"/shared/{share['id']}/{encoded}?play"
    cookies = dict(client.cookies)
    try:
        for url in (private_url, public_url):
            if url == public_url:
                client.cookies.clear()
                assert client.head(private_url).status_code == 401
                assert client.get(public_url, headers={'Range': 'bytes=0-1'}).status_code == 401
                assert client.post(f"/api/public/{share['id']}/unlock", json={'password': 'Playback-Test'}).is_success
                assert client.get(f"/api/public/{share['id']}").json()['items'][0]['mediaKind'] == kind
                assert client.head(f"/shared/{share['id']}/unshared.mp4?play").status_code in (403, 404)
            head = client.head(url)
            assert head.status_code == 200 and head.content == b''
            assert head.headers['accept-ranges'] == 'bytes'
            assert head.headers['content-length'] == str(len(content))
            for spec, start, end in [('0-1', 0, 1), ('12000-12063', 12000, 12063), ('-8', len(content)-8, len(content)-1)]:
                part = client.get(url, headers={'Range': 'bytes=' + spec})
                assert part.status_code == 206 and part.content == content[start:end + 1]
                assert part.headers['content-type'] == mime
                assert part.headers['content-disposition'] == 'inline'
                assert part.headers['content-range'] == f'bytes {start}-{end}/{len(content)}'
                assert part.headers['content-length'] == str(end - start + 1)
                assert part.headers['x-content-type-options'] == 'nosniff'
                assert part.headers['cache-control'] == 'no-store'
            invalid = client.get(url, headers={'Range': f'bytes={len(content)}-'})
            assert invalid.status_code == 416 and invalid.headers['content-range'] == f'bytes */{len(content)}'
            assert client.get(url).content == content
            assert client.head(url.split('?')[0] + '?dl').headers['content-disposition'].startswith('attachment')
        client.app.state.store.db.execute('UPDATE shares SET expires=1 WHERE id=?', (share['id'],))
        assert client.head(public_url).status_code == 404
    finally:
        client.cookies.clear()
        client.cookies.update(cookies)
        assert client.delete('/api/shares/' + share['id']).is_success
    assert client.get(public_url).status_code == 404


def test_playback_only_serves_media_files(client):
    folder = 'album.mp4'
    assert client.post('/api/files/mkdir', json={'name': folder}).is_success
    upload(client, 'cover.svg', b'<svg/>', folder + '/')
    share = client.post('/api/shares', json={'kind': 'files', 'paths': [folder + '/']}).json()
    for url in ('/engine/files/album.mp4/cover.svg', f"/shared/{share['id']}/cover.svg"):
        assert client.get(url + '?play').status_code == 415
        assert client.get(url + '?dl').headers['content-disposition'].startswith('attachment')
    for target in ('album.mp4/?play', 'album.mp4?play', 'album.mp4?play&zip'):
        assert client.get('/engine/files/' + target).status_code == 415
    entry = next(i for i in client.get('/api/files').json()['items'] if i['name'] == folder)
    assert entry['directory'] and 'mediaKind' not in entry
    assert client.delete('/api/shares/' + share['id']).is_success

def test_acceleration_headers_follow_authorization(client):
    settings = client.app.state.settings
    upload(client, "加速 #.txt", b"accelerated")
    settings.accel_prefix = "/_internal"
    try:
        result = client.get("/engine/files/" + quote("加速 #.txt") + "?dl")
        assert result.content == b""
        assert result.headers["x-accel-redirect"] == "/_internal/files/" + quote("加速 #.txt")
        assert result.headers["content-type"] == "text/plain"
        assert "x-accel-redirect" not in client.get("/engine/files/not-here?dl").headers
    finally:
        settings.accel_prefix = ""
