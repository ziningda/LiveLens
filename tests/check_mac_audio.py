"""Exercise the real macOS process-tap bridge, Whisper and translation.

Plays a local synthetic speech WAV through the system default output. The
bridge must not capture its own AVSpeechSynthesizer read-aloud.
"""

from __future__ import annotations

import json
import os
import select
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import live_audio
from engines import Speech, Translator


def main():
    if sys.platform != "darwin":
        print("SKIP: macOS only")
        return
    wav = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "sample.wav"
    helper = ROOT / "src" / "LiveLensAudio"
    if not wav.is_file():
        raise SystemExit(f"Missing speech fixture {wav}; generate it with macOS say first.")
    if not helper.is_file():
        raise SystemExit("Build src/LiveLensAudio first (./build_macos.sh --help).")

    process = subprocess.Popen(
        [str(helper), "en"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        bufsize=0,
    )
    fd = process.stdout.fileno()
    pending = bytearray()

    def read_available(timeout):
        ready, _, _ = select.select([fd], [], [], timeout)
        if not ready:
            return None
        data = os.read(fd, 65536)
        if not data:
            raise RuntimeError(f"Audio bridge ended; stderr={process.stderr.read()!r}")
        return data

    header_bytes = bytearray()
    while b"\n" not in header_bytes:
        header_bytes.extend(read_available(5.0))
    header_line, _, remainder = header_bytes.partition(b"\n")
    pending.extend(remainder)
    header = json.loads(header_line)
    assert header["format"] == "f32le" and header["rate"] > 0 and header["channels"] > 0, header
    assert header.get("voice"), "English system speech voice must be available for this check."
    rate, channels = header["rate"], header["channels"]
    chunk_bytes = int(round(rate * 0.02)) * channels * 4

    def read_chunk_until(deadline, result):
        """Collect any tap frames arriving before deadline without blocking."""
        got = False
        while time.monotonic() < deadline:
            ready, _, _ = select.select([fd], [], [], min(0.1, max(0.0, deadline - time.monotonic())))
            if not ready:
                continue
            data = os.read(fd, 65536)
            if not data:
                raise RuntimeError(f"Audio bridge ended; stderr={process.stderr.read()!r}")
            pending.extend(data)
            while len(pending) >= chunk_bytes:
                packet = bytes(pending[:chunk_bytes])
                del pending[:chunk_bytes]
                mono = live_audio.mono(packet, channels)
                result.append((mono, float(np.sqrt(np.mean(mono * mono)))))
                got = True
        return got

    try:
        # Establish whether the desktop is quiet. On a quiet machine, a process
        # tap delivers no callbacks at all until audio plays, so absence of
        # frames during read-aloud is direct evidence that it is excluded.
        ambient = []
        read_chunk_until(time.monotonic() + 0.45, ambient)
        ambient_peak = max((level for _, level in ambient), default=0.0)
        print(f"Ambient captured peak RMS {ambient_peak:.6f}")
        process.stdin.write(b"Good evening. Welcome to the world news.\n")
        process.stdin.flush()
        tts = []
        read_chunk_until(time.monotonic() + 2.55, tts)
        tts_peak = max([ambient_peak] + [level for _, level in tts])
        if ambient_peak < 0.001:
            assert tts_peak < 0.005, f"Read-aloud echoed back into the tap: peak={tts_peak}"
            print(f"TTS excluded on quiet desktop: captured peak RMS {tts_peak:.6f}")
        else:
            print("SKIP strict TTS echo level: unrelated desktop playback was active.")

        phrases = []
        detector = live_audio.Phrases(rate, lambda samples, start, end: phrases.append(samples), 3.6)
        player = subprocess.Popen(["/usr/bin/afplay", str(wav)])
        try:
            captured = []
            deadline = time.monotonic() + 6.0
            while time.monotonic() < deadline:
                ready, _, _ = select.select([fd], [], [], 0.1)
                if not ready:
                    continue
                data = os.read(fd, 65536)
                if not data:
                    raise RuntimeError(f"Audio bridge ended; stderr={process.stderr.read()!r}")
                pending.extend(data)
                while len(pending) >= chunk_bytes:
                    packet = bytes(pending[:chunk_bytes])
                    del pending[:chunk_bytes]
                    mono = live_audio.mono(packet, channels)
                    detector.feed(mono, time.monotonic())
                    captured.append(mono)
            detector.finish()
            if not captured:
                raise AssertionError("The process tap did not capture system playback.")
        finally:
            player.wait(timeout=10)
        assert phrases, "The process tap did not capture system playback."
        combined = np.concatenate(phrases)
        print(f"Captured {len(phrases)} phrase(s), {len(combined) / 16000:.2f}s, "
              f"peak RMS {float(np.sqrt(np.mean(combined ** 2))):.4f}")
        recognizer = Speech("base")
        transcript = " ".join(
            text for p in phrases for text, _ in [recognizer.transcribe(p, "en")] if text
        ).strip()
        assert any(word in transcript.lower() for word in ("news", "evening", "welcome")), transcript
        translated = Translator().translate([transcript], "en", "zh")[0]
        assert any("\u4e00" <= ch <= "\u9fff" for ch in translated), translated
        print("Transcript:", transcript)
        print("Translation:", translated)
        print("macOS audio tap + TTS exclusion + ASR + NLLB: PASS")
    finally:
        process.stdin.close()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.terminate()
            process.wait(timeout=3)


if __name__ == "__main__":
    main()
