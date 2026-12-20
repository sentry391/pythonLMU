"""Offline checks for the optional voice, including the actual child protocol."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from narrador_lmu import local_voice as lv
from narrador_lmu.voice_controls import VoiceControls
from narrador_lmu.voice_queue import VoiceQueue


MODEL = "es_ES-davefx-medium"
NAME = lv.PREFIX + MODEL
# Run the production child with in-memory replacements for the optional packages.
STUB = r"""
import json, pathlib, runpy, sys, time, types
sys.argv = sys.argv[1:]
log = pathlib.Path(sys.argv[1]).with_suffix(".events")
def record(event):
    with log.open("a", encoding="utf-8") as file:
        print(json.dumps(event), file=file)
class FakeVoice:
    @staticmethod
    def load(model, use_cuda):
        assert use_cuda is False
        record("load")
        return FakeVoice()
    def synthesize_wav(self, text, wav, syn_config):
        record([text, syn_config])
        if text == "slow":
            time.sleep(20)
        if text == "bad":
            raise ValueError("invalid input")
        wav.setparams((1, 2, 8000, 0, "NONE", ""))
        wav.writeframes(bytes(1600))
def play(audio, flags):
    assert audio[:4] == b"RIFF"
    record("play")
    if "broken" in log.read_text(encoding="utf-8"):
        raise RuntimeError("no sound device")
sys.modules["winsound"] = types.SimpleNamespace(PlaySound=play, SND_MEMORY=4, SND_NODEFAULT=2)
sys.modules["piper_tts"] = types.SimpleNamespace(PiperVoice=FakeVoice, SynthesisConfig=dict)
runpy.run_path(sys.argv[0], run_name="__main__")
"""


class TestPiper(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=temp.name))
        lv.interpreter().parent.mkdir(parents=True)
        lv.interpreter().touch()
        self.path = lv.piper_home() / "voices" / (MODEL + ".onnx")
        self.path.parent.mkdir()
        self.path.touch()
        self.path.with_suffix(".onnx.json").touch()
        self.log = self.path.with_suffix(".events")
        self.cancel = threading.Event()
        self.engine = lv.local_voice(NAME, 10, 65)
        self.addCleanup(self.engine.close)
        launch = self.original_launch = subprocess.Popen

        def stub(args, **kwargs):
            self.assertEqual(args[:3], [str(lv.interpreter()), "-I", "-u"])
            self.assertEqual(args[4:], [str(self.path)])
            return launch([sys.executable, "-I", "-u", "-c", STUB, *args[3:]], **kwargs)
        self.launch = self.enterContext(patch.object(subprocess, "Popen", side_effect=stub))
        self.windows = self.enterContext(patch.object(lv.WindowsVoice, "speak"))

    def events(self):
        return [json.loads(row) for row in self.log.read_text(encoding="utf-8").splitlines()]

    def test_discovery_ignores_incomplete_pairs_and_keeps_windows(self):
        (self.path.parent / "es_ES-test-low.onnx").touch()
        row = dict(name="Helena", culture="es-ES")
        with patch.object(lv.WindowsVoice, "installed_voices", return_value=[row]):
            self.assertEqual(lv.installed_voices(), [dict(name=NAME, culture="es-ES"), row])
            lv.interpreter().unlink()
            self.assertEqual(lv.installed_voices(), [row])
        self.assertIsInstance(lv.local_voice("Helena"), lv.WindowsVoice)
        self.assertIsInstance(lv.local_voice(), lv.WindowsVoice)
        self.launch.assert_not_called()

    def test_windows_failure_does_not_hide_piper(self):
        with patch.object(lv.WindowsVoice, "installed_voices", side_effect=RuntimeError):
            self.assertEqual(lv.installed_voices()[0]["name"], NAME)

    def test_preview_error_does_not_silently_change_voice(self):
        controls = VoiceControls(lv.piper_home() / "test.json")
        self.addCleanup(controls.close)
        self.assertTrue(controls.configure(voice=NAME))
        self.assertTrue(controls.preview())
        controls._worker.join(5)
        self.assertEqual(controls.snapshot()["state"], "idle")
        self.assertFalse(controls.snapshot()["error"])
        self.assertIn("play", self.events())
        self.path.unlink()
        self.assertTrue(controls.preview())
        controls._worker.join(5)
        self.assertIn("PiperUnavailable", controls.snapshot()["error"])
        self.windows.assert_not_called()

    def test_no_model_paths_from_preferences(self):
        for model in ("../escape", "es_ES-../test", "es_ES-x\\test", "es_ES-drive:bad"):
            with self.assertRaises(ValueError):
                lv.model_path(model)

    def test_warm_worker_unicode_and_metrics(self):
        text = 'María "Pérez"\n¡Última vuelta!'
        self.engine.speak(text, self.cancel)
        self.assertTrue(self.engine.metrics["cold_start"])
        self.engine.speak("dos", self.cancel)
        self.assertFalse(self.engine.metrics["cold_start"])
        self.assertEqual(self.engine.metrics["audio_ms"], 100)
        self.assertGreaterEqual(self.engine.metrics["ready_ms"], 0)
        self.launch.assert_called_once()
        opts = dict(volume=.65, length_scale=.5)
        self.assertEqual(self.events(), ["load", [text, opts], "play", ["dos", opts], "play"])

    def test_failed_synthesis_falls_back_once_in_live_mode(self):
        self.engine.speak_live("bad", self.cancel, lambda: False)
        self.windows.assert_called_once_with("bad", self.cancel)
        self.assertEqual(self.engine.metrics["engine"], "windows")
        self.assertNotIn("play", self.events())
        self.assertIsNone(self.engine.process)

    def test_never_repeat_after_playback_was_authorized(self):
        with self.assertRaises(RuntimeError):
            self.engine.speak_live("broken", self.cancel, lambda: False)
        self.windows.assert_not_called()
        self.assertIn("play", self.events())

    def test_expired_synthesis_is_discarded(self):
        self.engine.speak_live("late", self.cancel, lambda: True)
        self.assertNotIn("play", self.events())
        self.assertTrue(self.cancel.is_set())
        self.windows.assert_not_called()

    def test_priority_cancels_child_and_queue_shutdown_reaps_it(self):
        queue = VoiceQueue(self.engine)
        try:
            self.assertTrue(queue.submit("a", "slow"))
            deadline = time.monotonic() + 6
            while not self.log.exists() or "slow" not in self.log.read_text(encoding="utf-8"):
                self.assertLess(time.monotonic(), deadline)
                time.sleep(.01)
            self.assertTrue(queue.submit("b", "incident", priority=100))
            while not queue.snapshot()["counts"]["completed"]:
                self.assertLess(time.monotonic(), deadline)
                time.sleep(.01)
            state = queue.snapshot()
            self.assertEqual(state["counts"]["cancelled"], 1)
            self.assertEqual(state["last_finished"]["engine"], "piper")
            self.assertEqual(self.events().count("play"), 1)
            self.windows.assert_not_called()
        finally:
            self.assertTrue(queue.close())
        self.assertIsNone(self.engine.process)

    def test_installer_check_synthesizes_without_playback(self):
        worker = Path(lv.__file__).with_name("piper_worker.py")
        with self.original_launch([sys.executable, "-I", "-u", "-c", STUB, str(worker),
                                   str(self.path), "--check"], stdout=subprocess.PIPE) as p:
            p.communicate(timeout=5)
            self.assertEqual(p.returncode, 0)
        report = lv.piper_home().parent / "logs" / "piper_check.json"
        data = json.loads(report.read_text(encoding="utf-8"))
        self.assertTrue(data["ok"])
        self.assertEqual(len(data["samples"]), 2)
        self.assertEqual(self.events().count("play"), 0)
