"""Reusable psychoacoustic DSP helpers for anime short-film audio mastering.

Avoids metallic/train-station PA artifacts by using smooth pink-noise stereo
convolution impulse responses, warm low-mid preservation, and smooth sidechain ducking.
"""
import os
import subprocess
import wave
import numpy as np
from scipy.signal import butter, sosfiltfilt, fftconvolve

SR = 44100


def read_wav_stereo(path: str, target_sr: int = SR) -> tuple[np.ndarray, np.ndarray]:
    tmp = path + ".tmp44k.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-i", path, "-ar", str(target_sr), "-ac", "2", "-acodec", "pcm_s16le", tmp],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    with wave.open(tmp, "rb") as w:
        raw = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float64) / 32768.0
    os.remove(tmp)
    return raw[0::2], raw[1::2]


def write_wav_stereo(path: str, L: np.ndarray, R: np.ndarray, sr: int = SR) -> None:
    n = min(len(L), len(R))
    inter = np.empty(2 * n, dtype=np.int16)
    inter[0::2] = np.clip(L[:n] * 32767.0, -32767, 32767).astype(np.int16)
    inter[1::2] = np.clip(R[:n] * 32767.0, -32767, 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(inter.tobytes())


def make_convolution_ir(rt60_s: float = 2.4, cutoff_hz: float = 1700.0, sr: int = SR, seed: int = 42) -> tuple[np.ndarray, np.ndarray]:
    """Generate a smooth, non-metallic stereo diffuse reverb impulse response."""
    rng = np.random.default_rng(seed)
    ir_len = int(sr * rt60_s)
    t_ir = np.arange(ir_len) / sr
    env = np.exp(-6.9 * t_ir / rt60_s) * np.minimum(t_ir / 0.045, 1.0)
    ir_l = rng.standard_normal(ir_len) * env
    ir_r = rng.standard_normal(ir_len) * env
    sos = butter(3, cutoff_hz / (sr / 2), btype="low", output="sos")
    ir_l = sosfiltfilt(sos, ir_l)
    ir_r = sosfiltfilt(sos, ir_r)
    norm = np.sqrt(np.mean(ir_l**2) + np.mean(ir_r**2)) * np.sqrt(ir_len) + 1e-12
    return ir_l / norm, ir_r / norm


def bandpass(x: np.ndarray, lo: float, hi: float, order: int = 2, sr: int = SR) -> np.ndarray:
    sos = butter(order, [lo / (sr / 2), hi / (sr / 2)], btype="band", output="sos")
    return sosfiltfilt(sos, x)


def rms_norm(L: np.ndarray, R: np.ndarray, target_rms: float = 0.14) -> tuple[np.ndarray, np.ndarray]:
    cur = np.sqrt(0.5 * (np.mean(L**2) + np.mean(R**2)) + 1e-12)
    g = min(target_rms / cur, 3.0)
    return L * g, R * g


def apply_memory_echo(mono: np.ndarray, ir_L: np.ndarray, ir_R: np.ndarray, target_rms: float = 0.072, sr: int = SR) -> tuple[np.ndarray, np.ndarray]:
    """Warm psychological memory echo: keeps low-mid body + lush stereo dream tail (zero PA slapback)."""
    m = bandpass(mono, 140.0, 1950.0, order=2, sr=sr)
    fade_n = min(int(sr * 0.12), len(m) // 4)
    m[:fade_n] *= np.linspace(0, 1, fade_n)
    m[-fade_n:] *= np.linspace(1, 0, fade_n)
    wL = fftconvolve(m, ir_L, mode="full")
    wR = fftconvolve(m, ir_R, mode="full")
    pad = np.pad(m, (0, len(wL) - len(m)))
    return rms_norm(pad * 0.42 + wL * 0.95, pad * 0.42 + wR * 0.95, target_rms=target_rms)


def apply_phone_earpiece(mono: np.ndarray, ear: str = "right", target_rms: float = 0.095, sr: int = SR) -> tuple[np.ndarray, np.ndarray]:
    """Dry, realistic smartphone receiver EQ with subtle warmth and zero reverb."""
    p = bandpass(mono, 340.0, 3300.0, order=3, sr=sr)
    p = np.tanh(p * 1.45) / 1.45
    if ear == "right":
        return rms_norm(p * 0.88, p * 1.00, target_rms=target_rms)
    if ear == "left":
        return rms_norm(p * 1.00, p * 0.88, target_rms=target_rms)
    return rms_norm(p, p, target_rms=target_rms)


def sidechain_duck(voice_env: np.ndarray, depth: float = 0.45, smooth_s: float = 0.35, sr: int = SR) -> np.ndarray:
    """Return a smooth gain curve (1.0 - depth .. 1.0) that ducks music under speech."""
    win = max(1, int(sr * smooth_s))
    smooth = np.convolve(voice_env, np.ones(win) / win, mode="same")
    return 1.0 - depth * np.clip(smooth / 0.12, 0.0, 1.0)
