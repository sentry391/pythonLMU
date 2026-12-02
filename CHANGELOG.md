# Changelog

## 2.1.0-beta.1 — experimental

- Windows Python 3.12 automated tests, lightweight environment and web overlay syntax checks.
- Atomic settings writes, nested defaults, fixed-width LMU shared-memory ABI fields.
- Replay queue deduplication, stale incident rejection and confirmed return to live before resuming automation.
- Sporting scoring by class, corrected rear gaps, deterministic untrained ML fallback and protected sporting shots.
- Camera replay protection, cumulative class coverage and interruptible worker waits.
- Optional lightweight installation without PyTorch, PyQt6, matplotlib or seaborn.
- Endpoint-specific serialized overlay caches, concurrent HTTP handling and non-overlapping browser polling.
- Reuse of background REST session data in ImGui.

### Autonomous broadcast incident/replay consolidation

- Shared replay state machine for ImGui and autonomous entry points.
- Session-clock validation, pit/garage exclusion, fresh damage evidence and cross-frame accident aggregation.
- Severity-based automatic replay expiry, adaptive timing and protection of sporting shots.
- Confirmed replay preparation and live restoration; retry pending autopilot recovery.
- External replay status gate and stable camera policy with focus correction on reported mismatch.
- Event-driven JSONL diagnostics in logs, with bounded rotation per process.

### Validation limits

This is a test version, not a production release. Live LMU endurance sessions, OBS rendering, trained-model behavior and resource consumption require manual validation. The lightweight profile omits LSTM inference/training, legacy Qt hosts and graphical learning reports. No trained models, logs or third-party fonts are shipped. Source ZIP requires Python 3.12 and dependency installation; it is not a standalone executable.
