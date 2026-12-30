"""Read-only update checks against this product's official stable GitHub release."""
from __future__ import annotations

import json
import re
import sys
from urllib.request import Request, urlopen

VERSION = "1.1.0"
MAC_VERSION: str = "1.1.0"
PROJECT = "ziningda/LiveLens"
RELEASE_URL = "https://github.com/" + PROJECT + "/releases/latest"
API = "https://api.github.com/repos/" + PROJECT + "/releases/latest"
MAC_API = "https://api.github.com/repos/" + PROJECT + "/releases?per_page=30"
PERIOD = 86400


def due(now, last):
    return last <= 0 or now < last or now - last >= PERIOD


def version_tuple(version):
    if not re.fullmatch(r"\d{1,6}\.\d{1,6}\.\d{1,6}", version, re.ASCII):
        raise ValueError("Invalid release version")
    return tuple(map(int, version.split(".")))


def compare(data, local_ocr):
    if not isinstance(data,dict):
        raise ValueError("Expected a GitHub release")
    if data.get("draft") or data.get("prerelease"):
        return []
    version = data["tag_name"].removeprefix("v")
    assets = {item["name"] for item in data["assets"] if item.get("state")=="uploaded"}
    available = []
    if (version_tuple(version) > version_tuple(VERSION)
            and f"LiveLens-{version}-Windows-x64-Portable.zip" in assets):
        available.append("程序 v" + version)
    packs = [m[1] for name in assets if (m:=re.fullmatch(
        r"LiveLens-OCR-([0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6})\.zip",name))]
    if packs:
        latest = max(packs,key=version_tuple)
        if version_tuple(latest)>version_tuple(local_ocr):
            available.append("识别包 v" + latest)
    return available


def _fetch(url, limit):
    req = Request(url, headers={"User-Agent":"LiveLens-update-check",
                                "Accept":"application/vnd.github+json"})
    options = {}
    if sys.platform == "darwin":
        # Bundled OpenSSL's default CA path may only exist on the build Mac.
        import ssl
        import truststore
        options["context"] = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    with urlopen(req, timeout=8, **options) as response:
        if response.geturl() != url or response.status != 200:
            raise ValueError("Unexpected response")
        data = response.read(limit+1)
    if len(data)>limit:
        raise ValueError("Unexpected release metadata size")
    return json.loads(data)


def latest():
    return _fetch(API, 512*1024)


def mac_release_url(version):
    # Only open an official tag. Never use a URL supplied in the release body.
    version_tuple(version)
    return f"https://github.com/{PROJECT}/releases/tag/mac-pro-v{version}"


def latest_mac():
    """Mac-Pro has a separate release channel. Keep /latest for Windows."""
    for page in range(1, 5):
        releases = _fetch(f"{MAC_API}&page={page}", 2*1024*1024)
        if not isinstance(releases, list):
            raise ValueError("Expected a list of GitHub releases")
        versions = []
        for release in releases:
            if not isinstance(release, dict) or release.get("draft") or release.get("prerelease"):
                continue
            tag = release.get("tag_name")
            if not isinstance(tag, str) or not tag.startswith("mac-pro-v"):
                continue
            version = tag.removeprefix("mac-pro-v")
            try:
                version_tuple(version)
            except ValueError:
                continue
            name = f"LiveLens-Mac-Pro-{version}-macOS-arm64.zip"
            assets = release.get("assets")
            if isinstance(assets, list) and any(
                    isinstance(item, dict) and item.get("state") == "uploaded"
                    and item.get("name") == name and item.get("size", 0) > 0
                    for item in assets):
                versions.append(version)
        if versions:
            return max(versions, key=version_tuple)
        if len(releases) < 30:
            break
    raise ValueError("No downloadable Mac-Pro release")


def check(local_ocr):
    return compare(latest(),local_ocr)

