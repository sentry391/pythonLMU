"""Exercise the playback boundary without requiring speakers on CI machines."""
import ctypes as ct
import io
import sys
import threading
import unittest
from unittest.mock import Mock, patch
import wave

from narrador_lmu import application_audio as audio


def silence():
    buf = io.BytesIO()
    with wave.open(buf, "wb") as stream:
        stream.setparams((1, 2, 22050, 0, "NONE", ""))
        stream.writeframes(bytes(4410))
    return buf.getvalue()


class ApplicationAudioTest(unittest.TestCase):
    def setUp(self):
        self.api = Mock()
        for name in ("Open", "PrepareHeader", "Write", "Reset", "UnprepareHeader", "Close"):
            getattr(self.api, "waveOut"+name).return_value = 0
        self.cancel = threading.Event()

    def play(self):
        with patch.object(audio, "_device_api", return_value=self.api):
            audio.play(silence(), self.cancel)
        return [call[0] for call in self.api.mock_calls]

    def test_device_receives_pcm_without_a_wav_header(self):
        def write(device, ptr, size):
            header = ct.cast(ptr, ct.POINTER(audio._Header)).contents
            self.assertEqual(size, 48 if ct.sizeof(ct.c_void_p) == 8 else 32)
            self.assertEqual(header.length, 4410)
            self.assertEqual(ct.string_at(header.data, header.length), bytes(4410))
            header.flags |= 1
            return 0
        self.api.waveOutWrite.side_effect = write
        self.assertEqual(self.play(), ["waveOutOpen", "waveOutPrepareHeader", "waveOutWrite",
                                       "waveOutUnprepareHeader", "waveOutClose"])
        fmt = self.api.waveOutOpen.call_args.args[2]._obj
        self.assertEqual(ct.sizeof(fmt), 18)
        self.assertEqual((fmt.channels, fmt.bits, fmt.rate, fmt.bytes_per_second), (1, 16, 22050, 44100))

    def test_interruption_returns_buffer_before_release(self):
        def interrupt(*args):
            self.cancel.set()
            return 0
        self.api.waveOutWrite.side_effect = interrupt
        self.assertEqual(self.play()[-3:], ["waveOutReset", "waveOutUnprepareHeader", "waveOutClose"])

    def test_cancel_before_open(self):
        self.cancel.set()
        self.assertEqual(self.play(), [])

    def test_no_device_or_driver_failure(self):
        for step, last in (("Open", "Open"), ("PrepareHeader", "Close"), ("Write", "Close")):
            with self.subTest(step=step):
                method = getattr(self.api, "waveOut"+step)
                method.return_value = 6
                with self.assertRaisesRegex(RuntimeError, "WinMM 6"):
                    self.play()
                self.assertEqual(self.api.mock_calls[-1][0], "waveOut"+last)
                method.return_value = 0

    def test_missing_completion_resets_device(self):
        with patch.object(audio.time, "monotonic", side_effect=[0, 7]):
            with self.assertRaises(TimeoutError):
                self.play()
        self.api.waveOutReset.assert_called_once()
        self.api.waveOutClose.assert_called_once()

    def test_busy_driver_keeps_memory_until_returned(self):
        with patch.object(audio, "_unreleased", None):
            self.api.waveOutWrite.side_effect = lambda *a: self.cancel.set() or 0
            self.api.waveOutReset.return_value = 6
            self.api.waveOutUnprepareHeader.return_value = 33
            self.api.waveOutClose.return_value = 33
            with self.assertRaises(RuntimeError):
                self.play()
            header, buf = audio._unreleased
            self.assertEqual(header.data, ct.addressof(buf))
            self.cancel.clear()
            with self.assertRaisesRegex(RuntimeError, "anterior"):
                self.play()
            self.api.waveOutOpen.assert_called_once()

    def test_truncated_wav_never_opens_device(self):
        with patch.object(audio, "_device_api") as api:
            with self.assertRaises(ValueError):
                audio.play(silence()[:-20], self.cancel)
            api.assert_not_called()

    @unittest.skipUnless(sys.platform == "win32", "Windows WinMM")
    def test_windows_audio_api(self):
        api = audio._device_api()
        self.assertEqual(ct.sizeof(audio._Format), 18)
        # Hosted runners can lack a default playback device entirely.
        if api.waveOutGetNumDevs():
            audio.play(silence(), self.cancel)
        else:
            with self.assertRaises(RuntimeError):
                audio.play(silence(), self.cancel)
