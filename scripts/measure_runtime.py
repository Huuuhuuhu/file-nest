"""Measure this host's Python gateway + actual Copyparty, excluding browser/Node."""
import hashlib
import base64
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time

import httpx
import psutil

root = Path(__file__).resolve().parent.parent
data = Path(tempfile.mkdtemp(prefix="file-nest-bench-"))
with socket.socket() as sock:
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
log = open(data / "runtime.log", "wb")
process = subprocess.Popen([sys.executable, "-m", "file_nest", "--port", str(port), "--data", str(data)], cwd=root, stdout=log, stderr=log)
client = httpx.Client(base_url=f"http://127.0.0.1:{port}", headers={"X-File-Nest": "1"}, trust_env=False, timeout=30)
peak = 0
stop = threading.Event()
def usage():
    total = 0
    for child in [psutil.Process(process.pid), *psutil.Process(process.pid).children(recursive=True)]:
        try: total += child.memory_info().rss
        except psutil.NoSuchProcess: pass
    return total
def sample():
    global peak
    while not stop.wait(.1):
        try: peak = max(peak, usage())
        except psutil.NoSuchProcess: return
try:
    for _ in range(100):
        try:
            if client.get('/api/status').status_code == 200: break
        except httpx.HTTPError: pass
        time.sleep(.1)
    response = client.post('/api/setup', json={"password": secrets.token_urlsafe(24)})
    response.raise_for_status()
    time.sleep(1)
    idle = usage()
    sampler = threading.Thread(target=sample, daemon=True)
    sampler.start()
    chunks = 32
    def block(i): return hashlib.sha256(str(i).encode()).digest() * 32768
    hashes = [base64.urlsafe_b64encode(hashlib.sha512(block(i)).digest()[:33]).decode() for i in range(chunks)]
    request = {"name": "runtime-measurement.bin", "size": chunks * 1048576, "lmod": 1780000000, "hash": hashes}
    handshake = client.post('/engine/files/', json=request).json()
    for i, hash_ in enumerate(hashes):
        client.post('/engine/files/', content=block(i), headers={"X-Up2k-Wark": handshake['wark'], "X-Up2k-Hash": hash_, "Content-Type": "application/octet-stream"}).raise_for_status()
    assert client.post('/engine/files/', json=request).json()['hash'] == []
    downloaded = hashlib.sha256()
    with client.stream('GET', '/engine/files/runtime-measurement.bin?dl') as response:
        response.raise_for_status()
        for part in response.iter_bytes(): downloaded.update(part)
    expected = hashlib.sha256()
    for i in range(chunks): expected.update(block(i))
    assert downloaded.digest() == expected.digest()
    result = {"platform": sys.platform, "python": sys.version.split()[0], "idle_rss_mib": round(idle / 1048576, 1), "sampled_peak_rss_mib": round(peak / 1048576, 1), "upload_download_mib": chunks, "sha256_match": True, "metric": "sum RSS of gateway and Copyparty; excludes browser and Node; not a Linux benchmark"}
    out = root / '.local/runtime-measurement.json'
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False))
finally:
    stop.set()
    client.close()
    for child in psutil.Process(process.pid).children(recursive=True):
        try: child.terminate()
        except psutil.NoSuchProcess: pass
    process.terminate()
    process.wait(timeout=10)
    log.close()
