"""Select an official Windows release and stage it only after byte verification."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import tempfile
import threading
import time
from typing import Callable
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

# Pin this independently of the update-check endpoint and user settings.
_RELEASES = "https://github.com/ziningda/LiveLens/releases"
_VERSION = r"(?:0|[1-9][0-9]{0,5})(?:\.(?:0|[1-9][0-9]{0,5})){2}"
_MAX_BYTES = 2 * 1024**3
_HOSTS = frozenset(("github.com", "release-assets.githubusercontent.com",
                    "objects.githubusercontent.com", "github-releases.githubusercontent.com"))


def _version(value):
    if isinstance(value, str) and re.fullmatch(_VERSION, value):
        return tuple(map(int, value.split(".")))
    return None


def _url(version, name):
    return f"{_RELEASES}/download/v{version}/{name}"


def _valid_size(size):
    return type(size) is int and 0 < size <= _MAX_BYTES


def choose_asset(data: dict, installed: str) -> dict | None:
    """Prefer a verified direct patch. Never infer a URL or digest from a suffix."""
    if (not isinstance(data, dict) or data.get("draft") is not False
            or data.get("prerelease") is not False):
        return None
    tag = data.get("tag_name")
    assets = data.get("assets")
    if not isinstance(tag, str) or not tag.startswith("v") or not isinstance(assets, list):
        return None
    version = tag[1:]
    old, new = _version(installed), _version(version)
    if not old or not new or new <= old:
        return None
    if "html_url" in data and data["html_url"] != f"{_RELEASES}/tag/{tag}":
        return None
    choices = ((f"LiveLens-Update-{installed}-to-{version}-Windows.zip", True),
               (f"LiveLens-{version}-Windows-x64-Portable.zip", False))
    for name, is_patch in choices:
        matches = [a for a in assets if isinstance(a, dict) and a.get("name") == name]
        if len(matches) != 1:
            continue
        item = matches[0]
        size, digest = item.get("size"), item.get("digest")
        url = item.get("browser_download_url")
        if (item.get("state") == "uploaded" and _valid_size(size)
                and isinstance(digest, str) and re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest)
                and url == _url(version, name)):
            return {"version": version, "name": name, "url": url, "size": size,
                    "sha256": digest[7:].lower(), "patch": is_patch}
    return None


def _validate(asset):
    """Recheck the supplied download descriptor before any network activity."""
    version, name = asset.get("version"), asset.get("name")
    new = _version(version)
    if not new or not isinstance(name, str):
        raise ValueError("更新包版本或文件名不正确。")
    if asset.get("patch") is True:
        match = re.fullmatch(rf"LiveLens-Update-({_VERSION})-to-{re.escape(version)}-Windows\.zip", name)
        if not match or _version(match[1]) >= new:
            raise ValueError("增量更新包版本不匹配。")
    elif asset.get("patch") is not False or name != f"LiveLens-{version}-Windows-x64-Portable.zip":
        raise ValueError("完整更新包版本不匹配。")
    if (asset.get("url") != _url(version, name) or not _valid_size(asset.get("size"))
            or not isinstance(asset.get("sha256"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", asset["sha256"])):
        raise ValueError("更新包下载地址、大小或校验信息不正确。")


def _active(stop):
    if stop.is_set():
        raise InterruptedError("已取消下载。")


def _trusted(url):
    parts = urlsplit(url)
    if (parts.scheme != "https" or parts.netloc not in _HOSTS
            or "#" in url or "\\" in url or re.search(r"[\x00-\x20\x7f]", url)):
        raise ValueError("更新包只允许从受信任的 GitHub HTTPS 地址下载。")


class _GitHubRedirect(HTTPRedirectHandler):
    def __init__(self, stop):
        self.stop = stop

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Validate every hop *before* following it, not only the final URL.
        try:
            _active(self.stop)
            _trusted(newurl)
        except (InterruptedError, ValueError):
            fp.close()
            raise
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _stream(response, file, size, digest, progress, stop):
    _active(stop)
    _trusted(response.geturl())
    if response.status != 200 or response.headers.get("Content-Encoding", "identity").lower() != "identity":
        raise ValueError("更新包下载响应异常。")
    length = response.headers.get("Content-Length")
    if length is not None and length.strip() != str(size):
        raise ValueError("服务器返回的更新包大小不符。")
    received = 0
    sha = hashlib.sha256()
    last = time.monotonic()
    # read1 returns after one buffered socket read so a slow stream stays cancellable.
    read = getattr(response, "read1", response.read)
    while True:
        _active(stop)
        chunk = read(min(256 * 1024, size - received + 1))
        _active(stop)
        if not chunk:
            break
        received += len(chunk)
        if received > size:
            raise ValueError("更新包超出声明的大小。")
        file.write(chunk)
        sha.update(chunk)
        now = time.monotonic()
        if received < size and now - last >= .1:
            progress(received, size)
            last = now
    if received != size or sha.hexdigest() != digest:
        raise ValueError("更新包大小或 SHA-256 校验失败。请重新下载。")


def download(asset: dict, destination: Path, progress: Callable[[int, int], None],
             stop: threading.Event) -> None:
    """Download offline installation media. Cancellation raises InterruptedError."""
    _active(stop)
    descriptor = dict(asset)
    _validate(descriptor)
    size = descriptor["size"]
    destination = Path(destination)
    request = Request(descriptor["url"], headers={"User-Agent": "LiveLens-update-download",
                      "Accept": "application/octet-stream", "Accept-Encoding": "identity"})
    opener = build_opener(_GitHubRedirect(stop))
    progress(0, size)
    _active(stop)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".livelens-",
                                       suffix=".part", delete=False)
    try:
        with temp, opener.open(request, timeout=8) as response:
            _stream(response, temp, size, descriptor["sha256"], progress, stop)
            temp.flush()
            os.fsync(temp.fileno())
        _active(stop)
        progress(size, size)
        _active(stop)
        os.replace(temp.name, destination)
    except OSError:
        _active(stop)
        raise
    finally:
        Path(temp.name).unlink(missing_ok=True)
