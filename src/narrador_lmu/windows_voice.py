"""Offline Windows speech using installed System.Speech voices.

No additional Python packages. Text is passed via stdin, never interpolated
into PowerShell code. The voice worker owns the subprocess.
"""
import json
import os
import subprocess
import time
import threading
from pathlib import Path


# Shared by preview and live narration, including during mode transitions.
_AUDIO_LOCK = threading.Lock()

_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$inputJson = [Console]::In.ReadToEnd()
$request = ConvertFrom-Json -InputObject $inputJson
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    if ($request.voice) {
        $synth.SelectVoice([string]$request.voice)
    } else {
        $spanish = @($synth.GetInstalledVoices() | Where-Object {
            $_.Enabled -and $_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq 'es'
        })
        if ($spanish.Count -eq 0) { throw 'No installed Spanish System.Speech voice' }
        $synth.SelectVoice($spanish[0].VoiceInfo.Name)
    }
    $synth.Rate = [int]$request.rate
    $synth.Volume = [int]$request.volume
    if ($request.wav) {
        $stream = New-Object System.IO.MemoryStream
        try {
            $synth.SetOutputToWaveStream($stream)
            $synth.Speak([string]$request.text)
            $synth.SetOutputToNull()
            $bytes = $stream.ToArray()
            [Console]::OpenStandardOutput().Write($bytes, 0, $bytes.Length)
        } finally {
            $stream.Dispose()
        }
    } else {
        $synth.SetOutputToDefaultAudioDevice()
        $synth.Speak([string]$request.text)
    }
} finally {
    $synth.Dispose()
}
"""


_LIST_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $voices = @($synth.GetInstalledVoices() | Where-Object { $_.Enabled } | ForEach-Object {
        @{name=$_.VoiceInfo.Name; culture=$_.VoiceInfo.Culture.Name}
    })
    ConvertTo-Json -InputObject $voices -Compress
} finally {
    $synth.Dispose()
}
"""


class WindowsVoice:
    def __init__(self, voice="", rate=0, volume=80, *, obs=None):
        self.obs = obs
        self.voice = str(voice)
        self.rate = max(-10, min(10, int(rate)))
        self.volume = max(0, min(100, int(volume)))

    @staticmethod
    def executable():
        if os.name != 'nt':
            raise RuntimeError('Windows speech is only available on Windows')
        path = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32' / 'WindowsPowerShell' / 'v1.0' / 'powershell.exe'
        if not path.is_file():
            raise RuntimeError('Windows PowerShell not available')
        return str(path)

    @classmethod
    def installed_voices(cls):
        """Call from a worker, not the dashboard rendering thread."""
        result = subprocess.run(
            [cls.executable(), '-NoLogo', '-NoProfile', '-NonInteractive', '-Command', _LIST_SCRIPT],
            capture_output=True, timeout=10, check=True,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        rows = json.loads(result.stdout.decode('utf-8-sig'))
        if not isinstance(rows, list):
            raise ValueError('Unexpected Windows voice list')
        voices = []
        for row in rows:
            if isinstance(row, dict) and isinstance(row.get('name'), str) and isinstance(row.get('culture'), str):
                voices.append(dict(name=row['name'], culture=row['culture']))
        return sorted(voices, key=lambda v: (not v['culture'].lower().startswith('es'), v['name'].casefold()))

    def speak(self, text, cancel):
        while not cancel.is_set():
            if _AUDIO_LOCK.acquire(timeout=.05):
                try:
                    return self._speak_locked(text, cancel)
                finally:
                    _AUDIO_LOCK.release()

    def _speak_locked(self, text, cancel):
        if cancel.is_set():
            return
        if self.obs is not None and not self.obs.connected():
            raise RuntimeError("Activa el narrador y conecta la fuente /audio en OBS.")
        # ASCII JSON escapes preserve non-ASCII names without relying on the
        # console code page. No command shell or user-controlled script.
        payload = json.dumps(dict(text=text, voice=self.voice, wav=self.obs is not None,
                                  rate=self.rate, volume=self.volume), ensure_ascii=True).encode('ascii')
        deadline = time.monotonic() + 60
        with subprocess.Popen(
            [self.executable(), '-NoLogo', '-NoProfile', '-NonInteractive', '-Command', _SCRIPT],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE if self.obs is not None else subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        ) as process:
            try:
                if self.obs is not None:
                    # Drain the audio pipe during synthesis, even for long utterances.
                    while not cancel.is_set():
                        try:
                            wav, _ = process.communicate(payload, timeout=.1)
                            break
                        except subprocess.TimeoutExpired:
                            payload = None
                            if time.monotonic() >= deadline:
                                raise TimeoutError("Windows speech synthesis timed out")
                    if cancel.is_set():
                        return
                    if process.returncode:
                        raise RuntimeError("Windows no pudo sintetizar la voz.")
                    return self.obs.play(wav, cancel)
                process.stdin.write(payload)
                process.stdin.close()
                while process.poll() is None:
                    if cancel.wait(.05):
                        return
                    if time.monotonic() >= deadline:
                        raise TimeoutError('Speech playback timed out')
                if process.returncode:
                    raise RuntimeError('Windows speech failed; verify installed voice and audio device')
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
