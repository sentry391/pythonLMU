# PythonLMU Windows portable — lightweight test candidate

Extract the entire ZIP into a writable folder. Keep PythonLMU.exe and _internal together. No separately installed Python should be required.

- Run check.bat to check imports and bundled overlay assets without contacting LMU.
- Run start_demo.bat to open demo mode, then close it.
- Run PythonLMU.exe for normal live operation.
- Keep the existing source installation and close it before starting this candidate; the live user profile is shared under LOCALAPPDATA/PythonLMU. Back it up first.
- This edition targets the conventional ImGui director, replays and web overlays. PyTorch LSTM/adaptive training, Qt and graphical report libraries are excluded. The standalone console mode and NarradorLMU are not included.
- Keep logs and other runtime data in the writable application folder.
- This is an unsigned test build; check the published SHA-256 and do not bypass security warnings indiscriminately.
- CI checks imports and overlay files only. A real Windows GUI, live LMU/OBS operation, dependency notices and redistribution rights must be reviewed before publishing. PyInstaller packaging is not source-code protection.
