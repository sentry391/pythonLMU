# pythonLMU

Python broadcasting system for Le Mans Ultimate with ImGui, autonomous camera and driver selection, incident detection, replays and web overlays.

## Windows / Python 3.12

```bat
py -3.12 -m pip install -r requirements.txt
py -3.12 -m src.main_imgui
```

Use `start_mock.bat` for demo mode and `start_autonomous.bat` for autonomous mode. See [MANUAL.md](MANUAL.md), [ARCHITECTURE.md](ARCHITECTURE.md) and [README_AUTONOMOUS.md](README_AUTONOMOUS.md).

Local training data, learned models, logs and IDE caches are not included. Restore the original `fonts/` directory locally if required for the intended typography; verify redistribution rights before publishing.
