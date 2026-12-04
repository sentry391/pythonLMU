# pythonLMU

Python broadcasting system for Le Mans Ultimate with ImGui, autonomous camera and driver selection, incident detection, replays and web overlays.

## 2.1.0-beta.2 (experimental)

See [BETA_TEST.md](BETA_TEST.md) for the live validation checklist, diagnostics and the new shadow-only adaptive options. No automatic hybrid camera control is enabled. Keep the previous working installation intact.

## Windows / Python 3.12

Run `install.bat` once after cloning the repository, and again whenever the dependencies change. Python 3.12 (64-bit) must be installed. The installer creates a local `.venv` and all launchers prefer it. The Windows Python launcher or a compatible `python` on PATH can bootstrap the environment.

Then launch `start.bat` for the ImGui dashboard, `start_mock.bat` for DEMO, or `start_autonomous.bat` for autonomous mode. The normal launch scripts do not install or upgrade packages. If the GUI fails, inspect `logs/startup_imgui.log`. Run `start.bat --check` to verify imports without opening the GUI.

Manual equivalent:

```bat
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m src.main_imgui
```

## Lightweight installation (experimental)

For conventional broadcasting without PyTorch/LSTM inference, Qt and graphical report libraries, use a separate Python 3.12 virtual environment:

```bat
py -3.12 -m venv .venv-lite
.venv-lite\Scripts\python.exe -m pip install -r requirements-lite.txt
.venv-lite\Scripts\python.exe -m pip check
.venv-lite\Scripts\python.exe -m src.main_imgui --mock
```

Remove `--mock` to use automatic LMU detection. The lightweight profile retains scikit-learn and conventional sporting decisions but does not support PyTorch-based LSTM inference or training, legacy Qt hosts, or graphical learning reports. Install the full profile if those features are needed. The existing `install.bat` remains the full installation. You can also use `install.bat --lite` in a fresh project folder to create a lightweight `.venv` used by the regular launchers. Use the explicit `.venv-lite` executable if following the separate environment example above. The independent Windows CI job checks imports and selected offline tests without PyTorch, PyQt6, matplotlib and seaborn; actual GUI rendering and live LMU operation still require manual validation.

## Further documentation

Use `start_mock.bat` for demo mode and `start_autonomous.bat` for autonomous mode. See [MANUAL.md](MANUAL.md), [ARCHITECTURE.md](ARCHITECTURE.md) and [README_AUTONOMOUS.md](README_AUTONOMOUS.md).

Local training data, learned models, logs and IDE caches are not included. Restore the original `fonts/` directory locally if required for the intended typography; verify redistribution rights before publishing.
