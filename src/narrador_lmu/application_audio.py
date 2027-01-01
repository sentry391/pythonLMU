"""Play synthesized PCM in the dashboard process, on the existing speech thread."""
import ctypes as ct
from functools import lru_cache
import io
import sys
import time
import wave

# WinMM's WAVEHDR uses pointer-sized fields on both 32- and 64-bit Windows.
_UINT = ct.c_uint32
_HANDLE = ct.c_void_p
_WAVE_MAPPER = 0xFFFFFFFF
_WHDR_DONE = 1
# One serialized playback worker owns this reference. A driver that rejects
# reset *and* unprepare may still reference the native memory.
_unreleased = None


class _Format(ct.Structure):
    _pack_ = 1
    _fields_ = [
        ("tag", ct.c_uint16), ("channels", ct.c_uint16), ("rate", _UINT),
        ("bytes_per_second", _UINT), ("block", ct.c_uint16),
        ("bits", ct.c_uint16), ("extra", ct.c_uint16),
    ]


class _Header(ct.Structure):
    _fields_ = [
        ("data", ct.c_void_p), ("length", _UINT), ("recorded", _UINT),
        ("user", ct.c_size_t), ("flags", _UINT), ("loops", _UINT),
        ("next", ct.c_void_p), ("reserved", ct.c_size_t),
    ]


@lru_cache(maxsize=1)
def _device_api():
    if sys.platform != "win32":
        raise RuntimeError("La salida de audio de aplicación requiere Windows.")
    api = ct.WinDLL("winmm.dll")
    api.waveOutOpen.argtypes = [ct.POINTER(_HANDLE), _UINT, ct.POINTER(_Format),
                                ct.c_size_t, ct.c_size_t, _UINT]
    for func in (api.waveOutPrepareHeader, api.waveOutWrite, api.waveOutUnprepareHeader):
        func.argtypes = [_HANDLE, ct.POINTER(_Header), _UINT]
    api.waveOutReset.argtypes = api.waveOutClose.argtypes = [_HANDLE]
    return api


def _check(code, action):
    if code:
        raise RuntimeError(f"No se pudo {action} el audio de PythonLMU (WinMM {code}).")


def _pcm(wav):
    with wave.open(io.BytesIO(wav), "rb") as stream:
        channels, width, rate, count = stream.getparams()[:4]
        if (channels not in (1, 2) or width not in (1, 2) or not 8000 <= rate <= 96000
                or not 0 < count <= 60 * rate):
            raise ValueError("Formato o duración de voz no válidos.")
        block = channels * width
        data = stream.readframes(count)
        if len(data) != count * block:
            raise ValueError("Audio de voz incompleto.")
        return _Format(1, channels, rate, rate * block, block, width * 8, 0), data


def play(wav, cancel):
    """Own one output handle per clip. Resetting it cannot silence other applications."""
    global _unreleased
    if cancel.is_set():
        return
    if _unreleased is not None:
        if not _unreleased[0].flags & _WHDR_DONE:
            raise RuntimeError("El dispositivo aún no ha liberado el audio anterior.")
        _unreleased = None
    fmt, data = _pcm(wav)
    api = _device_api()
    device = _HANDLE()
    # The bytes and header must remain alive until the driver returns the buffer.
    buf = ct.create_string_buffer(data, len(data))
    header = _Header(ct.addressof(buf), len(data))
    args = (device, ct.byref(header), ct.sizeof(header))
    _check(api.waveOutOpen(ct.byref(device), _WAVE_MAPPER, ct.byref(fmt), 0, 0, 0), "abrir")
    try:
        _check(api.waveOutPrepareHeader(*args), "preparar")
        try:
            if cancel.is_set():
                return
            _check(api.waveOutWrite(*args), "reproducir")
            deadline = time.monotonic() + len(data) / fmt.bytes_per_second + 5
            try:
                while not header.flags & _WHDR_DONE:
                    if cancel.wait(.02):
                        break
                    if time.monotonic() >= deadline:
                        raise TimeoutError("El dispositivo de audio no responde.")
            finally:
                if not header.flags & _WHDR_DONE:
                    _check(api.waveOutReset(device), "interrumpir")
        finally:
            result = api.waveOutUnprepareHeader(*args)
            if result == 33:  # WAVERR_STILLPLAYING
                _unreleased = header, buf
            _check(result, "liberar")
    finally:
        _check(api.waveOutClose(device), "cerrar")
