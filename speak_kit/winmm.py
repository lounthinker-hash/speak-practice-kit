"""Play a WAV through an explicitly selected WinMM output; never change defaults."""

import ctypes as ct
import math
import re
import time
from ctypes import wintypes as wt
from pathlib import Path

import numpy as np
from scipy import signal
from scipy.io import wavfile

WINMM = ct.WinDLL("winmm")


class Caps(ct.Structure):
    _fields_ = [
        ("mid", wt.WORD),
        ("pid", wt.WORD),
        ("version", wt.DWORD),
        ("name", wt.WCHAR * 32),
        ("formats", wt.DWORD),
        ("channels", wt.WORD),
        ("reserved", wt.WORD),
        ("support", wt.DWORD),
    ]


class Fmt(ct.Structure):
    _pack_ = 1
    _fields_ = [
        ("tag", wt.WORD),
        ("channels", wt.WORD),
        ("rate", wt.DWORD),
        ("byte_rate", wt.DWORD),
        ("align", wt.WORD),
        ("bits", wt.WORD),
        ("extra", wt.WORD),
    ]


class Header(ct.Structure):
    _fields_ = [
        ("data", ct.c_void_p),
        ("size", wt.DWORD),
        ("recorded", wt.DWORD),
        ("user", ct.c_size_t),
        ("flags", wt.DWORD),
        ("loops", wt.DWORD),
        ("next", ct.c_void_p),
        ("reserved", ct.c_size_t),
    ]


WINMM.waveOutGetNumDevs.restype = wt.UINT
WINMM.waveOutGetDevCapsW.argtypes = [ct.c_size_t, ct.POINTER(Caps), wt.UINT]
WINMM.waveOutOpen.argtypes = [
    ct.POINTER(wt.HANDLE),
    wt.UINT,
    ct.POINTER(Fmt),
    ct.c_size_t,
    ct.c_size_t,
    wt.DWORD,
]
for _name in ("waveOutPrepareHeader", "waveOutWrite", "waveOutUnprepareHeader"):
    getattr(WINMM, _name).argtypes = [wt.HANDLE, ct.POINTER(Header), wt.UINT]
for _name in ("waveOutReset", "waveOutClose"):
    getattr(WINMM, _name).argtypes = [wt.HANDLE]


def ports():
    result = []
    for index in range(WINMM.waveOutGetNumDevs()):
        caps = Caps()
        if WINMM.waveOutGetDevCapsW(index, ct.byref(caps), ct.sizeof(caps)) == 0:
            result.append({"id": index, "name": caps.name})
    return result


def matching_out(name="CABLE Input"):
    if not name.strip():
        raise ValueError("Specify a single virtual playback port.")
    devices = ports()
    expression = r"(?:^|\()" + re.escape(name) + r"\b"
    chosen = [d for d in devices if re.search(expression, d["name"], re.I)]
    if len(chosen) != 1:
        raise RuntimeError(f"Expected exactly one output matching {name!r}; available: {devices}")
    return chosen[0]


def checked(error):
    if error:
        raise RuntimeError(f"WinMM waveOut error {error}")


def read_wav(path):
    fs, samples = wavfile.read(str(path))
    if np.issubdtype(samples.dtype, np.signedinteger):
        samples = samples.astype(np.float32) / float(2 ** (samples.dtype.itemsize * 8 - 1))
    elif samples.dtype == np.uint8:
        samples = (samples.astype(np.float32) - 128) / 128
    elif np.issubdtype(samples.dtype, np.floating):
        samples = samples.astype(np.float32)
    else:
        raise ValueError("Unsupported WAV sample format")
    if samples.ndim == 2:
        samples = samples.mean(axis=1)
    if samples.ndim != 1 or not samples.size or fs <= 0 or not np.isfinite(samples).all():
        raise ValueError("Invalid or empty WAV")
    return int(fs), samples


def play(device, path, delay=0):
    path = Path(path).resolve(strict=True)
    fs, samples = read_wav(path)
    divisor = math.gcd(fs, 48000)
    converted = signal.resample_poly(samples, 48000 // divisor, fs // divisor)
    stereo = np.repeat(
        (np.clip(converted, -0.999, 0.999) * 32767).astype("<i2")[:, None], 2, axis=1
    )
    payload = ct.create_string_buffer(stereo.tobytes())
    fmt = Fmt(1, 2, 48000, 192000, 4, 16, 0)
    handle = wt.HANDLE()
    checked(WINMM.waveOutOpen(ct.byref(handle), device["id"], ct.byref(fmt), 0, 0, 0))
    header = Header(data=ct.addressof(payload), size=stereo.nbytes)
    started = time.monotonic()
    try:
        checked(WINMM.waveOutPrepareHeader(handle, ct.byref(header), ct.sizeof(header)))
        try:
            if delay:
                time.sleep(delay)
            checked(WINMM.waveOutWrite(handle, ct.byref(header), ct.sizeof(header)))
            deadline = time.monotonic() + len(converted) / 48000 + 5
            while not header.flags & 1 and time.monotonic() < deadline:
                time.sleep(0.02)
            if not header.flags & 1:
                raise RuntimeError("Playback did not complete")
        finally:
            WINMM.waveOutReset(handle)
            WINMM.waveOutUnprepareHeader(handle, ct.byref(header), ct.sizeof(header))
    finally:
        WINMM.waveOutClose(handle)
    return {
        "state": "completed",
        "file": path.name,
        "device": device["name"],
        "duration_seconds": round(len(samples) / fs, 3),
        "elapsed_seconds": round(time.monotonic() - started, 3),
    }
