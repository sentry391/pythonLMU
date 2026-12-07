"""Frozen GUI launcher; keep runtime files outside the PyInstaller bundle."""
import multiprocessing
import os
from pathlib import Path
import sys


def main():
    if getattr(sys, "frozen", False):
        os.chdir(Path(sys.executable).resolve().parent)
    else:
        root = Path(__file__).resolve().parents[1]
        os.chdir(root)
        sys.path.insert(0, str(root / "src"))
    Path("logs").mkdir(exist_ok=True)
    from main_imgui import main as gui_main

    if sys.argv[1:] in (["--check"], ["--check-full"]):
        from ui.imgui_dashboard import ImGuiDashboard
        from services import overlay_server_service
        from autopilot.lstm_predictor import TORCH_AVAILABLE
        web = Path(overlay_server_service.__file__).resolve().parent.parent / "overlays_web"
        for name in ("index.html", "standings.html", "focused.html", "banner.html", "app.js", "style.css"):
            if not (web / name).is_file():
                raise RuntimeError(f"Missing overlay asset: {name}")
        full = sys.argv[1:] == ["--check-full"]
        if TORCH_AVAILABLE != full:
            raise RuntimeError("Unexpected PyTorch availability for this edition")
        if full:
            check_full()
        print("Portable GUI imports and overlay assets OK")
        return
    gui_main()


def check_full():
    """Exercise the actual frozen PyTorch model and spawned adaptive worker."""
    import time
    import tempfile
    import torch
    from autopilot.lstm_predictor import LSTMModel
    from autopilot.adaptive_worker import AdaptiveWorker
    from core.metrics_dashboard import MATPLOTLIB_AVAILABLE
    from PyQt6 import QtCore

    if torch.version.cuda is not None:
        raise RuntimeError("Expected CPU-only PyTorch")
    if not MATPLOTLIB_AVAILABLE or not QtCore.QT_VERSION_STR:
        raise RuntimeError("Full edition optional libraries missing")
    torch.set_num_threads(1)
    model = LSTMModel(input_size=32, hidden_size=8, num_layers=1).cpu()
    optimizer = torch.optim.Adam(model.parameters(), lr=1e-4)
    output = model(torch.zeros((2, 30, 32)))[0]
    if tuple(output.shape) != (2, 1) or not torch.isfinite(output).all():
        raise RuntimeError("Invalid LSTM output")
    optimizer.zero_grad()
    output.square().mean().backward()
    optimizer.step()
    # Worker reports must not enter the user's real training history.
    previous = Path.cwd()
    with tempfile.TemporaryDirectory(prefix="PythonLMU-check-") as tmp:
        os.chdir(tmp)
        worker = AdaptiveWorker()
        try:
            if not worker.start():
                raise RuntimeError(f"Worker start failed: {worker.stats()}")
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                status = worker.stats()
                if status["status"] == "observing":
                    break
                if status["status"] in ("unavailable", "stopped", "overloaded"):
                    raise RuntimeError(f"Adaptive worker failed: {status}")
                time.sleep(0.25)
            else:
                raise RuntimeError("Adaptive worker did not report readiness")
        finally:
            worker.stop()
            os.chdir(previous)
    print("CPU PyTorch LSTM forward/backward, optional libraries and spawned worker OK")


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
