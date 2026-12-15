"""What keeping instance figures on disk costs (instances/metrics_history.py): the file's size, and the processor
time and disk writes of adding the monitor's samples and writing them every METRICS_WRITE_SECONDS.

It feeds simulated samples for INSTANCES instances over DAYS days at one sample every INTERVAL seconds into a fresh
history file in a throwaway folder, with the settings' defaults (or those set in the environment), and prints:
the file size in total and per instance, and the processor time and bytes written per simulated hour, which is
what the panel spends per real hour.

    uv run python perf/metrics_history_cost.py                      # 30 instances, 7 days, every 5 seconds
    INSTANCES=1 uv run python perf/metrics_history_cost.py          # one instance alone
    DAYS=30 METRICS_HISTORY_DAYS=30 uv run python perf/metrics_history_cost.py
    FOLDER=/var/tmp uv run python perf/metrics_history_cost.py      # the folder for the file: on a real disk

The simulated time runs as fast as the machine allows; the processor and disk figures per simulated hour are what
adding and writing cost, without the waiting in between.
"""

from __future__ import annotations

import math
import os
import random
import tempfile
import time
from pathlib import Path

INSTANCES = int(os.environ.get("INSTANCES", "30"))
DAYS = float(os.environ.get("DAYS", "7"))
INTERVAL = int(os.environ.get("INTERVAL", "5"))  # METRICS_INTERVAL_SECONDS
# on a real disk for the disk figures (a tmpfs /tmp writes nothing to storage): FOLDER=/var/tmp ...
ROOT = Path(tempfile.mkdtemp(prefix="sudoo-metrics-cost-", dir=os.environ.get("FOLDER")))
os.environ.setdefault("ODOO_ROOT", str(ROOT))  # settings are read on first import

from sudoo.config import settings  # noqa: E402
from sudoo.instances.metrics_history import SERIES, HistoryFile  # noqa: E402


def written_bytes() -> int:
    """Bytes this process has caused to be written to storage (Linux /proc/self/io)."""
    for line in Path("/proc/self/io").read_text().splitlines():
        if line.startswith("write_bytes:"):
            return int(line.split()[1])
    return 0


def main() -> None:
    path = ROOT / "metrics.db"
    history = HistoryFile(path)
    names = [f"instance-{n:02d}" for n in range(INSTANCES)]
    rng = random.Random(7)
    start = 1_800_000_000
    end = start + int(DAYS * 86400)
    write_every = int(settings.metrics_write_seconds)
    cpu = wall = 0.0
    io_before = written_bytes()
    for t in range(start, end, INTERVAL):
        points = {
            name: {
                key: (None if key.startswith("response") and rng.random() < 0.3 else rng.random() * 100)
                for key in SERIES
            }
            for name in names
        }  # made outside the measured part: the monitor has these figures already
        cpu_0, wall_0 = time.process_time(), time.perf_counter()
        for name, point in points.items():
            history.add(name, t, point)
        history.maybe_flush(t)
        cpu += time.process_time() - cpu_0
        wall += time.perf_counter() - wall_0
    history.flush(end)
    history.close()
    io = written_bytes() - io_before
    size = sum(f.stat().st_size for f in ROOT.glob("metrics.db*"))
    hours = (end - start) / 3600
    print(f"instances {INSTANCES}, {DAYS:g} days, a sample every {INTERVAL} s, written every {write_every} s")
    print(
        f"settings: raw {settings.metrics_raw_hours} h, 5-minute {settings.metrics_five_minute_hours} h, "
        f"kept {settings.metrics_history_days} days"
    )
    print(f"file (with its WAL): {size / 1024:.0f} KiB in total, {size / 1024 / INSTANCES:.0f} KiB per instance")
    print(
        f"processor: {cpu:.1f} s for {hours:.0f} simulated hours = {1000 * cpu / hours:.1f} ms per hour "
        f"({100 * cpu / hours / 3600:.4f} % of one core); wall {wall:.1f} s"
    )
    print(f"disk writes: {io / 1024**2:.0f} MiB in total = {io / 1024 / hours:.0f} KiB per hour")
    print(f"writes per hour: {math.ceil(3600 / write_every)}")
    for f in ROOT.glob("metrics.db*"):
        f.unlink()
    ROOT.rmdir()


if __name__ == "__main__":
    main()
