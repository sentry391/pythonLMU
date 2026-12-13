# PythonLMU Windows portable — test candidates

Extract the entire ZIP into a writable folder. Keep PythonLMU.exe and _internal together. No separately installed Python should be required.

- Run check.bat to check imports and bundled overlay assets without contacting LMU.
- Run start_demo.bat to open demo mode, then close it.
- Run PythonLMU.exe for normal live operation.
- Keep the existing source installation and close it before starting this candidate; the live user profile is shared under LOCALAPPDATA/PythonLMU. Back it up first.
- Lite: conventional ImGui director, replays and web overlays; excludes PyTorch, Qt and graphical report libraries.
- Full: also bundles CPU-only PyTorch for existing LSTM and adaptive observation, Qt and graphical report libraries. No trained models or user data are shipped. No changes to the existing learning/control policy. GPU acceleration and standalone training scripts are not included.
- The standalone console mode and NarradorLMU are not included in either PythonLMU package. See edition.txt to identify the installed edition.
- Keep logs and other runtime data in the writable application folder.
- This is an unsigned test build; check the published SHA-256 and do not bypass security warnings indiscriminately.
- CI checks imports and overlay files; Full also checks LSTM inference, optimizer step and spawned adaptive worker readiness. A real Windows GUI, live LMU/OBS operation, dependency notices and redistribution rights must be reviewed before publishing. PyInstaller packaging is not source-code protection.

## Automatic runtime JSON

The GUI creates reports/performance/performance_<run-id>.json automatically, in both
Lite and Full, live and DEMO (identified separately). It checkpoints every 30 seconds
and on clean shutdown. Send the newest JSON after a test; no manual copying of
numbers is needed. The last 720 one-second samples plus run counters and main-process
CPU summary are retained. The adaptive worker's CPU is separate. LSTM timing is
reported only when a compatible model is loaded and actually called. Null means no
measurement, not zero. CPU percentages use one logical core as 100%. No driver names,
raw telemetry, checkpoint weights, hostnames or account data are stored. No automatic
upload. GPU evaluation remains separate in LMUHardwareTest; no live GPU fallback
measurements exist yet. Reports may be absent if the application directory is not writable.

The runtime JSON also records CPU model and DXGI graphics inventory (adapter index,
name, vendor, dedicated VRAM and shared memory in bytes). The inventory is collected
once on the report thread. It is not a measurement of current VRAM usage. The standalone
diagnostic uses the same adapter ordering and records the inventory in its JSON.
