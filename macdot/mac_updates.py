"""Independent stable updates for LiveLens Mac Dot, arm64.

A release is a complete signed LiveLens.app including OCR and models. Build
the ZIP with /usr/bin/zip -qry from the app's parent to preserve relative
framework symlinks. Never publish these assets under a Windows or Pro tag.
"""
from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import ssl
import stat
import subprocess
import sys
import time
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

# Share only the platform-independent GitHub HTTPS and integrity checks.
import update_download as transport


VERSION = "1.1.0"
BUNDLE = "com.ziningda.LiveLens.macdot"
APP = "LiveLens.app"
EXE = Path("Contents/MacOS/LiveLens")
# Set only in reviewed release sources. Never load this from user preferences,
# environment, remote metadata or the archive being authenticated.
TEAM_ID = ""
TAG = "mac-dot-v"
BASE = "https://github.com/ziningda/LiveLens/releases"
RELEASE_URL = BASE + "?q=mac-dot-v"
API = "https://api.github.com/repos/ziningda/LiveLens/releases"
_JOB = re.compile(r"\.LiveLens-macdot-[a-f0-9]{32}")
_MAX_UNPACKED = 4 * 1024**3


def due(now, last):
    return last <= 0 or now < last or now - last >= 86400


def version_tuple(version):
    result = transport._version(version)
    if result is None:
        raise ValueError("版本号无效。")
    return result


def _valid(asset, installed):
    version = asset.get("version")
    if not transport._version(version) or not transport._version(installed):
        return False
    name = f"LiveLens-{version}-Mac-Dot-arm64.zip"
    return (version_tuple(version) > version_tuple(installed)
            and asset.get("name") == name and asset.get("patch") is False
            and asset.get("url") == f"{BASE}/download/{TAG}{version}/{name}"
            and transport._valid_size(asset.get("size"))
            and isinstance(asset.get("sha256"), str)
            and re.fullmatch("[0-9a-f]{64}", asset["sha256"]) is not None)


def _candidate(data, installed):
    if (not isinstance(data, dict) or data.get("draft") is not False
            or data.get("prerelease") is not False or not isinstance(data.get("assets"), list)):
        return None
    tag = data.get("tag_name")
    if not isinstance(tag, str) or not tag.startswith(TAG) or data.get("html_url") != f"{BASE}/tag/{tag}":
        return None
    version = tag[len(TAG):]
    name = f"LiveLens-{version}-Mac-Dot-arm64.zip"
    matches = [x for x in data["assets"] if isinstance(x, dict) and x.get("name") == name]
    if len(matches) != 1 or matches[0].get("state") != "uploaded":
        return None
    item = matches[0]
    digest = item.get("digest")
    if not isinstance(digest, str) or not digest.startswith("sha256:"):
        return None
    asset = dict(version=version, patch=False, name=name, url=item.get("browser_download_url"),
                 size=item.get("size"), sha256=digest[7:].lower())
    return asset if _valid(asset, installed) else None


def choose_asset(data, installed):
    releases = data if isinstance(data, list) else [data]
    return max((a for row in releases if (a := _candidate(row, installed))),
               key=lambda a: version_tuple(a["version"]), default=None)


def compare(data, local_ocr=None):
    asset = choose_asset(data, VERSION)
    return [f"映译 Mac 版 v{asset['version']}"] if asset else []


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        fp.close()
        raise ValueError("版本查询地址异常。")


def _opener(redirect):
    try:
        import certifi
    except ImportError:
        context = ssl.create_default_context()
    else:
        context = ssl.create_default_context(cafile=certifi.where())
    return build_opener(HTTPSHandler(context=context), redirect)


def latest():
    """A global /latest may point at Windows or Pro. Never follow metadata links."""
    releases = []
    opener = _opener(_NoRedirect())
    for page in range(1, 11):
        url = f"{API}?per_page=30&page={page}"
        request = Request(url, headers={"User-Agent": "LiveLens-Mac-Dot-update-check",
                                         "Accept": "application/vnd.github+json"})
        with opener.open(request, timeout=8) as response:
            if response.status != 200 or response.geturl() != url:
                raise ValueError("版本查询响应异常。")
            raw = response.read(4 * 1024**2 + 1)
        if len(raw) > 4 * 1024**2:
            raise ValueError("版本查询结果过大。")
        batch = json.loads(raw)
        if not isinstance(batch, list) or len(batch) > 30:
            raise ValueError("版本列表格式异常。")
        releases.extend(batch)
        if len(batch) < 30:
            return releases
    raise ValueError("版本列表未读完，请在 GitHub 查看 Mac 版。")


def _download(asset, path, progress, stop):
    transport._active(stop)
    if not _valid(asset, VERSION):
        raise ValueError("更新包不适用于当前 Mac 版。")
    request = Request(asset["url"], headers={"User-Agent": "LiveLens-Mac-Dot-update",
                      "Accept": "application/octet-stream", "Accept-Encoding": "identity"})
    opener = _opener(transport._GitHubRedirect(stop))
    with opener.open(request, timeout=15) as response, path.open("xb") as target:
        transport._stream(response, target, asset["size"], asset["sha256"],
                          lambda n, total: progress("正在下载 Mac 版", int(n * 70 / total)), stop)
        target.flush()
        os.fsync(target.fileno())
    transport._active(stop)


def _unpack(archive, work, stop):
    """Extract regular files first in a private new directory, then confined links."""
    app = work / APP
    app.mkdir()
    contents = app / "Contents"
    contents.mkdir()
    seen = set()
    links = []
    total = 0
    with ZipFile(archive) as package:
        if len(package.infolist()) > 30000:
            raise ValueError("更新包文件过多。")
        for item in package.infolist():
            transport._active(stop)
            parts = item.filename.removesuffix("/").split("/")
            kind = stat.S_IFMT(item.external_attr >> 16)
            total += item.file_size
            if (item.filename != item.orig_filename or item.flag_bits & 1
                    or item.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                    or total > _MAX_UNPACKED or item.file_size > 1024**3
                    or (item.is_dir() and (kind not in (0, stat.S_IFDIR) or item.file_size))
                    or (not item.is_dir() and kind not in (0, stat.S_IFREG, stat.S_IFLNK))
                    or parts[:2] != [APP, "Contents"][:len(parts)]
                    or len(parts) > 48 or len(item.filename) > 1024
                    or any(p in ("", ".", "..") or re.search(r"[\x00-\x1f\\:]", p) for p in parts)):
                raise ValueError("更新包内含不安全的路径或条目。")
            dest = work.joinpath(*parts)
            key = str(dest).casefold()
            if key in seen:
                raise ValueError("更新包路径重复。")
            seen.add(key)
            if item.is_dir():
                dest.mkdir(parents=True, exist_ok=True)
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            if kind == stat.S_IFLNK:
                if not 0 < item.file_size <= 1024:
                    raise ValueError("更新包链接异常。")
                target = package.read(item).decode("utf-8")
                absolute = Path(os.path.normpath(dest.parent / target))
                # Allow the leading ../ used by PyInstaller, but never a
                # parent traversal through a different link.
                tail = target.split("/")
                while tail and tail[0] == "..":
                    tail.pop(0)
                if (os.path.isabs(target) or re.search(r"[\x00-\x1f\\:]", target)
                        or not tail or any(p in ("", ".", "..") for p in tail)
                        or not absolute.is_relative_to(contents)):
                    raise ValueError("更新包链接超出应用范围。")
                links.append((dest, target))
                continue
            with package.open(item) as source, dest.open("xb") as output:
                while chunk := source.read(1024**2):
                    transport._active(stop)
                    output.write(chunk)
                if output.tell() != item.file_size:
                    raise ValueError("更新包文件不完整。")
            dest.chmod(0o755 if item.external_attr >> 16 & 0o111 else 0o644)
        for link, target in links:
            link.symlink_to(target)
        for link, _ in links:
            if not link.resolve(strict=True).is_relative_to(contents):
                raise ValueError("更新包链接超出应用范围。")
    return app


def _verify(app, version):
    if not re.fullmatch("[A-Z0-9]{10}", TEAM_ID):
        raise RuntimeError("此版本未配置 Developer ID 签名，请从 Mac 版发布页手动下载。")
    info = app / "Contents/Info.plist"
    exe = app / EXE
    if (app.name != APP or app.resolve() != app or not app.is_dir()
            or info.resolve() != info or exe.resolve() != exe
            or not exe.is_file() or not os.access(exe, os.X_OK) or info.stat().st_size > 1024**2):
        raise ValueError("Mac 版程序路径异常。")
    with info.open("rb") as file:
        data = plistlib.load(file)
    if (data.get("CFBundleIdentifier") != BUNDLE or data.get("CFBundleExecutable") != EXE.name
            or data.get("CFBundleShortVersionString") != version
            or data.get("CFBundlePackageType") != "APPL"):
        raise ValueError("应用标识或版本不匹配。")
    requirement = (f'=anchor apple generic and identifier "{BUNDLE}" and '
                   'certificate 1[field.1.2.840.113635.100.6.2.6] exists and '
                   'certificate leaf[field.1.2.840.113635.100.6.1.13] exists and '
                   f'certificate leaf[subject.OU] = "{TEAM_ID}"')
    result = subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict",
                             "-R", requirement, str(app)], capture_output=True, timeout=120)
    if result.returncode:
        raise ValueError("Apple Developer ID 签名校验失败。")


def _running():
    exe = Path(sys.executable).resolve()
    if sys.platform != "darwin" or not getattr(sys, "frozen", False) or exe.parts[-4:] != (APP, *EXE.parts):
        raise RuntimeError("升级仅适用于独立打包的 LiveLens.app。")
    return exe.parents[2]


def _job(app, name):
    if not _JOB.fullmatch(name):
        raise ValueError("升级任务无效。")
    job = app.parent / name
    mode = job.lstat()
    if (not stat.S_ISDIR(mode.st_mode) or mode.st_uid != os.geteuid() or mode.st_mode & 0o077
            or job.resolve() != job):
        raise ValueError("升级目录必须为专用目录。")
    return job


def _start(app, *args):
    env = os.environ.copy()
    for key in ("QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH", "QML2_IMPORT_PATH",
                "_MEIPASS2", "_PYI_APPLICATION_HOME_DIR", "DYLD_LIBRARY_PATH"):
        env.pop(key, None)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return subprocess.Popen([str(app / EXE), *args], env=env, cwd=app.parent, close_fds=True)


def _wait(child, marker, seconds, stop=None):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if stop is not None:
            transport._active(stop)
        if child.poll() is not None:
            raise RuntimeError("升级程序已退出。")
        if marker.is_file() and not marker.is_symlink():
            return
        time.sleep(0.1)
    raise TimeoutError("升级程序未响应。")


def _terminate(child):
    if child and child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=10)


def prepare(asset, progress, stop):
    app = _running()
    asset = dict(asset)
    transport._active(stop)
    _verify(app, VERSION)
    if not _valid(asset, VERSION):
        raise ValueError("更新包与当前版本不匹配。")
    if shutil.disk_usage(app.parent).free < asset["size"] + _MAX_UNPACKED:
        raise RuntimeError("更新空间不足。")
    job = app.parent / (".LiveLens-macdot-" + os.urandom(16).hex())
    job.mkdir(mode=0o700)
    child = None
    try:
        archive = job / "update.zip"
        _download(asset, archive, progress, stop)
        progress("正在检查并解压 Mac 版", 72)
        stage = _unpack(archive, job, stop)
        archive.unlink()
        progress("正在验证开发者签名", 85)
        _verify(stage, asset["version"])
        transport._active(stop)
        progress("正在准备安全重启", 95)
        child = _start(app, "--apply-update", asset["version"], job.name)
        _wait(child, job / "armed", 150, stop)
        return job, child
    except BaseException:
        _terminate(child)
        shutil.rmtree(job, ignore_errors=True)
        raise


def commit(prepared):
    job, child = prepared
    if (child.poll() is not None or job != _job(_running(), job.name)
            or not (job / "armed").is_file()):
        raise RuntimeError("升级进程已退出。")
    (job / "confirmed").touch(exist_ok=False)


def cancel(prepared):
    job, child = prepared
    if job == _job(_running(), job.name) and not (job / "confirmed").exists():
        _terminate(child)
        shutil.rmtree(job, ignore_errors=True)


def _swap(first, second):
    """Atomic exchange on APFS. No non-atomic fallback on incompatible volumes."""
    rename = ctypes.CDLL(None, use_errno=True).renamex_np
    rename.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint)
    rename.restype = ctypes.c_int
    if rename(os.fsencode(first), os.fsencode(second), 0x02 | 0x10):  # SWAP | NOFOLLOW_ANY
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error))


class RollbackError(RuntimeError):
    """Preserve the job, which contains the original signed bundle."""


def _apply(app, stage, version, launch):
    if stage != _job(app, stage.parent.name) / APP or version_tuple(version) <= version_tuple(VERSION):
        raise ValueError("升级路径或版本无效。")
    _verify(app, VERSION)
    _verify(stage, version)
    _swap(app, stage)
    try:
        launch()
    except BaseException:
        try:
            _swap(app, stage)
        except OSError as exc:
            raise RollbackError(f"请保留旧版本备份 {stage}") from exc
        raise


def _restart(app, job, flag, version):
    child = _start(app, flag, job.name, version)
    try:
        _wait(child, job / "started", 60)
    except BaseException:
        _terminate(child)
        raise


def _recovery_notice(text):
    """The original GUI has already exited, so the helper must report failure."""
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox

        gui = QApplication.instance() or QApplication([])
        gui.setApplicationName("映译 LiveLens Mac 版")
        QMessageBox.critical(None, "映译 · 升级未完成", text)
    except Exception:
        print(text, file=sys.stderr)


def worker(version, job_name):
    """Run the existing, signed executable a second time in headless mode."""
    app = _running()
    job = _job(app, job_name)
    parent = os.getppid()
    image = ctypes.create_string_buffer(4096)
    if (parent <= 1 or ctypes.CDLL(None).proc_pidpath(parent, image, len(image)) <= 0
            or Path(os.fsdecode(image.value)).resolve() != app / EXE):
        return 2
    _verify(app, VERSION)
    with (job / "armed").open("x", encoding="ascii") as marker:
        marker.write(str(os.getpid()))
    deadline = time.monotonic() + 90
    while os.getppid() == parent and time.monotonic() < deadline:
        time.sleep(0.1)
    if os.getppid() == parent or not (job / "confirmed").is_file():
        return 3
    try:
        _apply(app, job / APP, version, lambda: _restart(app, job, "--updated", version))
    except RollbackError as exc:
        _recovery_notice(str(exc))
        return 4  # Never remove the signed backup if the volume refused a rollback.
    except Exception:
        try:
            _verify(app, VERSION)
            _restart(app, job, "--restored", VERSION)
        except Exception:
            _recovery_notice(f"旧版未能自动启动。请保留以下目录以便检查。\n{app}\n{job}")
            return 5
    shutil.rmtree(job, ignore_errors=True)
    return 0


def acknowledge(flag, job_name, version):
    """The first GUI event-loop turn acknowledges only a matching live helper."""
    if flag not in ("--updated", "--restored") or version != VERSION:
        return None
    try:
        job = _job(_running(), job_name)
        if ((job / "armed").read_text(encoding="ascii") != str(os.getppid())
                or not (job / "confirmed").is_file()):
            return None
        (job / "started").touch(exist_ok=False)
    except (ValueError, OSError, RuntimeError):
        return None
    return lambda: None  # The headless parent owns the backup until it observes this marker.
