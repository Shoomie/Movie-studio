#!/usr/bin/env python3
"""Transcribe audio/video with faster-whisper for exact phrase & word timestamps."""
import argparse
import os
import subprocess
import tempfile
import wave
import numpy as np
from faster_whisper import WhisperModel


def main() -> None:
    ap = argparse.ArgumentParser(description="Extract exact phrase/word timestamps using faster-whisper.")
    ap.add_argument("media", help="Audio or video file path")
    ap.add_argument("-l", "--lang", default="ja", help="Language code (ja, es, en, sv)")
    ap.add_argument("-m", "--model", default="small", help="Whisper model size (default: small)")
    ap.add_argument("--words", action="store_true", help="Print word-level timestamps")
    args = ap.parse_args()

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
        tmp_wav = tf.name
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", args.media, "-vn", "-ac", "1", "-ar", "16000", "-acodec", "pcm_s16le", tmp_wav],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        with wave.open(tmp_wav, "rb") as w:
            raw = w.readframes(w.getnframes())
        audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    finally:
        if os.path.exists(tmp_wav):
            os.remove(tmp_wav)

    model = WhisperModel(args.model, device="cpu", compute_type="int8")
    segments, _ = model.transcribe(audio, language=args.lang, word_timestamps=True, vad_filter=False)
    for s in segments:
        print(f"{s.start:6.2f}s -> {s.end:6.2f}s | {s.text}")
        if args.words and s.words:
            print("   ", " | ".join(f"{w.start:.2f}-{w.end:.2f}:{w.word}" for w in s.words))


if __name__ == "__main__":
    main()
