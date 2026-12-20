"""Private JSON-lines worker, launched with the optional Piper interpreter."""
import base64
import io
import json
from pathlib import Path
import sys
import time
import wave


def reply(**data):
    print(json.dumps(data), flush=True)


def synthesize(voice, request):
    from piper_tts import SynthesisConfig
    options = {"speaker_id": request["speaker_id"]} if "speaker_id" in request else {}
    config = SynthesisConfig(**options, volume=request["volume"] / 100,
                             length_scale=2 ** (-request["rate"] / 10))
    start = time.perf_counter()
    audio = io.BytesIO()
    with wave.open(audio, "wb") as wav:
        voice.synthesize_wav(request["text"], wav, syn_config=config)
        if not wav.getnframes():
            raise ValueError("Empty synthesis")
        duration = round(wav.getnframes() * 1000 / wav.getframerate())
    return audio.getvalue(), dict(audio_ms=duration,
                                  synthesis_ms=round((time.perf_counter() - start) * 1000, 1))


def check(model):
    """Measure cold and warm synthesis offline, without opening the audio device."""
    report = dict(schema="pythonlmu.piper.check.v1", engine="cpu", model=model.stem,
                  samples=[], ok=False)
    path = model.parent.parent.parent / "logs" / "piper_check.json"
    try:
        start = time.perf_counter()
        from piper_tts import PiperVoice
        voice = PiperVoice.load(str(model), use_cuda=False)
        report["load_ms"] = round((time.perf_counter() - start) * 1000, 1)
        phrases = ("María se coloca primera en su categoría.",
                   "La diferencia entre los dos líderes se reduce a cuatro décimas.")
        for index, text in enumerate(phrases):
            request = dict(text=text, rate=0, volume=80)
            if model.stem == "es_ES-sharvard-medium":
                request["speaker_id"] = index
            _, stats = synthesize(voice, request)
            if "speaker_id" in request:
                stats["speaker_id"] = index
            report["samples"].append(stats)
        report["ok"] = True
    except Exception as exc:
        report["error"] = type(exc).__name__
        raise
    finally:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(path)


def main():
    if sys.argv[2:] == ["--check"]:
        check(Path(sys.argv[1]))
        return
    voice = None
    for line in sys.stdin:
        try:
            request = json.loads(line)
            if voice is None:
                from piper_tts import PiperVoice
                voice = PiperVoice.load(sys.argv[1], use_cuda=False)
            audio, stats = synthesize(voice, request)
            if request.get("wav"):
                reply(state="ready", wav=base64.b64encode(audio).decode("ascii"), **stats)
                continue
            reply(state="ready", **stats)
        except Exception as exc:
            reply(state="failed", error=type(exc).__name__)
            return

        # No playback until the owner confirms this story is still current.
        if sys.stdin.readline().strip() != "play":
            return
        import winsound
        winsound.PlaySound(audio, winsound.SND_MEMORY | winsound.SND_NODEFAULT)
        reply(state="done")


if __name__ == "__main__":
    main()
