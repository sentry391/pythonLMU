"""Render real WAVs with Chromium, without an OBS install, sound card or TTS model."""
from concurrent.futures import ThreadPoolExecutor
import io
import math
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import threading
import time
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from narrador_lmu.narrador import ThreadingHTTPServer, Handler
from narrador_lmu.obs_audio import ObsAudio


def tone(ms):
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", ""))
        w.writeframes(b"".join(struct.pack("<h", int(2000*math.sin(2*math.pi*400*i/16000)))
                               for i in range(ms*16)))
    return out.getvalue()


def check():
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server, tempfile.TemporaryDirectory(
            ignore_cleanup_errors=True) as temp:
        server.obs_audio = source = ObsAudio()
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/audio"
        chrome = subprocess.Popen([
            os.environ.get("NARRATOR_CHROME", "google-chrome"),
            "--headless=new", "--disable-gpu", "--disable-dev-shm-usage",
            "--disable-background-networking", "--no-first-run", "--mute-audio",
            "--autoplay-policy=no-user-gesture-required", "--user-data-dir=" + temp, url])
        try:
            deadline = time.monotonic() + 12
            while not source.connected():
                assert chrome.poll() is None and time.monotonic() < deadline, "No audio receiver"
                time.sleep(.05)
            with ThreadPoolExecutor(1) as pool:
                before = time.monotonic()
                pool.submit(source.play, tone(400), threading.Event()).result(6)
                assert time.monotonic() - before > .25, "Premature acknowledgement"
                cancel = threading.Event()
                playing = pool.submit(source.play, tone(5000), cancel)
                time.sleep(.45)
                assert not playing.done()
                cancel.set()
                playing.result(2)
                pool.submit(source.play, tone(200), threading.Event()).result(4)
                print("OBS browser source: WAV playback, interruption and next clip OK", flush=True)
        finally:
            source.disconnect()
            chrome.terminate()
            try:
                chrome.wait(timeout=4)
            except subprocess.TimeoutExpired:
                chrome.kill()
                chrome.wait()
            server.shutdown()


if __name__ == "__main__":
    check()
