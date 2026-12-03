"""Pure-Python G.711 mu-law <-> PCM16 WAV codec utilities for Twilio Media Streams (Python 3.14 safe)."""

from __future__ import annotations

import io
import struct
import wave

_MULAW_BIAS = 0x84
_MULAW_CLIP = 32635


def _mulaw_byte_to_pcm16(u_val: int) -> int:
    u_val = ~u_val & 0xFF
    sign = u_val & 0x80
    exponent = (u_val >> 4) & 0x07
    mantissa = u_val & 0x0F
    sample = ((mantissa << 3) + _MULAW_BIAS) << exponent
    sample -= _MULAW_BIAS
    return -sample if sign else sample


def _pcm16_to_mulaw_byte(sample: int) -> int:
    sign = 0x80 if sample < 0 else 0
    if sample < 0:
        sample = -sample
    if sample > _MULAW_CLIP:
        sample = _MULAW_CLIP
    sample += _MULAW_BIAS

    exponent = 7
    exp_mask = 0x4000
    while exponent > 0 and not (sample & exp_mask):
        exponent -= 1
        exp_mask >>= 1

    mantissa = (sample >> (exponent + 3)) & 0x0F
    return (~(sign | (exponent << 4) | mantissa)) & 0xFF


_MULAW_DECODE_TABLE = [_mulaw_byte_to_pcm16(i) for i in range(256)]


def mulaw_to_wav_bytes(mulaw_bytes: bytes, sample_rate: int = 8000) -> bytes:
    """Wrap raw 8kHz G.711 mu-law bytes into a standard 16-bit PCM WAV container."""
    pcm_samples = [_MULAW_DECODE_TABLE[b] for b in mulaw_bytes]
    pcm_bytes = struct.pack(f"<{len(pcm_samples)}h", *pcm_samples) if pcm_samples else b""

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def wav_bytes_to_mulaw(wav_bytes: bytes, target_rate: int = 8000) -> bytes:
    """Convert WAV audio into raw 8kHz G.711 mu-law bytes for Twilio Media Streams."""
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        src_rate = wf.getframerate()
        raw_frames = wf.readframes(wf.getnframes())

    if sampwidth != 2 or not raw_frames:
        return b""

    total_samples = len(raw_frames) // 2
    samples = struct.unpack(f"<{total_samples}h", raw_frames)
    if n_channels == 2:
        samples = samples[::2]

    if src_rate != target_rate and src_rate > 0:
        step = src_rate / target_rate
        resampled = []
        pos = 0.0
        n = len(samples)
        while int(pos) < n:
            resampled.append(samples[int(pos)])
            pos += step
        samples = resampled

    return bytes(_pcm16_to_mulaw_byte(s) for s in samples)
