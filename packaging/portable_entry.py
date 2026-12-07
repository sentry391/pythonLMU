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

    if sys.argv[1:] == ["--check"]:
        from ui.imgui_dashboard import ImGuiDashboard
        from services import overlay_server_service
        from autopilot.lstm_predictor import TORCH_AVAILABLE
        web = Path(overlay_server_service.__file__).resolve().parent.parent / "overlays_web"
        for name in ("index.html", "standings.html", "focused.html", "banner.html", "app.js", "style.css"):
            if not (web / name).is_file():
                raise RuntimeError(f"Missing overlay asset: {name}")
        if TORCH_AVAILABLE:
            raise RuntimeError("Unexpected PyTorch in lightweight build")
        print("Portable GUI imports and overlay assets OK")
        return
    gui_main()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
