"""Provide Civitai catalog adaptation with full version data, cursors and same-origin previews, with network access supplied by the caller."""
from __future__ import annotations

import re
import base64
import hashlib
import json
import os
import tempfile
import threading
import time
import unicodedata
import urllib.request
from urllib.error import HTTPError
import io
import math
from datetime import datetime, timezone
from pathlib import Path
from PIL import Image
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit, urlunsplit

from paths import ONLINE_COVERS_DIR

try:
    import requests
    from requests.adapters import HTTPAdapter
except ImportError:  # pragma: no cover - fall back to standard-library urllib when requests is unavailable.
    requests = None
    HTTPAdapter = None

HOSTS = {"civitai.com", "civitai.red"}
_covers = OrderedDict()
_cover_lock = threading.Lock()
_cover_slots = threading.BoundedSemaphore(16)
_cover_flights = {}
_cover_prefetch_slots = threading.BoundedSemaphore(8)
_cover_prefetch_pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="cover-prefetch")
_cover_failures = OrderedDict()
_session_lock = threading.Lock()
_cover_session = None
_cover_session_proxies: tuple[tuple[str, str], ...] | None = None
COVER_CACHE_DIR = ONLINE_COVERS_DIR
MEMORY_CACHE_TTL = 6 * 3600
DISK_CACHE_TTL = 180 * 24 * 3600
FAILURE_CACHE_TTL = 2.0
MAX_MEMORY_BYTES = 32 * 1024 * 1024
MAX_DISK_BYTES = 256 * 1024 * 1024
MAX_DISK_FILES = 4096
_disk_writes = 0
# Common ways authors title the same concept; see tools/fixtures/online_school_swimsuit.json for sources and examples.
QUERY_NAMES = ("school swimsuit", "sukumizu", "スク水")


class _CoverFlight:
    def __init__(self):
        self.done = threading.Event()
        self.data = b""
        self.mime = ""
        self.error = None

    def finish(self, data=b"", mime="", error=None):
        self.data, self.mime, self.error = data, mime, error
        self.done.set()


def _cache_path(url: str) -> Path:
    key = hashlib.sha256(url.encode("utf-8")).hexdigest()
    return Path(COVER_CACHE_DIR) / f"{key}.jpg"


def _read_disk_cache(url: str, allow_stale: bool = False):
    path = _cache_path(url)
    try:
        stat = path.stat()
        stale = time.time() - stat.st_mtime > DISK_CACHE_TTL
        if stale and not allow_stale:
            return None
        data = path.read_bytes()
        # This process always writes JPEG, and files interrupted or corrupted externally must not be returned.
        if not (2 <= len(data) <= 4 * 1024 * 1024) or not data.startswith(b"\xff\xd8"):
            path.unlink(missing_ok=True)
            return None
        return data, "image/jpeg", not stale
    except (OSError, ValueError):
        return None


def _prune_disk_cache() -> None:
    global _disk_writes
    _disk_writes += 1
    if _disk_writes % 32:
        return
    try:
        files = [path for path in Path(COVER_CACHE_DIR).glob("*.jpg") if path.is_file()]
        files.sort(key=lambda path: path.stat().st_mtime)
        total = sum(path.stat().st_size for path in files)
        while files and (len(files) > MAX_DISK_FILES or total > MAX_DISK_BYTES):
            oldest = files.pop(0)
            try:
                size = oldest.stat().st_size
                oldest.unlink()
                total = max(0, total - size)
            except OSError:
                pass
    except OSError:
        pass


def _write_disk_cache(url: str, data: bytes) -> None:
    path = _cache_path(url)
    temp = path.with_name(f".{path.name}.{threading.get_ident()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp.write_bytes(data)
        os.replace(temp, path)
        _prune_disk_cache()
    except OSError:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass


def _remember(url: str, data: bytes, mime: str) -> None:
    now = time.monotonic()
    with _cover_lock:
        _cover_failures.pop(url, None)
        _covers[url] = (now, data, mime)
        _covers.move_to_end(url)
        while len(_covers) > 256 or sum(len(value[1]) for value in _covers.values()) > MAX_MEMORY_BYTES:
            _covers.popitem(last=False)


def _remember_failure(url: str, error: BaseException) -> None:
    now = time.monotonic()
    with _cover_lock:
        _cover_failures[url] = (now, f"{type(error).__name__}: {error}")
        _cover_failures.move_to_end(url)
        while len(_cover_failures) > 128:
            _cover_failures.popitem(last=False)


def _is_allowed_cover_host(hostname: str | None) -> bool:
    host = str(hostname or "").lower()
    if not host:
        return False
    return (
        host in ("image.civitai.com", "image.civitai.red")
        or host.endswith(".civitai.com")
        or host.endswith(".civitai.red")
        or host.endswith(".r2.cloudflarestorage.com")
        or host.endswith(".cloudflarestorage.com")
    )


def thumbnail(url):
    """Applies image-host size transforms while preserving the original image identifier and supporting common CDN redirects and URLs without a transform segment."""
    value = str(url or "")
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        return ""
    if (parsed.scheme != "https" or not _is_allowed_cover_host(parsed.hostname)
            or parsed.username or parsed.password or port not in (None, 443)):
        return ""
    parts = parsed.path.split("/")
    if (parsed.hostname or "").lower() in ("image.civitai.com", "image.civitai.red"):
        transformed = False
        for i, part in enumerate(parts):
            if part == "original=true" or re.search(r"(?:^|,)width=\d+", part):
                # Civitai frontend defaults to width=450 for high Cloudflare edge cache hits and avoids cold size params like width=320,quality=75 that trigger origin re-encoding.
                parts[i] = "width=450"
                transformed = True
                break
        # Some Civitai URLs lack the transform segment such as /bucket/uuid/file.png, so add the standard thumbnail segment to avoid downloading several-MB originals next time.
        if not transformed and len(parts) == 4 and parts[1] and parts[2] and parts[3]:
            parts.insert(3, "width=450")
    return urlunsplit((parsed.scheme, parsed.netloc, "/".join(parts), parsed.query, ""))


class ImageRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        if not thumbnail(newurl):
            raise ValueError("封面跳转地址不可用")
        return super().redirect_request(request, fp, code, msg, headers, newurl)


_recommendation_locks = {(host, kind): threading.Lock()
                         for host in HOSTS for kind in ("LORA", "Checkpoint")}


def recommendations(host, kind, load):
    # Merges same-origin same-category first-page cache fills so they do not block other sites or categories.
    with _recommendation_locks[host, kind]:
        return _load_recommendations(host, kind, load)


def _load_recommendations(host, kind, load):
    """Reuse the public first page and its cover URLs across app sessions."""
    cache = Path(COVER_CACHE_DIR) / f"popular-v2-{host}-{kind}.json"
    cached = None
    try:
        payload = json.loads(cache.read_text(encoding="utf-8"))
        cached = (payload["items"], payload["cursor"])
        if time.time() - cache.stat().st_mtime < 15 * 60:
            return cached
    except (OSError, ValueError, KeyError, TypeError):
        pass
    try:
        items, cursor = load()
    except Exception as exc:
        if cached is not None:
            return cached
        transient = (exc.code in {429, 500, 502, 503, 504} if isinstance(exc, HTTPError)
                     else isinstance(exc, OSError))
        if not transient:
            raise
        time.sleep(0.4)
        items, cursor = load()
    if not items and cached is not None:
        return cached
    if items:
        temp = None
        try:
            cache.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=cache.parent, delete=False) as stream:
                temp = Path(stream.name)
                json.dump({"items": items, "cursor": cursor}, stream, ensure_ascii=False)
            os.replace(temp, cache)
        except OSError:
            if temp is not None:
                temp.unlink(missing_ok=True)
    return items, cursor


def prefetch(items, make_opener):
    """Start the first cards during catalog delivery without queuing later screens."""
    def fetch(url):
        try:
            cover(url, make_opener)
        except Exception:
            pass  # The foreground loader owns retries and user feedback.
        finally:
            _cover_prefetch_slots.release()

    for item in items[:16]:
        url = thumbnail(item.get("thumb") or "")
        if not url:
            continue
        with _cover_lock:
            if url in _covers or url in _cover_flights:
                continue
        if not _cover_prefetch_slots.acquire(blocking=False):
            break
        _cover_prefetch_pool.submit(fetch, url)


def _opener_proxies(opener) -> dict[str, str] | None:
    """Extract proxy configuration from a standard OpenerDirector, returning None for custom test doubles so the original callback is used."""
    if not isinstance(opener, urllib.request.OpenerDirector):
        return None
    proxies: dict[str, str] = {}
    for handler in getattr(opener, "handlers", ()):
        if isinstance(handler, urllib.request.ProxyHandler):
            for scheme in ("http", "https"):
                val = (handler.proxies or {}).get(scheme)
                if val:
                    proxies[scheme] = str(val)
    return proxies


def _pooled_session(proxies: dict[str, str]):
    global _cover_session, _cover_session_proxies
    if requests is None or HTTPAdapter is None:
        return None
    key = tuple(sorted(proxies.items()))
    with _session_lock:
        if _cover_session is not None and _cover_session_proxies == key:
            return _cover_session
        session = requests.Session()
        session.trust_env = False
        if proxies:
            session.proxies.update(proxies)
        adapter = HTTPAdapter(pool_connections=16, pool_maxsize=16)
        session.mount("https://", adapter)
        session.mount("http://", adapter)
        _cover_session = session
        _cover_session_proxies = key
        return session


def _fetch_cover_bytes(url: str, make_opener) -> tuple[bytes, str]:
    headers = {
        "User-Agent": "Mozilla/5.0",
        "Accept": "image/webp,image/jpeg,image/png,image/*;q=0.8",
        "Referer": "https://civitai.com/",
    }
    opener = make_opener()
    proxies = _opener_proxies(opener)
    session = _pooled_session(proxies) if proxies is not None else None
    if session is not None:
        target = url
        for _ in range(5):
            with session.get(target, headers=headers, timeout=15, allow_redirects=False, stream=True) as resp:
                if resp.status_code in (301, 302, 303, 307, 308) and resp.headers.get("Location"):
                    next_url = urljoin(target, resp.headers["Location"])
                    if not thumbnail(next_url):
                        raise ValueError("封面跳转地址不可用")
                    target = next_url
                    continue
                if resp.status_code >= 400:
                    raise HTTPError(target, resp.status_code, resp.reason or "", resp.headers, None)
                mime = resp.headers.get("Content-Type", "").split(";")[0].lower()
                chunks = []
                total = 0
                limit = 4 * 1024 * 1024 + 1
                for chunk in resp.iter_content(chunk_size=65536):
                    if not chunk:
                        continue
                    chunks.append(chunk)
                    total += len(chunk)
                    if total >= limit:
                        break
                return b"".join(chunks)[:limit], mime
        raise ValueError("封面跳转次数过多")
    opener.add_handler(ImageRedirect())
    request = urllib.request.Request(url, headers=headers)
    with opener.open(request, timeout=15) as response:
        mime = response.headers.get("Content-Type", "").split(";")[0].lower()
        data = response.read(4 * 1024 * 1024 + 1)
    return data, mime


def cover(url, make_opener, retry=False):
    """Access the image host through the PC proxy, coalescing concurrent requests for the same URL and bounding memory and disk use."""
    url = thumbnail(url)
    if not url:
        raise ValueError("封面地址无效")
    now = time.monotonic()
    with _cover_lock:
        cached = _covers.get(url)
        if cached and now - cached[0] < MEMORY_CACHE_TTL:
            _covers.move_to_end(url)
            return cached[1], cached[2]
        failed = _cover_failures.get(url)
        if failed and not retry and now - failed[0] < FAILURE_CACHE_TTL:
            raise RuntimeError(failed[1].split(": ", 1)[-1])
        flight = _cover_flights.get(url)
        owner = flight is None
        if owner:
            flight = _CoverFlight()
            _cover_flights[url] = flight
    if not owner:
        if not flight.done.wait(timeout=28):
            raise RuntimeError("封面请求等待超时")
        if flight.error is not None:
            raise RuntimeError(str(flight.error))
        return flight.data, flight.mime

    disk = _read_disk_cache(url, allow_stale=True)
    stale = (disk[0], disk[1]) if disk else None
    fresh = (disk[0], disk[1]) if disk and disk[2] else None
    if fresh:
        _remember(url, fresh[0], fresh[1])
        flight.finish(*fresh)
        with _cover_lock:
            _cover_flights.pop(url, None)
        return fresh
    data = mime = None
    if not _cover_slots.acquire(timeout=12):
        error = RuntimeError("封面请求较多，请稍后重试")
        # Slot congestion is a transient local queue timeout and must not be written to the failure cache, which would wrongly kill later retries.
        flight.finish(error=error)
        with _cover_lock:
            _cover_flights.pop(url, None)
        raise error
    try:
        for attempt in range(3):
            try:
                data, mime = _fetch_cover_bytes(url, make_opener)
                if not mime.startswith("image/") or not data or len(data) > 4 * 1024 * 1024:
                    raise ValueError("封面未返回可用图片")
                # Do not permanently cache corrupt files or upstream encodings unsupported by the phone; normalize to small JPEG.
                with Image.open(io.BytesIO(data)) as image:
                    if image.width * image.height > 16_000_000:
                        raise ValueError("封面尺寸过大")
                    image.thumbnail((640, 640))
                    output = io.BytesIO()
                    image.convert("RGB").save(output, format="JPEG", quality=85)
                    data, mime = output.getvalue(), "image/jpeg"
                break
            except (OSError, ValueError) as error:
                if attempt >= 2 or isinstance(error, ValueError) or (
                        isinstance(error, HTTPError) and 400 <= error.code < 500 and error.code != 429):
                    raise
                time.sleep(0.4 * (attempt + 1))
    except Exception as exc:
        # Keep returning the last successfully generated thumbnail during a temporary network failure so the UI does not suddenly go blank.
        if stale:
            data, mime = stale
            _remember(url, data, mime)
            flight.finish(data, mime)
        else:
            _remember_failure(url, exc)
            flight.finish(error=exc)
        with _cover_lock:
            _cover_flights.pop(url, None)
        if stale:
            return data, mime
        raise
    finally:
        _cover_slots.release()
    _write_disk_cache(url, data)
    _remember(url, data, mime)
    flight.finish(data, mime)
    with _cover_lock:
        _cover_flights.pop(url, None)
    return data, mime


def image_from(version):
    return next(iter(images_from(version)), "")


def images_from(version):
    urls = []
    for image in version.get("images") or []:
        if not isinstance(image, dict) or image.get("type") == "video":
            continue
        url = image.get("url") or ""
        url = thumbnail(url)
        if not url or urlsplit(url).path.lower().endswith((".mp4", ".webm")):
            continue
        if url not in urls:
            urls.append(url)
        if len(urls) == 3:
            break
    return urls


def primary_file(version):
    files = [item for item in (version.get("files") or []) if isinstance(item, dict)]
    return (next((file for file in files if file.get("primary") is True), None)
            or next((file for file in files if file.get("type") == "Model"), None)
            or next(iter(files), {}))


def file_size(file):
    try:
        size = float(file.get("sizeKB") or 0) * 1024
        return round(size) if math.isfinite(size) and size > 0 else 0
    except (TypeError, ValueError, OverflowError):
        return 0


def paid_version(version):
    """Classify using only source-site structural fields, never guessing from names, descriptions or file sizes."""
    access = version.get("paidAccess")
    if not access:
        return False
    if isinstance(access, dict):
        if access.get("permanent") is True:
            return True
        ends = access.get("endsAt")
        if ends:
            try:
                return datetime.fromisoformat(str(ends).replace("Z", "+00:00")) > datetime.now(timezone.utc)
            except (ValueError, TypeError):
                pass
    return True


def without_paid(items):
    """Removes paid versions while keeping free versions in mixed resources and the original pagination cursor."""
    result = []
    for item in items:
        versions = [v for v in item.get("versions", []) if not v.get("paid")]
        if not versions:
            if not item.get("versions") and not item.get("paid"):
                result.append(item)
            continue
        first = next((v for v in versions if str(v["id"]) == str(item.get("version_id"))), versions[0])
        bases = []
        for v in versions:
            if v.get("base") and not any(b["name"] == v["base"] for b in bases):
                bases.append({"name": v["base"], "family": v.get("family", "")})
        result.append({**item, "versions": versions, "bases": bases, "paid": False,
                       "preferred_version_id": first["id"], "version_id": first["id"],
                       "version": first.get("name", ""), "version_name": first.get("name", ""),
                       "base": first.get("base", ""), "family": first.get("family", ""),
                       "thumb": first.get("thumb", ""), "preview_urls": first.get("preview_urls", []),
                       "file_size": first.get("file_size", 0), "trained_words": first.get("trained_words", []),
                       "version_description": first.get("description", "")})
    return result


def normalize(model, host, family, preferred=""):
    versions = []
    bases = []
    for raw in model.get("modelVersions") or []:
        if not isinstance(raw, dict) or not raw.get("id"):
            continue
        base = str(raw.get("baseModel") or "")
        previews = images_from(raw)
        file = primary_file(raw)
        versions.append({"id": raw["id"], "name": raw.get("name") or "",
                         "paid": paid_version(raw), "base": base, "family": family(base), "thumb": next(iter(previews), ""),
                         "preview_urls": previews, "file_size": file_size(file),
                         "trained_words": [str(w).strip() for w in raw.get("trainedWords") or [] if str(w).strip()],
                         "description": raw.get("description") or ""})
        if base and all(item["name"] != base for item in bases):
            bases.append({"name": base, "family": family(base)})
    first = next((v for v in versions if str(v["id"]) == str(preferred)), None) or next(iter(versions), {})
    previews = first.get("preview_urls") or next((v["preview_urls"] for v in versions if v["preview_urls"]), [])
    mid = model.get("id")
    stats = model.get("stats") or {}
    return {"id": mid, "model_id": mid, "name": model.get("name") or "", "type": model.get("type") or "",
            "version_id": first.get("id"), "version": first.get("name", ""), "version_name": first.get("name", ""),
            "base": first.get("base", ""), "family": first.get("family", ""), "bases": bases,
            "versions": versions, "preferred_version_id": preferred, "paid": first.get("paid", False),
            "trained_words": first.get("trained_words", []), "version_description": first.get("description", ""),
            "model_description": model.get("description") or "", "thumb": next(iter(previews), ""),
            "preview_urls": previews, "file_size": first.get("file_size", 0),
            "downloads": stats.get("downloadCount") or 0, "thumbs": stats.get("thumbsUpCount") or 0,
            "page": f"https://{host}/models/{mid}", "source_host": host,
            "source": "civitai" if host == "civitai.com" else host}


def next_cursor(payload, host):
    metadata = payload.get("metadata") or {}
    cursor = metadata.get("nextCursor")
    if cursor is not None and str(cursor) != "":
        return str(cursor)
    page = urlsplit(str(metadata.get("nextPage") or ""))
    if page.hostname in (None, host) and page.path == "/api/v1/models":
        return parse_qs(page.query).get("cursor", [""])[0]
    return ""


def search(query, kind, base, cursor, host, get_json, family, expand=True):
    query = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", query)).strip()
    # Cursors must be used with the exact keywords that started the search, including child cursors from multi-name expansion.
    alternate = re.sub(r"[_-]+", " ", query).strip()
    def fallback(page):
        items, more = search(alternate, kind, base, page, host, get_json, family, expand=expand)
        return items, "alternate:" + more if more else ""

    if cursor and cursor.startswith("alternate:") and alternate and alternate != query:
        return fallback(cursor[len("alternate:"):])
    if expand and query.lower() in QUERY_NAMES:
        forms = [query] + [name for name in QUERY_NAMES if name != query.lower()]
        cursors = [""] * len(forms)
        if cursor:
            try:
                saved = json.loads(base64.urlsafe_b64decode(cursor.removeprefix("names:").encode()))
                if (not cursor.startswith("names:") or not isinstance(saved, dict) or saved.get("query") != query
                        or len(saved["cursors"]) != len(forms)
                        or any(v is not None and not isinstance(v, str) for v in saved["cursors"])):
                    raise ValueError()
                cursors = saved["cursors"]
            except (ValueError, KeyError, TypeError):
                raise ValueError("翻页条件已变化，请重新搜索") from None
        pending = [(i, form) for i, form in enumerate(forms) if cursors[i] is not None]
        def fetch(entry):
            i, form = entry
            return i, search(form, kind, base, cursors[i], host, get_json, family, expand=False)
        merged, seen = [], set()
        with ThreadPoolExecutor(max_workers=3) as pool:
            for i, (items, next_page) in pool.map(fetch, pending):
                cursors[i] = next_page or None
                for item in items:
                    key = (item["source_host"], item["id"])
                    if key not in seen:
                        seen.add(key); merged.append(item)
        next_page = ""
        if any(v is not None for v in cursors):
            next_page = "names:" + base64.urlsafe_b64encode(json.dumps(
                {"query":query, "cursors":cursors}, ensure_ascii=False).encode()).decode()
        return merged, next_page
    preferred = ""
    params = {"limit": 40}
    if kind == "LORA":
        params["types"] = ["LORA", "LoCon"]
    elif kind == "Checkpoint":
        params["types"] = kind
    elif kind:
        raise ValueError("不支持的模型类型")
    if base:
        params["baseModels"] = base
    if cursor:
        params["cursor"] = cursor
    if host == "civitai.red":
        params["nsfw"] = "true"
    if query.startswith(("https://", "http://")):
        link = urlsplit(query)
        link_host = (link.hostname or "").removeprefix("www.")
        if link_host not in HOSTS:
            raise ValueError("请粘贴 Civitai 模型或版本链接")
        host = link_host
        match = re.fullmatch(r"/(?:models|api/v1/models)/(\d+)(?:/[^/]*)?/?", link.path)
        version = re.fullmatch(r"/api/v1/model-versions/(\d+)/?", link.path)
        preferred = parse_qs(link.query).get("modelVersionId", [""])[0]
        if version:
            raw = get_json(f"https://{host}/api/v1/model-versions/{version[1]}")
            model = {**(raw.get("model") or {}), "id": raw.get("modelId") or (raw.get("model") or {}).get("id"),
                     "modelVersions": [raw]}
            return [normalize(model, host, family, version[1])], ""
        if not match:
            raise ValueError("请使用具体模型链接，如 /models/123")
        model = get_json(f"https://{host}/api/v1/models/{match[1]}")
        return [normalize(model, host, family, preferred)], ""
    if query.isdecimal():
        return [normalize(get_json(f"https://{host}/api/v1/models/{int(query)}"), host, family)], ""
    if query.startswith("#"):
        params["tagname"] = query[1:].strip()
    elif query.startswith("@"):
        params["username"] = query[1:].strip()
    elif query:
        params["query"] = query
    else:
        params.update(sort="Most Downloaded", period="Week")
    if query and not any(params.get(key) for key in ("tagname", "username", "query")):
        raise ValueError("请输入名称、标签或作者")
    url = f"https://{host}/api/v1/models?" + urlencode(params, doseq=True)
    data = get_json(url)
    items = [normalize(model, host, family) for model in data.get("items") or [] if isinstance(model, dict)]
    if (not items and not cursor and params.get("query") and alternate
            and alternate != query and not next_cursor(data, host)):
        return fallback("")
    return items, next_cursor(data, host)
