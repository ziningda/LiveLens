"""Windows portable upgrades. Keep the running installation intact until handoff."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

import updates
import update_files
import update_download

_JOB = re.compile(r"\.LiveLens-update-[a-f0-9]{32}")
_PROGRAM = "LiveLens.exe"


def _sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def _version(path):
    lib = ctypes.WinDLL("version",use_last_error=True)
    lib.GetFileVersionInfoSizeW.argtypes = (wintypes.LPCWSTR,ctypes.c_void_p)
    n = lib.GetFileVersionInfoSizeW(str(path),None)
    if not n or n>2**20:
        raise ValueError("无法读取更新程序的版本。")
    buf = ctypes.create_string_buffer(n)
    addr, length = ctypes.c_void_p(),wintypes.UINT()
    if not lib.GetFileVersionInfoW(str(path),0,n,buf) or not lib.VerQueryValueW(
            buf,"\\",ctypes.byref(addr),ctypes.byref(length)) or length.value<16:
        raise ValueError("更新程序没有有效版本信息。")
    info=ctypes.cast(addr,ctypes.POINTER(wintypes.DWORD))
    if info[0]!=0xFEEF04BD or info[3]&65535:
        raise ValueError("更新文件版本无效。")
    return f"{info[2]>>16}.{info[2]&65535}.{info[3]>>16}"


def _start(exe,*args):
    env=os.environ.copy()
    # A copied one-folder PyInstaller build must use its own DLLs and plugins.
    for key in ("QT_PLUGIN_PATH","QT_QPA_PLATFORM_PLUGIN_PATH","QML2_IMPORT_PATH",
                "_MEIPASS2","_PYI_APPLICATION_HOME_DIR"):
        env.pop(key,None)
    env["PYINSTALLER_RESET_ENVIRONMENT"]="1"
    return subprocess.Popen([str(exe),*args],cwd=exe.parent,env=env,close_fds=True)


def _job_valid(job, app):
    return (bool(_JOB.fullmatch(job.name)) and job.parent==app.parent and
            app!=job and not job.is_symlink() and not job.is_junction() and
            job.resolve()==job and app.resolve()==app)


def _discard(job, app):
    if not _job_valid(job,app):
        return
    try:
        shutil.rmtree(job)
    except OSError:
        pass


def _copy_runner(app,job,stop):
    # The helper must not lock any DLLs that it may need to replace.
    runner=job/"runner"
    runner.mkdir()
    def copy(source,dest):
        if stop.is_set():
            raise InterruptedError
        shutil.copyfile(source,dest)
        return dest
    copy(app/_PROGRAM,runner/_PROGRAM)
    shutil.copytree(app/"_internal",runner/"_internal",copy_function=copy)
    return runner/_PROGRAM


def _wait_file(child, marker, seconds, stop=None):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        if child.poll() is not None:
            raise RuntimeError("升级进程未能启动。")
        if stop is not None and stop.is_set():
            raise InterruptedError
        if marker.is_file():
            return
        time.sleep(.08)
    raise TimeoutError("等待升级程序响应超时。")


def _stop_child(child):
    if child and child.poll() is None:
        child.terminate()
        child.wait(timeout=10)


def prepare(asset,progress,stop):
    """Download and verify in private staging. Never touch a live executable."""
    if sys.platform!="win32" or not getattr(sys,"frozen",False):
        raise RuntimeError("一键升级仅供 Windows 免安装版使用。")
    app=Path(sys.executable).resolve().parent
    if not (app/_PROGRAM).is_file() or _version(app/_PROGRAM)!=updates.VERSION:
        raise RuntimeError("请保留原始的 LiveLens.exe 文件名。")
    if updates.version_tuple(asset["version"])<=updates.version_tuple(updates.VERSION):
        raise ValueError("仅可升级至更新的正式版。")
    if asset["patch"] and asset["name"]!=f'LiveLens-Update-{updates.VERSION}-to-{asset["version"]}-Windows.zip':
        raise ValueError("更新包不适用于当前版本。")
    job=app.parent/(".LiveLens-update-"+os.urandom(16).hex())
    if not _job_valid(job,app):
        raise RuntimeError("无法确定更新临时目录。")
    job.mkdir()
    child=None
    try:
        free=shutil.disk_usage(job).free
        if free < asset["size"]+(650 if asset["patch"] else 2600)*1024**2:
            raise RuntimeError("磁盘空间不足，请腾出空间后重试。")
        archive=job/"release.zip"
        def received(n,total):
            progress("正在下载更新",int(70*n/total))
        update_download.download(asset,archive,received,stop)
        if stop.is_set():
            raise InterruptedError
        progress("已校验下载，正在检查文件",73)
        update_files.unpack(archive,job/"stage",asset["patch"])
        if _version(job/"stage"/_PROGRAM)!=asset["version"]:
            raise ValueError("下载内容与发布版本不一致。")
        if stop.is_set():
            raise InterruptedError
        progress("正在准备安全重启",87)
        runner=_copy_runner(app,job,stop)
        child=_start(runner,"--apply-update",asset["version"],str(os.getpid()))
        _wait_file(child,job/"armed",35,stop)
        return job,child
    except BaseException:
        _stop_child(child)
        _discard(job,app)
        raise


def cancel(prepared):
    job,child=prepared
    _stop_child(child)
    _discard(job,Path(sys.executable).resolve().parent)


def commit(prepared):
    job,child=prepared
    if child.poll() is not None or not (job/"armed").is_file():
        raise RuntimeError("升级进程已退出，请重试。")
    (job/"confirmed").touch(exist_ok=False)


def _parent(pid):
    """Derive the only allowed installation path from the actual running parent."""
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    kernel.OpenProcess.restype=wintypes.HANDLE
    kernel.CloseHandle.argtypes=[wintypes.HANDLE]
    kernel.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD]
    kernel.QueryFullProcessImageNameW.argtypes=[wintypes.HANDLE,wintypes.DWORD,
        wintypes.LPWSTR,ctypes.POINTER(wintypes.DWORD)]
    if pid!=os.getppid():
        raise RuntimeError("升级请求已失效。")
    handle=kernel.OpenProcess(0x100000|0x1000,False,pid)
    if not handle:
        raise RuntimeError("无法等待正在运行的映译退出。")
    name=ctypes.create_unicode_buffer(32768)
    n=wintypes.DWORD(len(name))
    if not kernel.QueryFullProcessImageNameW(handle,0,name,ctypes.byref(n)):
        kernel.CloseHandle(handle)
        raise RuntimeError("无法确认原程序位置。")
    return kernel,handle,Path(name.value).resolve()


def _restart(app,job,version):
    child=_start(app/_PROGRAM,"--updated",job.name,version)
    try:
        _wait_file(child,job/"started",45)
    except BaseException:
        _stop_child(child)
        raise


def _message(text):
    ctypes.windll.user32.MessageBoxW(None,str(text),"映译 · 软件更新",0x10)


def worker(version,pid):
    runner=Path(sys.executable).resolve()
    job=runner.parent.parent
    if not getattr(sys,"frozen",False) or runner.parent.name!="runner" or not _JOB.fullmatch(job.name):
        return 2
    kernel,handle,old=_parent(int(pid))
    app=old.parent
    try:
        if (not _job_valid(job,app) or old.name.lower()!=_PROGRAM.lower() or
                _sha(old)!=_sha(runner) or _version(job/"stage"/_PROGRAM)!=version or
                updates.version_tuple(version)<=updates.version_tuple(updates.VERSION)):
            return 2
        (job/"armed").touch(exist_ok=False)
        if kernel.WaitForSingleObject(handle,60000)!=0 or not (job/"confirmed").is_file():
            return 3
    finally:
        kernel.CloseHandle(handle)
    try:
        update_files.apply(job/"stage",app,job/"backup",lambda:_restart(app,job,version))
    except update_files.RollbackError:
        _message(f"升级未完成，部分文件未恢复。请保留备份并下载完整包。\n{job/'backup'}")
        return 4
    except Exception:
        _message("升级没有完成，已保留或恢复旧版。请关闭其他映译窗口后重试。")
        _start(old,"--restored",job.name,updates.VERSION)
        return 5
    return 0


def acknowledge(flag,job_name,version):
    """Called from the first event-loop turn of the restarted application."""
    if (not getattr(sys,"frozen",False) or flag not in ("--updated","--restored")
            or not _JOB.fullmatch(job_name) or version!=updates.VERSION):
        return None
    app=Path(sys.executable).resolve().parent
    job=app.parent/job_name
    if not _job_valid(job,app) or not (job/"confirmed").is_file() or not (job/"armed").is_file():
        return None
    # Only acknowledge an actual updater that launched this exact program.
    try:
        kernel,handle,runner=_parent(os.getppid())
    except (OSError,RuntimeError):
        return None
    try:
        if runner!=job/"runner"/_PROGRAM:
            return None
        if flag=="--updated":
            (job/"started").touch(exist_ok=False)
    except OSError:
        return None
    finally:
        kernel.CloseHandle(handle)
    return lambda:_discard(job,app)
