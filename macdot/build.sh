#!/bin/bash
# Build only an isolated product, never install or replace another LiveLens.
set -euo pipefail
cd "$(dirname "$0")/.."
# Building in a cloud-backed Documents directory adds Finder metadata to
# nested frameworks during signing. Keep the signed staging area local.
export LIVELENS_BUILD="${BUILD_ROOT:-$(mktemp -d "${TMPDIR:-/tmp}/livelens-macdot.XXXXXXXX")}"
mkdir -p "$LIVELENS_BUILD"
export LIVELENS_BUILD="$(cd "$LIVELENS_BUILD" && pwd)"
export PYINSTALLER_CONFIG_DIR="$LIVELENS_BUILD/pyinstaller-cache"
export PYTHONDONTWRITEBYTECODE=1
python_bin="${PYTHON:-python3}"
"$python_bin" -c "import platform,sys; assert platform.machine()=='arm64' and sys.version_info[:2]==(3,12)"
"$python_bin" prepare_assets.py --only models --check
"$python_bin" prepare_assets.py --only ocr --check
swiftc -O -swift-version 5 -target arm64-apple-macos14.0 -module-cache-path "$LIVELENS_BUILD/swift-cache" \
  -emit-library -module-name LiveLensCapture -Xlinker -install_name -Xlinker @rpath/libCapture.dylib \
  macdot/native/Capture.swift -o "$LIVELENS_BUILD/libCapture.dylib"
QT_QPA_PLATFORM=offscreen "$python_bin" - <<'PY'
from pathlib import Path
import os
from src.sample import mark
import struct
from PySide6.QtCore import QBuffer,QIODevice
chunks=[]
for key,size in [(b'icp4',16),(b'icp5',32),(b'icp6',64),(b'ic07',128),(b'ic08',256),(b'ic09',512),(b'ic10',1024),(b'ic11',32),(b'ic12',64),(b'ic13',256),(b'ic14',512)]:
    buf=QBuffer()
    buf.open(QIODevice.WriteOnly)
    assert mark(size).save(buf, "PNG")
    data=bytes(buf.data())
    chunks.append(key + struct.pack(">I",8+len(data)) + data)
blob=b"".join(chunks)
(Path(os.environ["LIVELENS_BUILD"])/"LiveLens.icns").write_bytes(b"icns"+struct.pack(">I",8+len(blob))+blob)
PY
"$python_bin" -m PyInstaller --noconfirm --distpath "$LIVELENS_BUILD/dist" --workpath "$LIVELENS_BUILD/pyi" macdot/LiveLensMac.spec
app="$LIVELENS_BUILD/dist/LiveLens.app"
codesign --verify --deep --strict --verbose=2 "$app"
echo "$app"
