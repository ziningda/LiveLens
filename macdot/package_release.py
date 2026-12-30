"""Offline arm64 packaging. Run from the checkout with Python 3.12.

python -B macdot/package_release.py --app "$BUILD_ROOT/dist/LiveLens.app" \
    --output "$BUILD_ROOT/release"

Supply a new output folder outside the repository. Use --require-developer-id
to require the updater's pinned Developer ID. This never signs, notarizes,
uploads, installs an app, or creates Git references.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import plistlib
import stat
import subprocess
import sys
import tempfile
from threading import Event
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "macdot"), str(ROOT), str(ROOT / "src")]
import mac_updates as updates
from check_bundle import check_bundle
from prepare_assets import MODELS, digest, prepare_models


def _identity(app: Path, require_developer_id: bool) -> dict:
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    expected = {"CFBundleIdentifier": updates.BUNDLE, "CFBundleExecutable": updates.EXE.name,
                "CFBundlePackageType": "APPL", "CFBundleShortVersionString": updates.VERSION}
    if app.name != updates.APP or any(info.get(k) != v for k,v in expected.items()):
        raise ValueError("应用包、平台或版本不匹配。")
    exe = app / updates.EXE
    if exe.resolve(strict=True) != exe or not os.access(exe, os.X_OK):
        raise ValueError("应用入口路径或执行权限异常。")
    arch = subprocess.check_output(["/usr/bin/lipo", "-archs", exe], text=True).strip()
    if arch != "arm64":
        raise ValueError("此发布包仅适用于 Apple Silicon arm64。")
    subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", app],
                   check=True, timeout=120)
    info = subprocess.run(["/usr/bin/codesign", "-dvv", app], check=True,
                          capture_output=True, text=True, timeout=30).stderr
    if "Signature=adhoc" in info:
        kind = "ad-hoc"
    elif "Authority=Developer ID Application:" in info:
        kind = "Developer ID Application"
    else:
        raise ValueError("签名类型无法识别。")
    pinned = False
    if updates.TEAM_ID or require_developer_id:
        # Use exactly the same designated requirement as an actual upgrade.
        updates._verify(app, updates.VERSION)
        pinned = True
    return {"signature": kind, "strict_deep_codesign": True, "architecture": arch,
            "updater_signature_accepted": pinned, "notarization": "not checked"}


def _resources(app: Path):
    resources = app / "Contents/Resources"
    prepare_models(resources / "models", check=True)
    ocr = resources / "ocrpacks"
    for name in ("languages.json", "manifest.json", "version.txt"):
        if digest(ocr / name) != digest(ROOT / "ocrpacks" / name):
            raise ValueError(f"识别包清单不匹配 {name}")
    subprocess.run([sys.executable, "-B", ROOT / "ocrpacks/verify_ocr.py",
                    "--data-dir", ocr / "tessdata", "--license-file", ocr / "LICENSE"],
                   check=True, stdout=subprocess.DEVNULL, timeout=120)
    for name in ("NOTICE.md", "第三方说明.md", "licenses/GPL3-LICENSE.txt",
                 "licenses/Whisper-LICENSE.txt", "licenses/Qt-LGPL3-LICENSE.txt"):
        if not (resources / name).is_file() or not (resources / name).stat().st_size:
            raise ValueError(f"缺少第三方说明 {name}")


def _archive(app: Path, target: Path) -> dict[str,str]:
    """Store framework links as links. zipfile never adds Finder xattrs."""
    contents = app / "Contents"
    if contents.is_symlink() or not contents.is_dir():
        raise ValueError("应用目录无效。")
    links = {}
    with ZipFile(target, "x", compression=ZIP_DEFLATED, compresslevel=1) as z:
        for path in [app, contents, *sorted(contents.rglob("*"))]:
            rel = path.relative_to(app.parent)
            if any(p in {".DS_Store", "__MACOSX"} or p.startswith("._") for p in rel.parts):
                continue
            mode = path.lstat().st_mode
            if stat.S_ISLNK(mode):
                dest = os.readlink(path)
                if os.path.isabs(dest) or not path.resolve(strict=True).is_relative_to(contents):
                    raise ValueError(f"应用内链接越界 {rel}")
                entry = ZipInfo(rel.as_posix())
                entry.create_system = 3
                entry.external_attr = (stat.S_IFLNK | 0o777) << 16
                z.writestr(entry, dest.encode("utf-8"))
                links[rel.as_posix()] = dest
            elif stat.S_ISDIR(mode) or stat.S_ISREG(mode):
                z.write(path, rel.as_posix())
            else:
                raise ValueError(f"不支持的文件类型 {rel}")
    return links


def _release_check(archive: Path, sha256: str):
    """Feed simulated stable/draft/other-platform releases to the real selector."""
    version = updates.VERSION
    tag = updates.TAG + version
    url = f"{updates.BASE}/download/{tag}/{archive.name}"
    item = {"state":"uploaded", "name":archive.name, "size":archive.stat().st_size,
            "browser_download_url":url, "digest":"sha256:" + sha256}
    candidate = {"draft":False, "prerelease":False, "tag_name":tag,
                 "html_url":f"{updates.BASE}/tag/{tag}", "assets":[item]}
    others = [dict(candidate, draft=True), dict(candidate, prerelease=True)]
    for prefix in ("v", "mac-pro-v"):
        wrong = prefix + version
        others.append(dict(candidate, tag_name=wrong, html_url=f"{updates.BASE}/tag/{wrong}",
                           assets=[dict(item,browser_download_url=url.replace(tag,wrong))]))
    selected = updates.choose_asset(others + [candidate], "0.0.0")
    if (not selected or selected["sha256"] != sha256 or selected["url"] != url
            or updates.choose_asset(others, "0.0.0") or updates.choose_asset(candidate, version)):
        raise ValueError("Mac 版更新渠道模拟测试失败。")


def package(app: Path, output: Path, require_developer_id=False):
    app = app.resolve(strict=True)
    output = output.parent.resolve(strict=True) / output.name
    if output.is_relative_to(ROOT) or output.is_relative_to(app):
        raise ValueError("输出目录必须位于源码仓库和应用包之外。")
    if os.path.lexists(output):
        raise FileExistsError("请指定新的输出目录，不覆盖已有发布包。")
    status = _identity(app, require_developer_id)
    check_bundle(app)
    name = f"LiveLens-{updates.VERSION}-Mac-Dot-arm64.zip"
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        stage = Path(folder) / "package"
        stage.mkdir()
        archive = stage / name
        print("生成独立 Mac 版 ZIP…", flush=True)
        links = _archive(app, archive)
        sha256 = digest(archive)
        _release_check(archive, sha256)
        print("通过更新器解压并验证签名、资源和链接…", flush=True)
        with tempfile.TemporaryDirectory() as work:
            temp = Path(work).resolve()
            restored = updates._unpack(archive, temp, Event())
            if any(os.readlink(temp / entry) != dest for entry,dest in links.items()):
                raise ValueError("解压后框架链接不一致。")
            if _identity(restored, require_developer_id) != status:
                raise ValueError("解压后签名发生变化。")
            _resources(restored)
        (stage / (name + ".sha256")).write_text(f"{sha256}  {name}\n", encoding="ascii")
        if digest(archive) != sha256:
            raise ValueError("解压验证期间 ZIP 已变化。")
        status.update(filename=name, sha256=sha256, bytes=archive.stat().st_size,
                      bundle=updates.BUNDLE, tag=updates.TAG+updates.VERSION,
                      unpacked=True, local_path_audit=True,
                      relative_links=len(links), ocr_languages=30,
                      verified_models=sorted(MODELS), simulated_release_selection=True)
        summary = json.dumps(status, ensure_ascii=False, indent=2)
        (stage / "verification.json").write_text(summary+"\n",encoding="utf-8")
        stage.rename(output)
    print(summary)
    if not status["updater_signature_accepted"]:
        print("未通过正式团队签名要求。只支持检查版本，不能一键安装更新。")
    print("NLLB 仅限非商业使用。未检查公证状态，未执行联网、安装或发布。")
    return status


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--require-developer-id", action="store_true")
    args = parser.parse_args()
    package(args.app, args.output, args.require_developer_id)
