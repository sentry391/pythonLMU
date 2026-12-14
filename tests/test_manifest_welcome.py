from pathlib import Path
from ui.manifest_welcome import ManifestWelcome, load_manifest


def test_original_manifest_is_available():
    path = Path(__file__).resolve().parents[1] / "manifest.md"
    content = load_manifest()
    assert content == path.read_text(encoding="utf-8-sig")
    assert "Las carreras fueron la excusa. La amistad fue el resultado." in content
    assert all(name in content for name in ("Ñ4D2", "Geriatric Ñ", "Kalendas", "IBER"))


def test_welcome_timer_starts_on_first_visible_frame():
    welcome = ManifestWelcome("Manifest")
    assert welcome.remaining(1000) == 30
    assert not welcome.expired(1000)
    welcome.displayed(1000)
    welcome.displayed(1010)
    assert welcome.remaining(1010) == 20
    assert not welcome.expired(1029)
    assert welcome.expired(1030)


def test_continue_reading_or_reopen_without_timeout():
    welcome = ManifestWelcome("Manifest")
    welcome.displayed(0)
    welcome.keep_reading()
    assert welcome.remaining(500) is None
    assert not welcome.expired(500)
    welcome.close()
    assert not welcome.active
    welcome.open()
    welcome.displayed(1000)
    assert welcome.active
    assert welcome.remaining(2000) is None


def test_missing_manifest_does_not_block_startup(tmp_path):
    content = load_manifest([tmp_path / "missing.md"])
    assert content == ""
    assert not ManifestWelcome(content).active
