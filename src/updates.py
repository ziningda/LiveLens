"""Read-only update checks against this product's official stable GitHub release."""
from __future__ import annotations

import json
import re
from urllib.request import Request, urlopen

VERSION = "1.1.0"
PROJECT = "ziningda/LiveLens"
RELEASE_URL = "https://github.com/" + PROJECT + "/releases/latest"
API = "https://api.github.com/repos/" + PROJECT + "/releases/latest"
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


def latest():
    req = Request(API, headers={"User-Agent":"LiveLens-update-check",
                                "Accept":"application/vnd.github+json"})
    with urlopen(req, timeout=8) as response:
        if response.geturl() != API or response.status != 200:
            raise ValueError("Unexpected response")
        data = response.read(512*1024+1)
    if len(data)>512*1024:
        raise ValueError("Unexpected release metadata size")
    return json.loads(data)


def check(local_ocr):
    return compare(latest(),local_ocr)

