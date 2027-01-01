"""Loopback transport, voice routing and interruption without a sound card."""
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import sys
import unittest
from unittest.mock import Mock, patch

from narrador_lmu import narrador
from narrador_lmu.live_voice import LiveVoice
from narrador_lmu.obs_audio import ObsAudio
from narrador_lmu.voice_controls import VoiceControls
from narrador_lmu.voice_preferences import VoicePreferences
from narrador_lmu.windows_voice import WindowsVoice

WAV = b"RIFF" + bytes(4) + b"WAVE" + bytes(80)
CLIENT = "a" * 32
SECOND = "b" * 32


class TestObsAudio(unittest.TestCase):
    def setUp(self):
        self.audio = ObsAudio()
        self.pool = ThreadPoolExecutor(1)
        self.addCleanup(self.pool.shutdown)
        self.addCleanup(self.audio.disconnect)
        self.cancel = threading.Event()
        self.addCleanup(self.cancel.set)

    def test_no_receiver_does_not_confirm_or_store_audio(self):
        with self.assertRaises(RuntimeError):
            self.audio.play(WAV, self.cancel)
        self.assertEqual(self.audio.poll(CLIENT, "", timeout=0), ("", None))

    def test_one_client_and_only_current_clip_can_confirm(self):
        audio = self.audio
        audio.poll(CLIENT, "", timeout=0)
        playing = self.pool.submit(audio.play, WAV, self.cancel)
        clip, data = audio.poll(CLIENT, "")
        self.assertEqual(data, WAV)
        self.assertIsNone(audio.poll(SECOND, clip, "ended"))
        audio.poll(CLIENT, "c"*32, "ended")
        self.assertEqual(audio.poll(CLIENT, clip, timeout=0), (clip, None))
        self.assertFalse(playing.done())
        audio.poll(CLIENT, clip, "ended")
        playing.result(2)
        self.assertEqual(audio.poll(CLIENT, clip), ("", None))

    def test_cancel_stops_old_clip_and_rejects_late_ack(self):
        audio = self.audio
        audio.poll(CLIENT, "", timeout=0)
        playing = self.pool.submit(audio.play, WAV, self.cancel)
        clip, _ = audio.poll(CLIENT, "")
        self.cancel.set()
        playing.result(2)
        self.assertEqual(audio.poll(CLIENT, clip), ("", None))
        new = self.pool.submit(audio.play, WAV, threading.Event())
        new_clip, _ = audio.poll(CLIENT, "")
        self.assertNotEqual(clip, new_clip)
        audio.poll(CLIENT, clip, "ended")
        audio.poll(CLIENT, new_clip, "error")
        with self.assertRaises(RuntimeError):
            new.result(2)

    def test_disconnect_does_not_replay_stale_wav(self):
        self.audio.poll(CLIENT, "", timeout=0)
        playing = self.pool.submit(self.audio.play, WAV, self.cancel)
        self.audio.poll(CLIENT, "")
        self.audio.disconnect()
        with self.assertRaises(RuntimeError):
            playing.result(2)
        self.assertEqual(self.audio.poll(SECOND, "", timeout=0), ("", None))

    def test_lost_heartbeat_releases_receiver(self):
        with patch("narrador_lmu.obs_audio.time.monotonic", return_value=100) as clock:
            self.audio.poll(CLIENT, "", timeout=0)
            clock.return_value = 104
            self.assertFalse(self.audio.connected())
            self.assertEqual(self.audio.poll(SECOND, "", timeout=0), ("", None))

    def test_output_is_opt_in_and_persisted(self):
        for raw in ({}, {"output": "invalid"}, {"output": True}):
            self.assertEqual(VoicePreferences.from_dict(raw).output, "local")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "prefs.json"
            controls = VoiceControls(path)
            self.addCleanup(controls.close)
            self.assertTrue(controls.configure(output="obs"))
            self.assertEqual(VoicePreferences.load(path).output, "obs")
            with patch.object(WindowsVoice, "executable") as executable:
                self.assertTrue(controls.preview())
                controls._worker.join(2)
                self.assertIn("/audio", controls.snapshot()["error"])
                executable.assert_not_called()

    def test_windows_audio_uses_pipe_and_waits_for_browser(self):
        process = Mock(returncode=0)
        process.poll.return_value = 0
        process.communicate.side_effect = [subprocess.TimeoutExpired("powershell", .1), (WAV, None)]
        self.audio.poll(CLIENT, "", timeout=0)
        with patch.object(WindowsVoice, "executable", return_value="powershell.exe"), patch(
                "narrador_lmu.windows_voice.subprocess.Popen") as launch:
            launch.return_value.__enter__.return_value = process
            engine = WindowsVoice(obs=self.audio)
            task = self.pool.submit(engine.speak, "Última vuelta", self.cancel)
            clip, audio = self.audio.poll(CLIENT, "")
            self.assertEqual(audio, WAV)
            self.assertFalse(task.done())
            self.assertTrue(json.loads(process.communicate.call_args_list[0].args[0])["wav"])
            self.assertIsNone(process.communicate.call_args_list[1].args[0])
            self.audio.poll(CLIENT, clip, "ended")
            task.result(2)

    @unittest.skipUnless(sys.platform == "win32", "Requires Windows System.Speech")
    def test_real_windows_voice_renders_wav_without_desktop_playback(self):
        try:
            voices = WindowsVoice.installed_voices()
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            self.skipTest(f"System.Speech unavailable: {type(exc).__name__}")
        if not voices:
            self.skipTest("No installed System.Speech voice")
        receiver = Mock()
        WindowsVoice(voices[0]["name"], obs=receiver).speak("Python L M U", self.cancel)
        receiver.play.assert_called_once()
        wav = receiver.play.call_args.args[0]
        self.assertEqual(wav[:4], b"RIFF")
        self.assertEqual(wav[8:12], b"WAVE")
        self.assertGreater(len(wav), 1000)
        # Windows must produce a WAV that the application output can read too.
        from narrador_lmu.application_audio import _pcm
        fmt, samples = _pcm(wav)
        self.assertEqual(fmt.tag, 1)
        self.assertGreater(len(samples), 0)

    def test_browser_failure_restores_text(self):
        prefs = VoicePreferences("voice", output="obs")
        factory = Mock()
        queue = Mock()
        queue.snapshot.return_value = {"error": None, "counts": {"completed": 1}}
        live = LiveVoice(lambda: prefs, engine=factory, queue_factory=lambda engine: queue,
                         obs_audio=self.audio)
        self.audio.poll(CLIENT, "", timeout=0)
        live.observe(1, {"status": "waiting"})
        factory.assert_called_once_with("", 0, 80, obs=self.audio)
        self.assertEqual(live.output_health(prefs), "ready")
        self.audio.disconnect()
        self.assertEqual(live.output_health(prefs), "failed")
        self.assertFalse(live.diagnostic_snapshot()["obs_connected"])

    def test_loopback_page_and_origin_check(self):
        server = narrador.ThreadingHTTPServer(("127.0.0.1", 0), narrador.Handler)
        server.obs_audio = self.audio
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        def request(path, payload=None, origin=None):
            conn = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
            try:
                if payload is None:
                    conn.request("GET", path)
                else:
                    conn.request("POST", path, json.dumps(payload), {
                        "Origin": origin or f"http://127.0.0.1:{server.server_port}"})
                response = conn.getresponse()
                return response.status, response.getheader("X-Clip"), response.read()
            finally:
                conn.close()
        self.assertIn(b"new Audio", request("/audio")[2])
        self.assertNotIn(b"/api/audio", request("/overlay")[2])
        body = dict(client=CLIENT, seen="")
        self.assertEqual(request("/api/audio", body, "https://example.org")[0], 403)
        self.assertEqual(request("/api/audio", {"client": 5})[0], 400)
        self.assertFalse(self.audio.connected())
        self.audio.poll(CLIENT, "", timeout=0)
        work = self.pool.submit(self.audio.play, WAV, self.cancel)
        status, clip, data = request("/api/audio", body)
        self.assertEqual((status, data), (200, WAV))
        self.assertEqual(request("/api/audio", dict(body, seen=clip, result="ended"))[0], 204)
        work.result(2)
