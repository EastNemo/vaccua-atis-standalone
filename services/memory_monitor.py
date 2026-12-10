"""
VIBE CODED:)
Small Linux/container RAM telemetry for diagnosing memory-limit restarts.

Uses procfs and cgroups; no psutil dependency, no sensitive data in logs.
Missing metrics are reported as unavailable instead of breaking startup.
"""
from __future__ import annotations

from pathlib import Path
from threading import Event, Lock, Thread


def _read_int(path: str) -> int | None:
    try:
        raw = Path(path).read_text(encoding='ascii').strip()
        return None if raw == 'max' else int(raw)
    except (OSError, ValueError):
        return None


def memory_snapshot() -> dict[str, int | None]:
    """Return byte counts for RSS, process high water mark and cgroup usage."""
    rss = peak_rss = None
    try:
        for line in Path('/proc/self/status').read_text(encoding='ascii').splitlines():
            if line.startswith('VmRSS:'):
                rss = int(line.split()[1]) * 1024
            elif line.startswith('VmHWM:'):
                peak_rss = int(line.split()[1]) * 1024
    except (OSError, IndexError, ValueError):
        pass

    # Docker/Pterodactyl commonly use cgroups v2, older hosts use v1.
    usage = _read_int('/sys/fs/cgroup/memory.current')
    limit = _read_int('/sys/fs/cgroup/memory.max')
    if usage is None:
        usage = _read_int('/sys/fs/cgroup/memory/memory.usage_in_bytes')
    if limit is None:
        limit = _read_int('/sys/fs/cgroup/memory/memory.limit_in_bytes')
    # cgroups v1 may report an enormous pseudo-limit meaning "unlimited".
    if limit is not None and limit > (1 << 60):
        limit = None
    return {'rss_bytes': rss, 'peak_rss_bytes': peak_rss,
            'container_used_bytes': usage, 'container_limit_bytes': limit}


def format_memory_line(stage: str, snapshot: dict[str, int | None] | None = None) -> str:
    values = snapshot if snapshot is not None else memory_snapshot()
    def mb(number):
        return 'n/a' if number is None else f'{number / (1024 * 1024):.1f}MB'
    current = mb(values['container_used_bytes'])
    limit = mb(values['container_limit_bytes'])
    return (f'[MEMORY] {stage}: RSS={mb(values["rss_bytes"])} '
            f'peak_RSS={mb(values["peak_rss_bytes"])} '
            f'cgroup={current}/{limit}')


def log_memory(stage: str) -> None:
    # Console output stays visible even on hosts without INFO logging enabled.
    print(format_memory_line(stage), flush=True)


class MemoryMonitor:
    def __init__(self):
        self._stop = Event()
        self._lock = Lock()
        self._thread: Thread | None = None

    def start(self, *, interval_seconds: int = 20):
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop.clear()
            log_memory('startup')
            self._thread = Thread(
                target=self._monitor, args=(interval_seconds,),
                name='memory-monitor', daemon=True,
            )
            self._thread.start()

    def _monitor(self, interval: int):
        while not self._stop.wait(interval):
            log_memory('periodic')

    def stop(self):
        self._stop.set()


memory_monitor = MemoryMonitor()
