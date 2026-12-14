"""Low-overhead CPU measurement, not a wall-clock latency estimate."""
import os
import time


class TelemetryCpuWindow:
    def __init__(self, interval=30.0, wall=time.monotonic,
                 process=time.process_time, thread=time.thread_time,
                 logical_cpus=None):
        self.interval = interval
        self.wall, self.process, self.thread = wall, process, thread
        self.logical_cpus = max(1, logical_cpus or os.cpu_count() or 1)
        self._reset(wall(), process(), thread())

    def _reset(self, wall, process, thread):
        self.started, self.process_start, self.thread_start = wall, process, thread
        self.cycles = 0
        self.read_cpu = self.analyze_cpu = 0.0

    def add_cycle(self, read_cpu, analyze_cpu):
        self.cycles += 1
        self.read_cpu += max(0.0, read_cpu)
        self.analyze_cpu += max(0.0, analyze_cpu)

    def report_if_due(self):
        now = self.wall()
        elapsed = now - self.started
        if elapsed < self.interval or elapsed <= 0:
            return None
        process, thread = self.process(), self.thread()
        proc_cpu = max(0.0, process - self.process_start)
        thread_cpu = max(0.0, thread - self.thread_start)
        scale = 100.0 / (elapsed * self.logical_cpus)
        result = dict(window_seconds=round(elapsed, 3),
                      logical_cpus=self.logical_cpus, cycles=self.cycles,
                      effective_hz=round(self.cycles / elapsed, 3),
                      process_cpu_pct=round(proc_cpu * scale, 3),
                      telemetry_thread_cpu_pct=round(thread_cpu * scale, 3),
                      read_cpu_pct=round(self.read_cpu * scale, 3),
                      analysis_cpu_pct=round(self.analyze_cpu * scale, 3))
        self._reset(now, process, thread)
        return result
