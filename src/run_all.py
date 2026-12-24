"""Rebuild the cleaned data, all analysis tables, figures and reports from data/raw/UserBehavior.csv.

If the raw data is absent, first run the resumable downloader in src/download_data.py.
Existing local raw data is read only and never downloaded again by this runner.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
STEPS = [
    "build_db.py",
    "profile_data.py",
    "cleaning_report.py",
    "kpi_report.py",
    "funnel_report.py",
    "time_report.py",
    "retention_report.py",
    "rf_report.py",
    "category_report.py",
    "make_figures.py",
    "build_final_report.py",
]


def main() -> int:
    raw = ROOT / "data" / "raw" / "UserBehavior.csv"
    os.chdir(ROOT)
    total_started = time.time()
    print(f"Python: {sys.executable} ({sys.version.split()[0]})", flush=True)
    if not raw.exists():
        print("Raw CSV is absent: running resumable src/download_data.py first (~3.5 GB CSV; large download).", flush=True)
        subprocess.run([sys.executable, "-X", "utf8", "-u", str(ROOT / "src" / "download_data.py")], cwd=str(ROOT), check=True)
    print(f"Raw CSV: {raw} ({raw.stat().st_size:,} bytes)", flush=True)
    for index, name in enumerate(STEPS, 1):
        script = ROOT / "src" / name
        started = time.time()
        print(f"\n[{index}/{len(STEPS)}] {name}", flush=True)
        subprocess.run([sys.executable, "-X", "utf8", "-u", str(script)], cwd=str(ROOT), check=True)
        print(f"[{index}/{len(STEPS)}] {name} OK in {time.time() - started:.1f}s", flush=True)
    print(f"\nALL STEPS OK in {time.time() - total_started:.1f}s", flush=True)
    print("Outputs: data/clean/ub.duckdb, data/clean/ub.parquet, reports/*.md, reports/tables/*.csv, figures/*.png", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
