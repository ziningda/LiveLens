#!/bin/bash
# Build the standalone macOS LiveLens.app (Apple Silicon).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"
PY="${PYTHON:-$ROOT/venv/bin/python}"
APP="$ROOT/dist/macos/LiveLens.app"
ZIP="$ROOT/dist/macos/LiveLens-macOS-arm64-Portable.zip"
DO_ZIP=0
DO_CHECK=0

for arg in "$@"; do
    case "$arg" in
        --zip) DO_ZIP=1 ;;
        --check) DO_CHECK=1 ;;
        -h|--help)
            echo "Usage: ./build_macos.sh [--check] [--zip]"
            echo "  --check  run the packaged synthetic self-check"
            echo "  --zip    also create a portable zip archive"
            exit 0
            ;;
        *) echo "Unknown option: $arg" >&2; exit 2 ;;
    esac
done

if [ ! -x "$PY" ]; then
    echo "Python environment not found at $PY. Create venv and install requirements-macos.txt." >&2
    exit 1
fi
if [ ! -f "$ROOT/src/macos/LiveLensAudio.swift" ]; then
    echo "Missing native audio helper source." >&2
    exit 1
fi
if [ "$(uname -s)" != "Darwin" ]; then
    echo "build_macos.sh must run on macOS." >&2
    exit 1
fi

echo "==> Compiling native system-audio bridge"
ARCH="$(uname -m)"
if [ "$ARCH" = "arm64" ]; then
    TARGET="arm64-apple-macos14.2"
else
    TARGET="x86_64-apple-macos14.2"
fi
xcrun swiftc -O -swift-version 5 -target "$TARGET" \
    -framework Foundation -framework AVFoundation -framework CoreAudio -framework AudioToolbox \
    src/macos/LiveLensAudio.swift -o src/LiveLensAudio
"$ROOT/src/LiveLensAudio" --probe

echo "==> Verifying offline models and OCR packs"
"$PY" prepare_assets.py --only models --check
"$PY" prepare_assets.py --only ocr --check

echo "==> Building LiveLens.app with PyInstaller"
rm -rf "$ROOT/build/mac" "$ROOT/dist/macos"
mkdir -p "$ROOT/build/mac" "$ROOT/dist/macos"
"$PY" -m PyInstaller --noconfirm --clean \
    --workpath "$ROOT/build/mac" --distpath "$ROOT/dist/macos" LiveLens-mac.spec

test -x "$ROOT/dist/macos/LiveLens.app/Contents/MacOS/LiveLens"
rm -rf "$ROOT/dist/macos/LiveLens"

echo "==> Adding models, OCR language data and notices to the bundle"
MACOS_DIR="$APP/Contents/MacOS"
RESOURCES_DIR="$APP/Contents/Resources"
rm -rf "$MACOS_DIR/models" "$MACOS_DIR/ocrpacks" "$RESOURCES_DIR/licenses"
cp -R "$ROOT/src/models" "$MACOS_DIR/models"
cp -R "$ROOT/ocrpacks" "$MACOS_DIR/ocrpacks"
cp -R "$ROOT/licenses" "$RESOURCES_DIR/licenses"
cp "$ROOT/译文对比.html" "$MACOS_DIR/译文对比.html"
for file in "使用说明.md" "使用说明-macOS.md" "第三方说明.md" "README.md" "CHANGELOG.md"; do
    if [ -f "$ROOT/$file" ]; then cp "$ROOT/$file" "$RESOURCES_DIR/$file"; fi
done

# The helper must remain executable after PyInstaller copies it as data.
chmod +x "$MACOS_DIR/_internal/LiveLensAudio" 2>/dev/null || \
    chmod +x "$APP/Contents/Frameworks/_internal/LiveLensAudio" 2>/dev/null || \
    find "$APP" -name LiveLensAudio -type f -exec chmod +x {} +

echo "==> Ad-hoc signing the app bundle"
codesign --force --deep --sign - "$APP"
codesign --verify --deep --strict "$APP"

if [ "$DO_CHECK" = "1" ] || [ "$DO_ZIP" = "1" ]; then
    mkdir -p "$ROOT/build/macos-validation"
    if [ ! -f "$ROOT/build/macos-validation/sample.wav" ]; then
        say -v Samantha -o "$ROOT/build/macos-validation/sample.wav" \
            --data-format=LEI16@16000 "Good evening. Welcome to the world news."
    fi
    echo "==> Running packaged synthetic self-check"
    QT_QPA_PLATFORM=offscreen "$APP/Contents/MacOS/LiveLens" --check \
        "$ROOT/build/macos-validation" >"$ROOT/build/macos-validation/packaged-check.log" 2>&1
    "$PY" - "$ROOT/build/macos-validation/report.json" <<'PY'
import json, sys
report = json.load(open(sys.argv[1], encoding="utf-8"))
assert report.get("ok") is True, report.get("exception")
print("packaged self-check ok:", report.get("speech"))
PY
fi

if [ "$DO_ZIP" = "1" ]; then
    echo "==> Creating portable archive"
    rm -f "$ZIP" "$ZIP.sha256"
    ditto -c -k --sequesterRsrc --keepParent "$APP" "$ZIP"
    shasum -a 256 "$ZIP" | tee "$ZIP.sha256"
fi

echo "Built $APP"
