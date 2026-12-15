import sys
from types import ModuleType
from unittest.mock import Mock
from services.embedded_narrator_service import EmbeddedNarratorService


def test_explicitly_disabled(monkeypatch):
    monkeypatch.delenv("PYTHONLMU_EMBEDDED_NARRATOR", raising=False)
    service = EmbeddedNarratorService()
    assert service.start(lambda: {}, enabled=False) is False
    assert service.snapshot() == ("inactive", "")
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
    assert service.start(provider)
    assert not service.start(provider)
    service._worker.join(3)
    assert service.snapshot() == ("active", "")
    runtime = module.EmbeddedNarrator.return_value
    runtime.start.assert_called_once()
    service.stop()
    runtime.stop.assert_called_once()
    assert service.runtime is None


def test_ui_can_start_and_stop_without_environment_flag(monkeypatch, tmp_path):
    monkeypatch.delenv("PYTHONLMU_EMBEDDED_NARRATOR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    module = ModuleType("narrador_lmu.embedded")
    module.EmbeddedNarrator = Mock()
    monkeypatch.setitem(sys.modules, "narrador_lmu", ModuleType("narrador_lmu"))
    monkeypatch.setitem(sys.modules, "narrador_lmu.embedded", module)
    service = EmbeddedNarratorService()
    assert service.request_enabled(lambda: {}, True)
    service._worker.join(3)
    assert service.snapshot() == ("active", "")
    assert service.request_enabled(None, False)
    service._worker.join(3)
    assert service.snapshot() == ("inactive", "")
    module.EmbeddedNarrator.return_value.stop.assert_called_once()
    service.stop()


def test_start_error_is_visible(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    module = ModuleType("narrador_lmu.embedded")
    module.EmbeddedNarrator = Mock(side_effect=OSError("Port occupied"))
    monkeypatch.setitem(sys.modules, "narrador_lmu", ModuleType("narrador_lmu"))
    monkeypatch.setitem(sys.modules, "narrador_lmu.embedded", module)
    service = EmbeddedNarratorService()
    assert service.request_enabled(lambda: {}, True)
    service._worker.join(3)
    status, error = service.snapshot()
    assert status == "error" and "Port occupied" in error
    assert service.runtime is None
    assert service.request_enabled(None, False)
    assert service.snapshot() == ("inactive", "")
    service.stop()
