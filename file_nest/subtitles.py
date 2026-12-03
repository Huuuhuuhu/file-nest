"""Expose embedded Matroska text tracks as WebVTT without decoding audio or video."""
import asyncio
import json
import shutil
from collections import OrderedDict

from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse, Response


TEXT_CODECS = {"subrip", "ass", "ssa", "webvtt", "text", "mov_text"}
LANGUAGES = {"chi": "zh", "zho": "zh", "eng": "en", "kor": "ko", "jpn": "ja"}
LABELS = {"zh": "中文", "zh-Hans": "简体中文", "zh-Hant": "繁體中文", "en": "英语", "ko": "韩语", "ja": "日语"}


class _Cache:
    """Serialize cold reads of large files while letting warm reads pass immediately."""
    def __init__(self, capacity):
        self.capacity = capacity
        self.values = OrderedDict()
        self.lock = asyncio.Lock()

    async def get(self, key, load):
        if key not in self.values:
            async with self.lock:
                if key not in self.values:
                    self.values[key] = await load()
                    if len(self.values) > self.capacity:
                        self.values.popitem(last=False)
        self.values.move_to_end(key)
        return self.values[key]


async def _run(args, timeout, limit):
    process = await asyncio.create_subprocess_exec(
        *args, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        async with asyncio.timeout(timeout):
            data = bytearray()
            while chunk := await process.stdout.read(65536):
                data.extend(chunk)
                if len(data) > limit:
                    raise HTTPException(422, "字幕数据过大")
            if await process.wait() != 0:
                raise HTTPException(422, "无法读取内嵌字幕")
            return bytes(data)
    except TimeoutError as exc:
        raise HTTPException(503, "读取字幕超时，请稍后重试") from exc
    finally:
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            await process.communicate()


def _tracks(streams):
    items = []
    ranks = []
    for stream in streams:
        if stream.get("codec_name") not in TEXT_CODECS:
            continue
        tags = stream.get("tags", {})
        title = tags.get("title", "").strip()
        tag = tags.get("language", "und").replace("_", "-").lower()
        language = LANGUAGES.get(tag, tag)
        if "简体" in title or "簡體" in title or language in ("zh-cn", "zh-sg", "zh-hans"):
            language = "zh-Hans"
        elif "繁体" in title or "繁體" in title or language in ("zh-tw", "zh-hk", "zh-hant"):
            language = "zh-Hant"
        label = title or LABELS.get(language) or (language if language != "und" else f"字幕 {len(items) + 1}")
        items.append({"id": stream["index"], "language": language, "label": label, "default": False})
        disposition = stream.get("disposition", {})
        preference = 0 if language == "zh-Hans" else 1 if language.split("-")[0] == "zh" else 2
        ranks.append((preference, bool(disposition.get("forced")), not disposition.get("default")))
    if items:
        items[min(range(len(items)), key=ranks.__getitem__)]["default"] = True
    return items


class Subtitles:
    def __init__(self):
        self.probe = shutil.which("ffprobe")
        self.ffmpeg = shutil.which("ffmpeg")
        self.catalog = _Cache(128)
        self.captions = _Cache(24)

    async def response(self, path, info, track):
        if path.suffix.lower() not in (".mkv", ".webm"):
            raise HTTPException(415, "此文件不支持内嵌字幕")
        key = (path, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
        # Force the local Matroska demuxer, regardless of what was uploaded under this extension.
        source = ["-v", "error", "-protocol_whitelist", "file,pipe", "-f", "matroska", "-i", str(path)]

        async def inspect():
            if not self.probe or not self.ffmpeg:
                return []
            raw = await _run([self.probe, *source, "-select_streams", "s", "-show_entries",
                              "stream=index,codec_name:stream_tags=language,title:stream_disposition=default,forced",
                              "-of", "json"], 15, 128 * 1024)
            return _tracks(json.loads(raw).get("streams", []))

        items = await self.catalog.get(key, inspect)
        if track == "":
            return JSONResponse({"tracks": items})
        selected = next((item for item in items if str(item["id"]) == track), None)
        if selected is None:
            raise HTTPException(404, "字幕轨不存在")

        async def extract():
            return await _run([self.ffmpeg, "-nostdin", *source, "-map", f"0:{selected['id']}",
                               "-c:s", "webvtt", "-f", "webvtt", "pipe:1"], 180, 2 * 1024 * 1024)

        captions = await self.captions.get((key, track), extract)
        return Response(captions, media_type="text/vtt")
