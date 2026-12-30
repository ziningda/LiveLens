"""Local installation of an already authenticated LiveLens Windows release.

The caller owns a private working directory alongside the application. It must
stop the old program before apply(), and stop a failed launch before raising
from the callback. The caller also owns cleanup of staging and backups.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import stat
import tempfile
from typing import Callable
import unicodedata
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile


_MAX_ENTRIES = 4096
_MAX_BYTES = 2560 * 1024**2
_MAX_FILE = 1024**3
_CHUNK = 1024**2
_EXE = "LiveLens.exe"
_ROOT_FILES = {_EXE, "NOTICE.md", "界面示例.png", "使用说明.md", "第三方说明.md", "翻译效果.png",
               "悬浮控制条.png", "先读我.txt", "译文对比.html"}
_DIRS = {"_internal", "models", "ocrpacks", "licenses", "docs"}
_PRIVATE = {".wav", ".ini", ".log", ".env", ".pyc", ".pdb", ".key", ".pem", ".db",
            ".bak", ".sqlite", ".sqlite3", ".pfx", ".mp4"}
_BAD_CHAR = re.compile(r'[\x00-\x1f<>:"/\\|?*~]')
_DEVICE = re.compile(r"CON|PRN|AUX|NUL|CLOCK\$|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]", re.I)
_FULL = {
    "_internal/base_library.zip", "_internal/VoiceBridge.exe", "_internal/espeak-ng.dll",
    "_internal/espeak-ng-data/phondata", "_internal/opencc/clib/share/opencc/s2tw.json",
    "_internal/opencc/clib/share/opencc/t2s.json", "licenses/OpenCC/LICENSE", "译文对比.html",
    "ocrpacks/languages.json", "ocrpacks/manifest.json", "ocrpacks/version.txt",
    "models/nllb/sentencepiece.bpe.model", "models/nllb/shared_vocabulary.txt",
    *(f"models/{model}/{name}" for model in ("nllb", "tiny", "base", "small")
      for name in ("model.bin", "config.json")),
    *(f"models/{model}/{name}" for model in ("tiny", "base", "small")
      for name in ("tokenizer.json", "vocabulary.txt")),
    *(f"ocrpacks/tessdata/{code}.traineddata" for code in
      "chi_sim chi_tra eng jpn kor fra spa deu ita por rus ara hin tha vie ind msa nld pol tur "
      "ukr ell heb fas ben swe dan ces ron fin".split()),
}


class RollbackError(RuntimeError):
    """The backup must be retained for manual recovery."""


def _validate_name(parts: tuple[str, ...], directory: bool) -> None:
    if not parts or len(parts) > 24 or len("/".join(parts)) > 512:
        raise ValueError("更新包路径无效")
    if parts[0] not in (_ROOT_FILES if len(parts) == 1 and not directory else _DIRS):
        raise ValueError("更新包包含未授权的路径")
    for part in parts:
        if (not part or len(part) > 255 or part.startswith(".") or part.endswith((" ", "."))
                or _BAD_CHAR.search(part) or _DEVICE.fullmatch(part.split(".")[0].rstrip())
                or part.casefold() == "__pycache__" or Path(part).suffix.casefold() in _PRIVATE):
            raise ValueError("更新包包含不安全或私有的文件名")


def _register(nodes, parts, directory):
    """Reject duplicates, Windows aliases and file/directory conflicts in either order."""
    _validate_name(parts, directory)
    for i in range(1, len(parts) + 1):
        name = "/".join(parts[:i])
        key = unicodedata.normalize("NFC", name.upper().casefold())
        folder = i < len(parts) or directory
        explicit = i == len(parts)
        old = nodes.get(key)
        if old and (old[:2] != (name, folder) or (explicit and old[2])):
            raise ValueError(f"更新包路径冲突：{name}")
        if not old or explicit:
            nodes[key] = name, folder, explicit


def _entries(package: ZipFile, patch: bool):
    if len(package.infolist()) > _MAX_ENTRIES:
        raise ValueError("更新包文件过多")
    nodes, files, nonempty = {}, [], set()
    total = 0
    root_seen = False
    for info in package.infolist():
        name = info.orig_filename
        folder = info.is_dir()
        kind = stat.S_IFMT(info.external_attr >> 16)
        if (name != info.filename or not name.startswith("LiveLens/")
                or info.flag_bits & 1 or info.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                or info.external_attr & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or kind not in (0, stat.S_IFDIR if folder else stat.S_IFREG)
                or (info.external_attr & stat.FILE_ATTRIBUTE_DIRECTORY and not folder)
                or (folder and info.file_size)):
            raise ValueError("更新包条目格式异常")
        total += info.file_size
        if total > _MAX_BYTES or info.file_size > _MAX_FILE:
            raise ValueError("更新包解压大小超限")
        if name == "LiveLens/" and not root_seen:
            root_seen = True
            continue
        relative = name.removeprefix("LiveLens/").removesuffix("/")
        parts = tuple(relative.split("/"))
        _register(nodes, parts, folder)
        if not folder:
            files.append((info, Path(*parts)))
            if info.file_size:
                nonempty.add(relative)
    required = {_EXE} if patch else _FULL | {_EXE}
    if missing := required - nonempty:
        raise ValueError(f"更新包缺少有效文件：{min(missing)}")
    return files


def _kind(path: Path) -> int | None:
    try:
        meta = path.lstat()
    except FileNotFoundError:
        return None
    if (stat.S_ISLNK(meta.st_mode)
            or getattr(meta, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError(f"更新路径不允许链接或目录联接：{path}")
    return stat.S_IFMT(meta.st_mode)


def _root(path: Path, *, new: bool) -> Path:
    path = Path(path).absolute()
    if ".." in path.parts or path == path.parent:
        raise ValueError("更新目录无效")
    for parent in reversed(path.parents):
        if _kind(parent) != stat.S_IFDIR:
            raise NotADirectoryError(parent)
    kind = _kind(path)
    if new and kind is not None:
        raise FileExistsError(path)
    if not new and kind != stat.S_IFDIR:
        raise NotADirectoryError(path)
    return path


def unpack(archive: Path, stage: Path, patch: bool) -> None:
    """Publish a new staging directory only after every entry passes CRC and size checks."""
    stage = _root(stage, new=True)
    with ZipFile(archive) as package:
        files = _entries(package, patch)
        with tempfile.TemporaryDirectory(dir=stage.parent) as temp:
            payload = Path(temp) / "payload"
            payload.mkdir()
            for info, rel in files:
                dest = payload / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                with package.open(info) as source, dest.open("xb") as output:
                    remaining = info.file_size
                    while data := source.read(_CHUNK):
                        remaining -= len(data)
                        if remaining < 0:
                            raise ValueError("更新包内容超过声明的大小")
                        output.write(data)
                    if remaining:
                        raise ValueError("更新包文件不完整")
            payload.rename(stage)


def _inventory(stage: Path) -> list[Path]:
    files, nodes = [], {}
    pending = [stage]
    while pending:
        for path in pending.pop().iterdir():
            rel = path.relative_to(stage)
            kind = _kind(path)
            _register(nodes, rel.parts, kind == stat.S_IFDIR)
            if kind == stat.S_IFDIR:
                pending.append(path)
            elif kind == stat.S_IFREG:
                files.append(rel)
            else:
                raise ValueError(f"无效的更新文件：{rel}")
    if Path(_EXE) not in files or not (stage / _EXE).stat().st_size:
        raise ValueError("更新目录缺少程序文件")
    # Keep the old entry point available until all other files are ready.
    return sorted(files, key=lambda p: (p.name == _EXE, p.as_posix()))


def _target(root: Path, rel: Path, created: list[Path] | None = None) -> Path:
    """Walk without following reparse points, creating only missing directories."""
    current = root
    if _kind(current) != stat.S_IFDIR:
        raise NotADirectoryError(root)
    for part in rel.parts[:-1]:
        current /= part
        kind = _kind(current)
        if kind is None:
            if created is None:
                break
            current.mkdir()
            created.append(current)
        elif kind != stat.S_IFDIR:
            raise NotADirectoryError(current)
    target = root / rel
    if _kind(target) not in (None, stat.S_IFREG):
        raise ValueError(f"更新目标不是普通文件：{target}")
    return target


def _unchanged(src: Path, dest: Path) -> bool:
    if _kind(dest) is None or src.stat().st_size != dest.stat().st_size:
        return False
    with src.open("rb") as a, dest.open("rb") as b:
        while block := a.read(_CHUNK):
            if block != b.read(len(block)):
                return False
        return not b.read(1)


def apply(stage: Path, app: Path, backup: Path, launch: Callable[[], None]) -> None:
    """Move changed files on a single volume, undoing replacements if launch fails.

    The three directories must be separate. A successful call leaves replaced
    originals in backup. RollbackError means some originals could not be restored.
    """
    stage, app, backup = _root(stage, new=False), _root(app, new=False), _root(backup, new=True)
    roots = [p.resolve() for p in (stage, app, backup)]
    if any(a.is_relative_to(b) for i, a in enumerate(roots) for j, b in enumerate(roots) if i != j):
        raise ValueError("安装、解压和备份路径必须互相独立")
    if len({p.stat().st_dev for p in (stage, app, backup.parent)}) != 1:
        raise ValueError("更新目录和安装目录必须在同一卷")
    changes = [rel for rel in _inventory(stage) if not _unchanged(stage / rel, _target(app, rel))]
    backup.mkdir()
    history = []
    created = []
    try:
        for rel in changes:
            source = _target(stage, rel)
            dest = _target(app, rel, created)
            old = _kind(dest) is not None
            if old:
                saved = _target(backup, rel, [])
                os.replace(dest, saved)
                history.append((rel, True))
            os.replace(source, dest)
            if not old:
                history.append((rel, False))
        launch()
    except BaseException as exc:
        failed = []
        for rel, old in reversed(history):
            try:
                dest = _target(app, rel)
                if old:
                    os.replace(_target(backup, rel), dest)
                elif _kind(dest) is not None:
                    os.replace(dest, _target(stage, rel))
            except (ValueError, OSError):
                failed.append(str(rel))
        for directory in reversed(created):
            try:
                directory.rmdir()  # Never remove unrelated files created by a launch.
            except OSError:
                pass
        if failed:
            raise RollbackError(f"部分文件恢复失败，请保留备份 {backup}：{', '.join(failed)}") from exc
        raise
