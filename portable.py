"""Pack an isolated LiveLens build. Refuse mutable or personal data in the staging directory."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED
import argparse
import hashlib
import json
import subprocess
import sys
import prepare_assets

def pack(app,out):
    report=app/"ocrpacks"
    prepare_assets.prepare_models(app/"models",True)
    if not prepare_assets.voice_ok(app/"_internal"):
        raise ValueError("Offline speech library verification failed")
    subprocess.run([sys.executable,str(prepare_assets.OCR/"verify_ocr.py"),
                    "--data-dir",str(report/"tessdata"),"--license-file",str(report/"LICENSE")],check=True)
    assert all((app/item).is_file() for item in ("LiveLens.exe","_internal/VoiceBridge.exe","_internal/espeak-ng.dll","ocrpacks/languages.json",
                    "译文对比.html","licenses/OpenCC/LICENSE","_internal/opencc/clib/share/opencc/s2tw.json",
                    "_internal/opencc/clib/share/opencc/t2s.json"))
    out.mkdir(exist_ok=True,parents=True)
    archive=out/"LiveLens-1.1.0-Windows-x64-Portable.zip"
    paths=sorted(app.rglob("*"))
    with ZipFile(archive.with_suffix(".partial"),"w",compression=ZIP_DEFLATED,compresslevel=1) as z:
        for p in paths:
            if p.is_symlink():
                raise ValueError(p)
            if not p.is_file():continue
            rel=p.relative_to(app)
            if (p.suffix.lower() in {".wav",".ini",".log",".env",".pyc",".pdb",".key",".pem",".db",".bak"}
                or any(part in (".git","__pycache__",".ssh",".codex") for part in rel.parts)
                or rel.parts[0] not in ("LiveLens.exe","_internal","models","ocrpacks","licenses","docs","NOTICE.md",
                    "界面示例.png","使用说明.md","第三方说明.md","翻译效果.png","悬浮控制条.png","先读我.txt","译文对比.html")):
                raise ValueError(f"Unreviewed file: {p}")
            z.write(p,"LiveLens/"+rel.as_posix(),compress_type=ZIP_STORED if p.suffix==".bin" else ZIP_DEFLATED)
    with ZipFile(archive.with_suffix(".partial")) as z:
        assert len(z.namelist()) == len(set(x.casefold() for x in z.namelist()))
        assert sum(x.endswith(".traineddata") for x in z.namelist())==30
        assert sum(x.endswith("/model.bin") for x in z.namelist())==4
        assert z.testzip() is None
        print("All entries verified",len(z.namelist()),flush=True)
    archive.with_suffix(".partial").replace(archive)
    assert archive.stat().st_size<2**31
    with archive.open("rb") as f:
        checksum=hashlib.file_digest(f,"sha256").hexdigest()
    archive.with_suffix(".zip.sha256").write_text(f"{checksum}  {archive.name}\n",encoding="ascii")
    print(archive.name,archive.stat().st_size,checksum)
    ocr=out/("LiveLens-OCR-"+(report/"version.txt").read_text("utf8").strip()+".zip")
    with ZipFile(ocr,"w",compression=ZIP_DEFLATED,compresslevel=3) as z:
        for p in paths:
            if p.is_file() and p.is_relative_to(report):
                z.write(p,p.relative_to(app).as_posix())
    with ZipFile(ocr) as z:
        assert z.testzip() is None
        assert sum(x.endswith(".traineddata") for x in z.namelist())==30
    with ocr.open("rb") as f:
        checksum=hashlib.file_digest(f,"sha256").hexdigest()
    ocr.with_suffix(".zip.sha256").write_text(f"{checksum}  {ocr.name}\n",encoding="ascii")
    print(ocr.name,ocr.stat().st_size,checksum)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--app",type=Path,default=Path("dist/LiveLens"))
    parser.add_argument("--out",type=Path,default=Path("dist"))
    args=parser.parse_args()
    pack(args.app,args.out)

