# pythonLMU

Python broadcasting system for Le Mans Ultimate with ImGui, autonomous camera and driver selection, incident detection, replays and web overlays.

## 2.1.0-beta.6 — public beta baseline (usable, in active development)

This Windows/Python 3.12 source distribution is intended for practical broadcasting use. The project maintainer reports successful use; the frozen beta.6 commit passed the Windows CI and packaging workflows. It is not a final stable release or a guarantee of reliability in every LMU/OBS setup.

- Automatic driver and camera direction, incident replays, multiclass standings and web overlays.
- Persistent user settings and optional local read-only integration with NarradorLMU 0.15 (separate distribution).
- Adaptive learning remains experimental and observational; no automatic hybrid camera control is enabled.
- Start with DEMO, retain a known working installation and back up your user profile. See [BETA_TEST.md](BETA_TEST.md) for installation, limitations and diagnostic guidance.

Validated source: [`9c94e34`](https://github.com/sentry391/pythonLMU/commit/9c94e34fb05e693ca45ce37da89228e49d0cba86). [Windows tests](https://github.com/sentry391/pythonLMU/actions/runs/47657612798) · [Windows source package](https://github.com/sentry391/pythonLMU/actions/runs/47657885000) (temporary Actions artifact).

## Windows / Python 3.12

Run `install.bat` once after cloning the repository, and again whenever the dependencies change. Python 3.12 (64-bit) must be installed. The installer creates a local `.venv` and all launchers prefer it. The Windows Python launcher or a compatible `python` on PATH can bootstrap the environment.

Then launch `start.bat` for the ImGui dashboard, `start_mock.bat` for DEMO, or `start_autonomous.bat` for autonomous mode. The normal launch scripts do not install or upgrade packages. If the GUI fails, inspect `logs/startup_imgui.log`. Run `start.bat --check` to verify imports without opening the GUI.

At startup, the ImGui dashboard displays the original [project manifesto](manifest.md). The welcome closes after 30 seconds unless you scroll or choose to keep reading; you can also continue immediately. Reopen it from Ayuda > Manifiesto del proyecto.

Manual equivalent:

```bat
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m src.main_imgui
```

## Incident detection performance

The normal ImGui launch uses the SHM incident classifier without the experimental REST native-contact monitor or its per-car evidence history. The detector and automatic replay of classified accidents remain enabled according to existing settings. To compare the experimental path, run `start.bat --native-contacts` (restart required). Keep the same narrator, autopilot, LSTM and session settings for both comparisons. Every 30 seconds the existing replay diagnostics JSONL records `telemetry_cpu_window`: process and telemetry-thread CPU percentages normalized to logical CPU count, with read and analysis contributions. No new dependency or extra sampling thread is required. Native REST-only contacts and damage promotions are unavailable in the default path.

The ImGui dashboard uses a 30 FPS render cap on bindings that support it (10 FPS when idle). The telemetry cycle, director worker intervals and nominal 2 Hz REST polling are unchanged. The on-screen overtake counter reuses the latest scoring prediction count instead of recalculating predictions. Older ImGui bindings retain idle throttling without the active render cap.

The main ImGui launch now targets a 50 ms SHM cycle (20 Hz). `start.bat --telemetry-ms 100` restores the previous nominal cadence for A/B tests; 25 and 250 ms are also available for experiments. General dashboard SHM snapshots are published at most every 250 ms except transitions; track/fuel monitors retain a 100 ms game-time cadence. The full SDK parse still runs on each fast cycle, so CPU improvement is not guaranteed. The JSONL CPU window reports effective Hz and target interval. Autonomous launchers retain their 100 ms default.

### Native incident research

SHM remains the primary detector and the only automatic accident replay source in the normal and experimental ImGui launch. The optional `start.bat --native-contacts` monitor is auxiliary evidence: it polls the accumulated list at most once per 3 seconds, establishes a baseline without importing old contacts, suppresses late historical rows, and collapses reciprocal reports of uniquely resolved pairs within 1 second. It still downloads the full list; server-side incremental filtering is not verified. The default incident view and Repeat Last use only classified SHM accidents. Optional LMU evidence is visible only with the explicit relevant-evidence checkbox and corroborated spin or physical damage. Minor, pending and unknown contacts remain diagnostic records, not replay targets.

For a low-impact one-shot local investigation while LMU is running, execute from the project directory:

```bat
python scripts\capture_native_incidents.py --snapshot
```

The timestamped JSON in logs contains the current Swagger incident routes, parameter definitions, the response from /rest/watch/getIncidentsList/0, response bytes, timing, row count and player names. If you know two actual slot IDs, add `--slots 7 8` (example only) to compare those values. This does not change the game or run a periodic loop. The original longer probe remains available without --snapshot. Share only if comfortable with the driver names in the capture.

### Live-first automatic replays (ImGui)

The replay manager now reuses the already captured SHM frame published at 250 ms intervals. It checks freshness and agreement with the REST replay clock; no new API request is made. The normal ImGui launch defers all automatic accidents during a protected sporting shot, including severe or multicars. Moderate accidents also wait while the observed grid has close traffic (2 s or less) or class position changes. Confirmed severe accidents can play once the protected shot ends, even if other cars are close elsewhere. Light events are manual-only. If activity is unavailable, the existing shot protection remains the fallback; unknown does not assert a quiet period. Editorial expiry and manual replay controls are unchanged. Autonomous and mock launchers retain the legacy policy.

### REST reduction diagnostics

Normal ImGui launch no longer starts the read-only camera observer (previously a REST GET every 3 s). Camera control and replay verification are unchanged. Use `start.bat --camera-diagnostics` to restore periodic camera diagnostic sampling. The optional native contact monitor remains off by default.

The existing LmuClient requests produce a combined `rest_request_window` JSONL record approximately every 30 s, with request counts, HTTP/transport failures, elapsed time and response bytes per normalized endpoint. This covers LmuClient calls, not external clients, direct startup probes or the optional camera observer. A `shm_rest_comparison` record every 10 s compares aligned cached SHM/REST scoring frames without making new requests; missing values are distinguished from disagreement. REST remains authoritative for the control cache while we validate the comparison data. No change to SHM cadence or replay timing.

### Narrator and hybrid review preferences

The integrated narrator starts automatically in the normal ImGui launch. The operator can disable or enable it in Overlays; the last accepted request is saved in the version-independent application settings. A busy port is reported in the narrator panel without blocking the rest of the application. DEMO does not start the narrator.

"Evaluar autorización híbrida (sin control)" now remembers the operator's selection across restarts and temporary adaptive-worker stops. It still requires a running adaptive learner and fresh session-specific evidence to evaluate eligibility. The gate never enables live actuation, and no eligibility result is persisted.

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
