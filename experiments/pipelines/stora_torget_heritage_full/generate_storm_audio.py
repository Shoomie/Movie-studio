#!/usr/bin/env python3
"""Synthesize synchronized stereo thunderstorm audio (48 kHz 16-bit PCM WAV).

Pure NumPy + Python stdlib (no scipy required).

Upgrades in v4:
  - Defaults to 15.0 s stereo 48 kHz 16-bit WAV -> out/storm_audio_15s.wav.
  - Automatically loads strike schedule (type, frame, time_s, delay_s, pan,
    strength) from out/storm_metadata.json (with built-in v4 fallback).
  - Optionally loads out/warp_flags/gust_envelope.json to modulate storm wind
    gusts in sync with the Warp-simulated rooftop flags.
  - Three distinct physically-inspired thunder models:
      * close_overhead: crisp 2-9 kHz electric whip-crack snap + immediate sharp
        crack + massive 28-90 Hz sub-bass boom + tight facade slapback.
      * mid_distance: multi-tap delayed & progressively low-pass-filtered
        reflections bouncing L/R between Stenstan stone facades.
      * distant_sheet: deep slow-swelling 30-140 Hz rumbles panning smoothly
        across the stereo field.
  - Rich layered rain bed: heavy downpour rush, wet granite cobble roar, fine
    drizzle sizzle, stochastic cobble patter, subtle gutter/awning drip ticks,
    and gusting storm wind.
  - Strictly normalized to peak <= -1.0 dBFS with smooth boundary fades.

Usage:
  python3 generate_storm_audio.py
  python3 generate_storm_audio.py --metadata out/storm_metadata.json --out out/storm_audio_15s.wav
"""

from __future__ import annotations

import argparse
import json
import math
import wave
from pathlib import Path
from typing import Any

import numpy as np


# Built-in fallback matching builders/storm_atmosphere.py v4 (15.0 s / 450 frames @ 30 fps)
DEFAULT_V4_STRIKES: list[dict[str, Any]] = [
    {
        "name": "Storm_Bolt_01_Hirschska",
        "type": "mid_distance",
        "frame": 52,
        "time_s": 1.7,
        "strength": 0.76,
        "delay_s": 0.52,
        "pan": -0.52,
    },
    {
        "name": "Storm_Sheet_02_EastCloud",
        "type": "distant_sheet",
        "frame": 142,
        "time_s": 4.7,
        "strength": 0.52,
        "delay_s": 1.12,
        "pan": 0.58,
    },
    {
        "name": "Storm_Bolt_03_Stadshuset_Hero",
        "type": "close_overhead",
        "frame": 228,
        "time_s": 7.5667,
        "strength": 1.0,
        "delay_s": 0.14,
        "pan": -0.16,
    },
    {
        "name": "Storm_Bolt_04_Holmstromska",
        "type": "mid_distance",
        "frame": 326,
        "time_s": 10.8333,
        "strength": 0.82,
        "delay_s": 0.64,
        "pan": 0.22,
    },
    {
        "name": "Storm_Sheet_05_SouthWest",
        "type": "distant_sheet",
        "frame": 398,
        "time_s": 13.2333,
        "strength": 0.46,
        "delay_s": 0.92,
        "pan": -0.64,
    },
]


def _fft_band_shape(
    rng: np.random.Generator,
    n: int,
    sr: int,
    low_hz: float,
    high_hz: float,
    slope: float = -0.5,
    low_order: float = 2.0,
    high_order: float = 2.5,
) -> np.ndarray:
    """Generate real-valued noise shaped smoothly in the frequency domain."""
    white = rng.standard_normal(n)
    spec = np.fft.rfft(white)
    freqs = np.fft.rfftfreq(n, d=1.0 / sr)
    f_safe = np.maximum(freqs, 1.0)

    gain = np.power(f_safe, slope)
    if low_hz > 0.0:
        gain *= 1.0 / np.sqrt(1.0 + np.power(low_hz / f_safe, 2.0 * low_order))
    if high_hz > 0.0:
        gain *= 1.0 / np.sqrt(1.0 + np.power(f_safe / high_hz, 2.0 * high_order))
    gain[0] = 0.0

    sig = np.fft.irfft(spec * gain, n=n)
    std = float(np.std(sig))
    if std > 1e-9:
        sig /= std
    return sig


def _fft_lowpass(sig: np.ndarray, sr: int, cutoff_hz: float, order: float = 2.0) -> np.ndarray:
    """Apply smooth Butterworth-like FFT low-pass filter to a 1D signal."""
    n = sig.shape[0]
    if n < 8:
        return sig.copy()
    spec = np.fft.rfft(sig)
    freqs = np.fft.rfftfreq(n, d=1.0 / sr)
    f_safe = np.maximum(freqs, 1.0)
    lp = 1.0 / np.sqrt(1.0 + np.power(f_safe / max(cutoff_hz, 20.0), 2.0 * order))
    return np.fft.irfft(spec * lp, n=n)


def _pan_gains(pan: float) -> tuple[float, float]:
    """Constant-power stereo pan gains for pan in [-1, +1]."""
    ang = (float(np.clip(pan, -1.0, 1.0)) + 1.0) * (math.pi * 0.25)
    return math.cos(ang), math.sin(ang)


def _load_gust_envelope(gust_path: Path | None, n: int, sr: int) -> np.ndarray:
    """Load optional Warp rooftop-flag gust envelope (0..1) resampled to n samples."""
    t = np.arange(n, dtype=np.float64) / sr
    if gust_path is not None and gust_path.is_file():
        try:
            raw = json.loads(gust_path.read_text(encoding="utf-8"))
            arr: list[float] | None = None
            if isinstance(raw, list):
                arr = [float(x) for x in raw]
            elif isinstance(raw, dict):
                for key in ("gust_strength", "gust_envelope", "envelope", "gusts", "values"):
                    if key in raw and isinstance(raw[key], list) and len(raw[key]) >= 2:
                        arr = [float(x) for x in raw[key]]
                        break
            if arr and len(arr) >= 2:
                src = np.asarray(arr, dtype=np.float64)
                src = np.clip(src, 0.0, 1.0)
                src_x = np.linspace(0.0, 1.0, len(src))
                dst_x = np.linspace(0.0, 1.0, n)
                env = np.interp(dst_x, src_x, src)
                print(f"[storm-audio] Loaded gust envelope from {gust_path} ({len(arr)} samples)")
                return env
        except Exception as exc:
            print(f"[storm-audio] Warning: could not parse gust envelope {gust_path}: {exc}")

    # Natural multi-sine fallback storm gust envelope
    env = 0.50 + 0.26 * np.sin(2.0 * math.pi * 0.13 * t + 0.3)
    env += 0.15 * np.sin(2.0 * math.pi * 0.29 * t + 1.4)
    env += 0.09 * np.sin(2.0 * math.pi * 0.07 * t - 0.8)
    return np.clip(env, 0.1, 1.0)


def _make_rain_bed(
    rng: np.random.Generator,
    n: int,
    sr: int,
    gust_env: np.ndarray,
) -> np.ndarray:
    """Create wide stereo rain bed with cobble patter, awning drips & wind gusts."""
    t = np.arange(n, dtype=np.float64) / sr
    out = np.zeros((n, 2), dtype=np.float64)

    for ch in range(2):
        # Heavy downpour rush (mid-high pink bed)
        rush = _fft_band_shape(rng, n, sr, low_hz=240.0, high_hz=7200.0, slope=-0.54)
        # Wet granite cobble roar
        roar = _fft_band_shape(rng, n, sr, low_hz=85.0, high_hz=880.0, slope=-0.86)
        # Fine drizzle sizzle
        sizzle = _fft_band_shape(rng, n, sr, low_hz=2800.0, high_hz=12000.0, slope=-0.34)

        # Rain intensity gently swells with wind gusts
        rain_swell = 0.88 + 0.18 * gust_env

        # Stochastic raindrop patter on wet granite cobbles
        hits = rng.random(n) < (58.0 / sr)
        patter_raw = np.zeros(n, dtype=np.float64)
        patter_raw[hits] = rng.uniform(0.30, 1.0, size=int(np.sum(hits)))
        k_len = int(0.012 * sr)
        kt = np.arange(k_len, dtype=np.float64) / sr
        k_freq = 2200.0 + 750.0 * ch
        kernel = np.exp(-kt / 0.0021) * np.sin(2.0 * math.pi * k_freq * kt)
        patter = np.convolve(patter_raw, kernel, mode="same")
        p_std = float(np.std(patter))
        if p_std > 1e-9:
            patter /= p_std

        # Subtle resonant gutter / storefront awning drip ticks
        drip_hits = rng.random(n) < (4.5 / sr)
        drip_raw = np.zeros(n, dtype=np.float64)
        drip_raw[drip_hits] = rng.uniform(0.45, 1.0, size=int(np.sum(drip_hits)))
        dk_len = int(0.028 * sr)
        dkt = np.arange(dk_len, dtype=np.float64) / sr
        d_freq = 1150.0 + 380.0 * ch
        drip_kernel = np.exp(-dkt / 0.0065) * np.sin(2.0 * math.pi * d_freq * dkt)
        drips = np.convolve(drip_raw, drip_kernel, mode="same")
        d_std = float(np.std(drips))
        if d_std > 1e-9:
            drips /= d_std

        # Gusting storm wind modulated by Warp flag gust envelope with stereo lag
        lag = int(0.18 * sr) * ch
        g_ch = np.roll(gust_env, lag)
        wind_lfo = 0.45 + 0.72 * g_ch + 0.12 * np.sin(2.0 * math.pi * 0.23 * t + ch * 1.4)
        wind_low = _fft_band_shape(rng, n, sr, low_hz=95.0, high_hz=520.0, slope=-0.95)
        wind_whistle = _fft_band_shape(rng, n, sr, low_hz=420.0, high_hz=1250.0, slope=-0.55)
        wind_bed = (0.82 * wind_low + 0.18 * wind_whistle * np.clip(g_ch - 0.35, 0.0, 1.0)) * wind_lfo

        out[:, ch] = (
            (0.20 * rush + 0.13 * roar + 0.075 * sizzle) * rain_swell
            + 0.055 * patter
            + 0.026 * drips
            + 0.115 * wind_bed
        )

    return out


def _add_close_overhead_thunder(
    buf: np.ndarray,
    rng: np.random.Generator,
    sr: int,
    t_arrival_s: float,
    strength: float,
    pan: float,
) -> None:
    """Close overhead whip-crack: 2-9 kHz snap + sharp crack + 28-90 Hz boom."""
    n_total = buf.shape[0]
    start_idx = int(round(t_arrival_s * sr))
    if start_idx >= n_total:
        return

    dur_s = 4.6
    length = min(int(round(dur_s * sr)), n_total - start_idx)
    if length < 128:
        return
    t = np.arange(length, dtype=np.float64) / sr
    g_l, g_r = _pan_gains(pan)

    for ch, gain_pan in enumerate((g_l, g_r)):
        # 1. Instant crisp high-frequency electric whip-crack snap (2-9 kHz)
        whip_noise = _fft_band_shape(rng, length, sr, low_hz=2000.0, high_hz=9200.0, slope=-0.25)
        whip_env = (1.0 - np.exp(-t / 0.0018)) * np.exp(-t / 0.042)
        # Micro stepped-leader pre-snap & secondary restrike crack
        d_re = 0.10 + 0.015 * ch  # matches frame restrike ~3 frames (0.10 s) later
        re_t = np.maximum(0.0, t - d_re)
        whip_re = np.where(t >= d_re, np.exp(-re_t / 0.055), 0.0)
        whip = whip_noise * (whip_env + 0.72 * whip_re)

        # 2. Sharp ripping mid-high crack (260-4400 Hz)
        crack_noise = _fft_band_shape(rng, length, sr, low_hz=260.0, high_hz=4400.0, slope=-0.45)
        crack_env = (1.0 - np.exp(-t / 0.005)) * np.exp(-t / 0.16)
        crack_re = np.where(t >= d_re, np.exp(-re_t / 0.21), 0.0)
        crack = crack_noise * (crack_env + 0.65 * crack_re)

        # 3. Massive sub-bass boom (28-90 Hz) + warm low-mid body (95-360 Hz)
        sub_boom = _fft_band_shape(
            rng, length, sr, low_hz=28.0, high_hz=92.0, slope=-1.05, low_order=3.0, high_order=2.4
        )
        body = _fft_band_shape(rng, length, sr, low_hz=95.0, high_hz=360.0, slope=-0.88)
        boom_env = (1.0 - np.exp(-t / 0.018)) * np.exp(-t / 1.55)

        # Tight early slapback echoes off surrounding Stenstan facades
        echo_sum = np.zeros(length, dtype=np.float64)
        taps = (
            (0.28 + 0.04 * ch, 0.42, 620.0),
            (0.62 - 0.05 * ch, 0.34, 420.0),
            (1.12 + 0.07 * ch, 0.26, 260.0),
            (1.85 - 0.04 * ch, 0.19, 175.0),
        )
        base_echo_src = 0.65 * sub_boom + 0.55 * body
        for delay_s, tap_gain, fc in taps:
            d_samp = int(round(delay_s * sr))
            if d_samp >= length:
                continue
            filtered = _fft_lowpass(base_echo_src, sr, cutoff_hz=fc)
            env_tap = np.exp(-np.arange(length - d_samp, dtype=np.float64) / (0.65 * sr))
            echo_sum[d_samp:] += filtered[: length - d_samp] * env_tap * tap_gain

        wide_gain = 0.55 * gain_pan + 0.45 * (1.0 / math.sqrt(2.0))
        sig = (
            0.52 * whip * gain_pan
            + 0.64 * crack * gain_pan
            + (0.98 * sub_boom + 0.42 * body) * boom_env * wide_gain
            + 0.55 * echo_sum * wide_gain
        )
        buf[start_idx : start_idx + length, ch] += sig * strength * 1.12


def _add_mid_distance_thunder(
    buf: np.random.Generator | np.ndarray,
    rng: np.random.Generator,
    sr: int,
    t_arrival_s: float,
    strength: float,
    pan: float,
) -> None:
    """Mid-distance Stenstan ridge bolt with multi-tap L/R stone-facade echoes."""
    assert isinstance(buf, np.ndarray)
    n_total = buf.shape[0]
    start_idx = int(round(t_arrival_s * sr))
    if start_idx >= n_total:
        return

    dur_s = 5.4
    length = min(int(round(dur_s * sr)), n_total - start_idx)
    if length < 128:
        return
    t = np.arange(length, dtype=np.float64) / sr

    # Primary bolt waveform before stereo facade reflections
    crack_src = _fft_band_shape(rng, length, sr, low_hz=260.0, high_hz=3200.0, slope=-0.52)
    crack_env = (1.0 - np.exp(-t / 0.016)) * np.exp(-t / 0.22)
    sub_src = _fft_band_shape(rng, length, sr, low_hz=34.0, high_hz=175.0, slope=-1.02)
    body_src = _fft_band_shape(rng, length, sr, low_hz=130.0, high_hz=440.0, slope=-0.82)
    roll_env = (1.0 - np.exp(-t / 0.055)) * np.exp(-t / 1.45)

    # Multi-tap convolution-like reflections bouncing left-right across Stora Torget
    taps = [
        (0.00, 1.00, 2600.0, pan),
        (0.24, 0.52, 1350.0, -pan * 0.72),
        (0.56, 0.44, 780.0, pan * 0.55),
        (0.95, 0.36, 480.0, -pan * 0.48),
        (1.42, 0.30, 310.0, pan * 0.30),
        (2.04, 0.22, 200.0, -pan * 0.22),
        (2.78, 0.16, 150.0, 0.0),
    ]

    direct_mono = (0.62 * crack_src * crack_env + (0.78 * sub_src + 0.34 * body_src) * roll_env)
    for delay_s, tap_gain, fc, tap_pan in taps:
        d_samp = int(round(delay_s * sr))
        if d_samp >= length:
            continue
        gl, gr = _pan_gains(tap_pan)
        # Progressively low-pass filter each bounce as high freqs absorb into stone
        filt = _fft_lowpass(direct_mono, sr, cutoff_hz=fc, order=2.0)
        seg_len = length - d_samp
        tail = filt[:seg_len] * tap_gain
        buf[start_idx + d_samp : start_idx + length, 0] += tail * gl * strength * 0.78
        buf[start_idx + d_samp : start_idx + length, 1] += tail * gr * strength * 0.78


def _add_distant_sheet_rumble(
    buf: np.ndarray,
    rng: np.random.Generator,
    sr: int,
    t_arrival_s: float,
    strength: float,
    pan_start: float,
) -> None:
    """Distant sheet-lightning: deep 30-140 Hz slow swell panning smoothly L/R."""
    n_total = buf.shape[0]
    start_idx = int(round(t_arrival_s * sr))
    if start_idx >= n_total:
        return

    dur_s = 5.8
    length = min(int(round(dur_s * sr)), n_total - start_idx)
    if length < 128:
        return
    t = np.arange(length, dtype=np.float64) / sr
    u = t / max(t[-1], 1e-6)

    # Smooth pan sweep across the sky overhead (opposite direction across cloud deck)
    pan_end = float(np.clip(-pan_start * 0.75, -0.9, 0.9))
    pan_curve = pan_start + (pan_end - pan_start) * u
    ang = (pan_curve + 1.0) * (math.pi * 0.25)
    g_l = np.cos(ang)
    g_r = np.sin(ang)

    # Slow undulating anvil-cloud swell envelope
    swell_env = (1.0 - np.exp(-t / 0.55)) * np.exp(-t / 2.25)
    undulation = 0.72 + 0.28 * np.sin(2.0 * math.pi * 0.72 * t + 0.4) * np.exp(-t / 3.2)
    env = swell_env * undulation

    rumble_l = _fft_band_shape(rng, length, sr, low_hz=30.0, high_hz=140.0, slope=-1.10, low_order=2.8)
    rumble_r = _fft_band_shape(rng, length, sr, low_hz=30.0, high_hz=140.0, slope=-1.10, low_order=2.8)
    buf[start_idx : start_idx + length, 0] += rumble_l * env * g_l * strength * 0.88
    buf[start_idx : start_idx + length, 1] += rumble_r * env * g_r * strength * 0.88


def _load_strikes(
    metadata_path: Path | None,
    flash_times_override: list[float] | None,
) -> tuple[list[dict[str, Any]], float | None]:
    """Load strike specs from storm_metadata.json, CLI override, or v4 fallback."""
    if metadata_path is not None and metadata_path.is_file():
        try:
            meta = json.loads(metadata_path.read_text(encoding="utf-8"))
            strikes = meta.get("strikes")
            dur = float(meta["duration_s"]) if "duration_s" in meta else None
            if isinstance(strikes, list) and strikes:
                print(f"[storm-audio] Loaded {len(strikes)} strikes from {metadata_path}")
                return strikes, dur
        except Exception as exc:
            print(f"[storm-audio] Warning: failed to read {metadata_path}: {exc}")

    if flash_times_override:
        strikes = []
        for idx, t_s in enumerate(flash_times_override):
            base = DEFAULT_V4_STRIKES[idx % len(DEFAULT_V4_STRIKES)].copy()
            base["time_s"] = float(t_s)
            strikes.append(base)
        return strikes, None

    print("[storm-audio] Using built-in v4 5-strike fallback schedule.")
    return [s.copy() for s in DEFAULT_V4_STRIKES], 15.0


def synthesize_storm_audio(
    strikes: list[dict[str, Any]],
    duration_s: float = 15.0,
    sample_rate: int = 48000,
    seed: int = 42,
    gust_envelope_path: Path | None = None,
) -> np.ndarray:
    """Return float64 stereo buffer shape (n_samples, 2) normalized to <= -1.0 dBFS."""
    rng = np.random.default_rng(seed)
    n = int(round(duration_s * sample_rate))

    gust_env = _load_gust_envelope(gust_envelope_path, n, sample_rate)
    mix = _make_rain_bed(rng, n, sample_rate, gust_env)

    for s in strikes:
        t_flash = float(s.get("time_s", 0.0))
        delay_s = float(s.get("delay_s", 0.5))
        strength = float(s.get("strength", 0.75))
        pan = float(s.get("pan", 0.0))
        s_type = str(s.get("type", "mid_distance"))
        t_arr = t_flash + delay_s

        if s_type == "close_overhead":
            _add_close_overhead_thunder(mix, rng, sample_rate, t_arr, strength, pan)
        elif s_type == "distant_sheet":
            _add_distant_sheet_rumble(mix, rng, sample_rate, t_arr, strength, pan)
        else:
            _add_mid_distance_thunder(mix, rng, sample_rate, t_arr, strength, pan)

    # Gentle soft limiter for punch with zero hard clipping
    mix = np.tanh(mix * 0.90)

    # Strict peak normalization strictly <= -1.0 dBFS even after 16-bit quantization
    peak = float(np.max(np.abs(mix)))
    target_peak = 10.0 ** (-1.05 / 20.0)
    if peak > 1e-6:
        mix *= target_peak / peak

    # Clean boundary fades (35 ms in, 260 ms out)
    fade_in = min(int(0.035 * sample_rate), n // 4)
    fade_out = min(int(0.260 * sample_rate), n // 4)
    if fade_in > 0:
        mix[:fade_in, :] *= np.linspace(0.0, 1.0, fade_in)[:, None]
    if fade_out > 0:
        mix[-fade_out:, :] *= np.linspace(1.0, 0.0, fade_out)[:, None]

    return mix


def write_wav_stereo_16bit(path: Path, audio: np.ndarray, sample_rate: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = np.clip(np.round(audio * 32767.0), -32768, 32767).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Synthesize synchronized stereo thunderstorm WAV (v4).")
    p.add_argument(
        "--metadata",
        type=str,
        default="out/storm_metadata.json",
        help="Path to storm_metadata.json (default: out/storm_metadata.json).",
    )
    p.add_argument(
        "--gust-envelope",
        type=str,
        default="out/warp_flags/gust_envelope.json",
        help="Optional Warp flag gust envelope JSON path.",
    )
    p.add_argument(
        "--flash-times",
        type=str,
        default="",
        help="Optional comma-separated flash times override (seconds).",
    )
    p.add_argument(
        "--duration",
        type=float,
        default=0.0,
        help="Duration in seconds (0 = read from metadata or default 15.0).",
    )
    p.add_argument("--sample-rate", type=int, default=48000, help="Sample rate in Hz.")
    p.add_argument("--seed", type=int, default=42, help="Random seed.")
    p.add_argument(
        "--out",
        type=str,
        default="out/storm_audio_15s.wav",
        help="Output WAV path (default: out/storm_audio_15s.wav).",
    )
    return p.parse_args()


def _resolve(root: Path, raw: str) -> Path:
    p = Path(raw)
    return p if p.is_absolute() else root / p


def main() -> None:
    args = parse_args()
    root = Path(__file__).resolve().parent

    meta_path = _resolve(root, args.metadata) if args.metadata else None
    gust_path = _resolve(root, args.gust_envelope) if args.gust_envelope else None
    override = (
        [float(x.strip()) for x in args.flash_times.split(",") if x.strip()]
        if args.flash_times.strip()
        else None
    )

    if override:
        strikes, meta_dur = _load_strikes(None, override)
    else:
        strikes, meta_dur = _load_strikes(meta_path, None)

    duration_s = args.duration if args.duration > 0.0 else (meta_dur if meta_dur else 15.0)
    out_path = _resolve(root, args.out)

    audio = synthesize_storm_audio(
        strikes=strikes,
        duration_s=duration_s,
        sample_rate=args.sample_rate,
        seed=args.seed,
        gust_envelope_path=gust_path,
    )
    write_wav_stereo_16bit(out_path, audio, args.sample_rate)

    peak = float(np.max(np.abs(audio)))
    peak_dbfs = 20.0 * math.log10(max(peak, 1e-9))
    rms = float(np.sqrt(np.mean(audio * audio)))
    rms_dbfs = 20.0 * math.log10(max(rms, 1e-9))
    size_bytes = out_path.stat().st_size
    summary_strikes = [
        (s.get("type", "mid_distance"), round(float(s.get("time_s", 0.0)), 3))
        for s in strikes
    ]
    print(
        f"[storm-audio] wrote {out_path} "
        f"({size_bytes:,} bytes, {duration_s:.2f}s, {args.sample_rate} Hz stereo 16-bit, "
        f"peak={peak:.4f} [{peak_dbfs:.2f} dBFS], rms={rms:.4f} [{rms_dbfs:.2f} dBFS], "
        f"strikes={summary_strikes})"
    )


if __name__ == "__main__":
    main()
