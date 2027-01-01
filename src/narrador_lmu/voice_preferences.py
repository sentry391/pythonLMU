"""Voice preferences independent of the existing overlay settings."""
from dataclasses import dataclass, asdict
import json
from pathlib import Path


@dataclass(frozen=True)
class VoicePreferences:
    mode: str = 'text'
    voice: str = ''
    rate: int = 0
    volume: int = 80
    language: str = 'es'
    output: str = "local"

    @classmethod
    def from_dict(cls, raw):
        if not isinstance(raw, dict):
            return cls()
        mode = raw.get('mode')
        voice = raw.get('voice')
        rate = raw.get('rate')
        volume = raw.get('volume')
        language = raw.get('language')
        return cls(
            output="obs" if raw.get("output") == "obs" else "local",
            mode=mode if mode in ('text', 'voice', 'both') else 'text',
            voice=voice.strip()[:200] if isinstance(voice, str) else '',
            rate=max(-10, min(10, rate)) if type(rate) is int else 0,
            volume=max(0, min(100, volume)) if type(volume) is int else 80,
            language=language if language in ('es', 'en') else 'es',
        )

    @classmethod
    def load(cls, path):
        try:
            return cls.from_dict(json.loads(Path(path).read_text(encoding='utf-8')))
        except (OSError, ValueError):
            return cls()

    def save(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(asdict(self.from_dict(asdict(self))), ensure_ascii=False,
                                  indent=2), encoding='utf-8')
        tmp.replace(path)
