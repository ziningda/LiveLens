"""Reject local build paths in a Mac bundle, including compressed Python code."""
from __future__ import annotations

import argparse
import mmap
import os
from pathlib import Path
from zipfile import ZipFile

from PyInstaller.archive.readers import CArchiveReader


def check_bundle(app: Path) -> None:
    home = Path.home()
    roots = {home, home.resolve(), Path(__file__).resolve().parents[1]}
    if os.environ.get("LIVELENS_BUILD"):
        roots.add(Path(os.environ["LIVELENS_BUILD"]).resolve())
    markers = {os.fsencode(path) + b"/" for path in roots if path != Path("/")}
    # Check the build user's temporary folder, not unrelated paths baked into
    # third-party wheels by their upstream build service.
    temp = os.fsencode(os.environ.get("TMPDIR", "")).removeprefix(b"/private")
    if temp.startswith(b"/var/folders/"):
        markers.add(temp.rstrip(b"/") + b"/")
    failures = set()
    counts = {"files": 0, "links": 0, "embedded": 0}

    def inspect(data, name):
        if any(data.find(marker) >= 0 for marker in markers):
            failures.add(str(name))

    exe = app / "Contents/MacOS/LiveLens"
    archive = CArchiveReader(str(exe))
    pyz_seen = False
    for entry in archive.toc:
        if entry.endswith(".pyz"):
            pyz_seen = True
            pyz = archive.open_embedded_archive(entry)
            for name in pyz.toc:
                raw = pyz.extract(name, raw=True)
                if raw is not None:
                    inspect(raw, "PYZ/" + name)
                    counts["embedded"] += 1
        else:
            inspect(archive.extract(entry), "CArchive/" + entry)
            counts["embedded"] += 1
    if not pyz_seen:
        raise ValueError("缺少 PyInstaller 模块归档，无法核对构建路径。")

    contents = (app / "Contents").resolve(strict=True)
    for item in app.rglob("*"):
        relative = item.relative_to(app)
        if item.is_symlink():
            counts["links"] += 1
            if os.path.isabs(os.readlink(item)) or not item.resolve(strict=True).is_relative_to(contents):
                failures.add(str(relative))
        elif item.is_file():
            counts["files"] += 1
            if item.stat().st_size:
                with item.open("rb") as data, mmap.mmap(data.fileno(), 0, access=mmap.ACCESS_READ) as raw:
                    inspect(raw, relative)
            if item.suffix == ".zip":
                with ZipFile(item) as nested:
                    for member in nested.infolist():
                        inspect(nested.read(member), relative)
                        counts["embedded"] += 1

    if failures:
        raise ValueError("应用包含构建机路径或外部链接：" + ", ".join(sorted(failures)[:12]))
    print("Bundle path audit passed", counts, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    check_bundle(parser.parse_args().app)
