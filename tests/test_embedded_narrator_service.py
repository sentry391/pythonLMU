import sys
from types import ModuleType
from unittest.mock import Mock
from services.embedded_narrator_service import EmbeddedNarratorService


def test_disabled_by_default(monkeypatch):
    monkeypatch.delenv("PYTHONLMU_EMBEDDED_NARRATOR", raising=False)
    service = EmbeddedNarratorService()
    service.start(lambda: {})
    assert service.runtime is None
    service.stop()


def test_optional_runtime_lifecycle(monkeypatch, tmp_path):
    monkeypatch.setenv("PYTHONLMU_EMBEDDED_NARRATOR", "1")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    module = ModuleType("narrador_lmu.embedded")
    module.EmbeddedNarrator = Mock()
    monkeypatch.setitem(sys.modules, "narrador_lmu", ModuleType("narrador_lmu"))
    monkeypatch.setitem(sys.modules, "narrador_lmu.embedded", module)
    service = EmbeddedNarratorService()
    provider = lambda: {}
    service.start(provider)
    service.start(provider)
    runtime = module.EmbeddedNarrator.return_value
    runtime.start.assert_called_once()
    service.stop()
    runtime.stop.assert_called_once()
    assert service.runtime is None
