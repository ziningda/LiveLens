"""Verify LiveLens language data against a pinned upstream tree, optionally downloading it."""
import argparse
import concurrent.futures
import hashlib
import json
from pathlib import Path
import time
import urllib.request

HERE = Path(__file__).resolve().parent
COMMIT = "87416418657359cb625c412a48b6e1d6d41c29bd"
REPO = "tesseract-ocr/tessdata_fast"


def check(data, entry):
    if len(data) != entry["bytes"]:
        raise ValueError(f"unexpected size {len(data)}")
    digest = hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()
    if digest != entry["git_blob"]:
        raise ValueError("upstream blob hash mismatch")
    sha = hashlib.sha256(data).hexdigest()
    if entry.get("sha256", sha) != sha:
        raise ValueError("SHA256 mismatch")
    return sha


def download(name, entry):
    for attempt, url in enumerate((
        f"https://raw.githubusercontent.com/{REPO}/{COMMIT}/{name}",
        f"https://raw.githubusercontent.com/{REPO}/main/{name}",
        f"https://api.github.com/repos/{REPO}/git/blobs/{entry['git_blob']}",
        f"https://raw.githubusercontent.com/{REPO}/{COMMIT}/{name}",
    )):
        try:
            headers = {"User-Agent": "LiveLens-OCR-data", "Accept": "application/vnd.github.raw+json"}
            with urllib.request.urlopen(urllib.request.Request(url,headers=headers),timeout=28) as response:
                data = response.read(entry["bytes"] + 1)
            check(data,entry)
            return data
        except (ValueError, OSError) as exc:
            print("RETRY", name, str(exc), flush=True)
            if attempt == 3:
                raise
            time.sleep(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download",action="store_true",help="fetch missing or corrupt files")
    parser.add_argument("--data-dir",type=Path,default=HERE / "tessdata")
    parser.add_argument("--license-file",type=Path,default=HERE / "LICENSE")
    args = parser.parse_args()
    path = HERE / "manifest.json"
    manifest = json.loads(path.read_text("utf-8"))
    mapping = json.loads((HERE / "languages.json").read_text("utf-8"))
    if manifest["commit"] != COMMIT or manifest["languages"] != mapping:
        raise ValueError("Unexpected language list or revision")
    names = ["LICENSE"] + [code+".traineddata" for code in mapping.values()]
    if len(set(names)) != 31 or set(names) != set(manifest["files"]):
        raise ValueError("Expected all 30 OCR packs and license")
    if args.download:
        args.data_dir.mkdir(parents=True,exist_ok=True)
        args.license_file.parent.mkdir(parents=True,exist_ok=True)

    def process(name):
        entry = manifest["files"][name]
        output = args.license_file if name=="LICENSE" else args.data_dir / name
        try:
            digest = check(output.read_bytes(),entry)
        except (FileNotFoundError,ValueError):
            if not args.download:
                raise
            data = download(name,entry)
            temp = output.with_suffix(output.suffix+".part")
            temp.write_bytes(data)
            digest = check(temp.read_bytes(),entry)
            temp.replace(output)
        print("OK",name,entry["bytes"],flush=True)
        entry["sha256"] = digest

    with concurrent.futures.ThreadPoolExecutor(max_workers=7) as executor:
        jobs = [executor.submit(process,name) for name in names]
        for future in jobs:
            future.result()
    if args.download:
        path.write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf-8")
    print("30 languages verified,",sum(manifest["files"][name]["bytes"] for name in names[1:]),"bytes")


if __name__ == "__main__":
    main()
