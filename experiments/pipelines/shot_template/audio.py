"""Exact-duration stereo audio stub (build/audio.wav) matching shot_script.py."""
from pathlib import Path
import wave
import numpy as np

SR, DUR = 48000, 10.0
N_SAMPLES = int(round(DUR * SR))

rng = np.random.default_rng(7)
noise = rng.standard_normal((N_SAMPLES, 2)).astype(np.float32) * 0.02
# Soft 0.2s fade-in/out to prevent clicks
fade = np.minimum(np.arange(N_SAMPLES) / (0.2 * SR), 1.0)
fade = np.minimum(fade, np.arange(N_SAMPLES - 1, -1, -1) / (0.2 * SR)).astype(np.float32)
stereo = np.clip(noise * fade[:, None], -0.89, 0.89)
pcm = (stereo * 32767.0).astype("<i2")

out = Path("build/audio.wav")
out.parent.mkdir(parents=True, exist_ok=True)
with wave.open(str(out), "wb") as wf:
    wf.setnchannels(2)
    wf.setsampwidth(2)
    wf.setframerate(SR)
    wf.writeframes(pcm.tobytes())
