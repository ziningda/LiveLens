"""Prepare LiveLens assets manually for a Windows x64 source checkout.

Run `python prepare_assets.py` to fetch missing or damaged files, or add
`--check` for an offline check. The app does not call this script.
The NLLB weights are CC BY-NC 4.0. Review the third-party notices before use.
"""
from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
import time
from http.client import HTTPException
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
OCR = ROOT / "ocrpacks"

WHISPER_TEXT = {
    "tokenizer.json": "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab",
    "vocabulary.txt": "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913",
}
# Hugging Face repository, immutable revision and SHA-256 for every runtime file.
MODELS = {
    "nllb": ("JustFrederik/nllb-200-distilled-600M-ct2-int8",
             "302d78f00e6fdb50a1064059df7c392b735e9d05", {
        "config.json": "0c2f6fa2057c7264d052fb4a62ba3476eeae70487acddfa8e779a53a00cbf44c",
        "model.bin": "ed1beaf75134de7505315a5223162f56acff397eff6b50638a500d3936fe707b",
        "sentencepiece.bpe.model": "14bb8dfb35c0ffdea7bc01e56cea38b9e3d5efcdcb9c251d6b40538e1aab555a",
        "shared_vocabulary.txt": "a132a83330f45514c2476eb81d1d69b3c41762264d16ce0a7ea982e5d6c728e5",
    }),
    "tiny": ("Systran/faster-whisper-tiny", "d90ca5fe260221311c53c58e660288d3deb8d356", {
        "config.json": "a73a28cdfe1c43ccc7202fa333d1f89c202477271407ae9a7f19afa52039cac8",
        "model.bin": "dcb76c6586fc06cbdac6dd21f14cfd129cc4cdd9dce19bf4ffa62e59cbe6e6d1",
        **WHISPER_TEXT,
    }),
    "base": ("Systran/faster-whisper-base", "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66", {
        "config.json": "56a6d8110d311f19c8f0471e562832c7527f146b567275bfca59fcf7c184da9a",
        "model.bin": "d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9",
        **WHISPER_TEXT,
    }),
    "small": ("Systran/faster-whisper-small", "536b0662742c02347bc0e980a01041f333bce120", {
        "config.json": "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828",
        "model.bin": "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671",
        **WHISPER_TEXT,
    }),
}

WHEEL = "espeakng_loader-0.2.4-py3-none-win_amd64.whl"
WHEEL_HASH = "41f1e08ac9deda2efd1ea9de0b81dab9f5ae3c4b24284f76533d0a7b1dd7abd7"
VOICE_TREE_HASH = "d78ff2c5cef1cb0d7901ebc79141818e76fc5cc2e4e5d93a7c66409ebc763918"


def digest(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def fetch(url: str, dest: Path, expected: str) -> None:
    """Replace a file only after the complete download matches the pinned hash."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        incoming = Path(tmp) / dest.name
        for attempt in range(3):
            try:
                with urlopen(url, timeout=120) as response, incoming.open("wb") as output:
                    shutil.copyfileobj(response, output, 1024 * 1024)
                if digest(incoming) != expected:
                    raise ValueError(f"SHA-256 mismatch for {dest}")
                incoming.replace(dest)
                return
            except (HTTPException, OSError):
                if attempt == 2:
                    raise
                time.sleep(2 ** attempt)


def prepare_models(root: Path, check: bool) -> None:
    for group, (repo, rev, hashes) in MODELS.items():
        for name, expected in hashes.items():
            dest = root / group / name
            if dest.is_file() and digest(dest) == expected:
                continue
            if check:
                raise ValueError(f"Missing or damaged model file: {dest}")
            print(f"Downloading {group}/{name}", flush=True)
            fetch(f"https://huggingface.co/{repo}/resolve/{rev}/{name}", dest, expected)
        print(f"Verified {group}")


def voice_ok(root: Path) -> bool:
    """Hash the DLL and every data file in case-sensitive relative path order."""
    dll = root / "espeak-ng.dll"
    if not dll.is_file():
        return False
    files = [dll] + [p for p in (root / "espeak-ng-data").rglob("*") if p.is_file()]
    combined = hashlib.sha256()
    for name in sorted(p.relative_to(root).as_posix() for p in files):
        combined.update(name.encode("utf-8") + b"\0" + bytes.fromhex(digest(root / name)))
    return combined.hexdigest() == VOICE_TREE_HASH


def extract_voice(wheel: Path, dest: Path) -> None:
    if digest(wheel) != WHEEL_HASH:
        raise ValueError(f"SHA-256 mismatch for {WHEEL}")
    with ZipFile(wheel) as z:
        for member in z.infolist():
            name = member.filename.removeprefix("espeakng_loader/")
            if member.is_dir() or not (name == "espeak-ng.dll" or name.startswith("espeak-ng-data/")):
                continue
            target = dest / name
            if not target.resolve().is_relative_to(dest.resolve()):
                raise ValueError("eSpeak NG destination outside the source directory")
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(member) as source, target.open("wb") as output:
                shutil.copyfileobj(source, output)


def prepare_voice(root: Path, check: bool) -> None:
    if not voice_ok(root):
        if check:
            raise ValueError(f"Missing or damaged eSpeak NG files in {root}")
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([
                sys.executable, "-m", "pip", "download", "--only-binary=:all:",
                "--platform", "win_amd64", "--no-deps", "--dest", tmp,
                "espeakng-loader==0.2.4",
            ], check=True)
            extract_voice(Path(tmp) / WHEEL, root)
        if not voice_ok(root):
            raise ValueError(f"Unexpected eSpeak NG files in {root}. Check for stale data.")
    print("Verified eSpeak NG")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="check local files without downloading")
    parser.add_argument("--only", choices=("models", "voice", "ocr"), help="prepare a single group")
    parser.add_argument("--data-dir", type=Path, default=OCR / "tessdata", help="OCR language directory")
    args = parser.parse_args()
    if args.only in (None, "models"):
        prepare_models(SRC / "models", args.check)
    if args.only in (None, "voice"):
        prepare_voice(SRC, args.check)
    if args.only in (None, "ocr"):
        cmd = [sys.executable, str(OCR / "verify_ocr.py"), "--data-dir", str(args.data_dir)]
        if not args.check:
            cmd.append("--download")
        subprocess.run(cmd, check=True)


if __name__ == "__main__":
    main()
