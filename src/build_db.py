"""Load the raw UserBehavior CSV into DuckDB with an explicit schema."""

from __future__ import annotations

import argparse
import os
import time
from pathlib import Path

import duckdb

from sql_runner import load_named_queries


ROOT = Path(__file__).resolve().parents[1]


def configure(conn, threads: int, memory_limit: str) -> None:
    if not memory_limit.replace(".", "", 1).isdigit() and not memory_limit.lower().endswith(("gb", "gib", "mb", "mib")):
        raise ValueError("memory limit must look like 6GB or 4096MB")
    conn.execute(f"SET threads={int(threads)}")
    conn.execute(f"SET memory_limit='{memory_limit}'")
    conn.execute("SET preserve_insertion_order=false")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=ROOT / "data" / "raw" / "UserBehavior.csv")
    parser.add_argument("--db", type=Path, default=ROOT / "data" / "clean" / "ub.duckdb")
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--memory-limit", default="6GB")
    args = parser.parse_args()

    os.chdir(ROOT)
    csv_path = args.csv.resolve()
    if not csv_path.exists():
        raise FileNotFoundError(f"Raw CSV not found: {csv_path}. Run src/download_data.py first.")
    args.db.parent.mkdir(parents=True, exist_ok=True)
    queries = load_named_queries(ROOT / "sql" / "01_load_and_profile.sql")
    if "load_raw" not in queries:
        raise RuntimeError("sql/01_load_and_profile.sql must define the load_raw query")

    conn = duckdb.connect(str(args.db))
    configure(conn, args.threads, args.memory_limit)
    temp_dir = args.db.parent / "tmp"
    temp_dir.mkdir(parents=True, exist_ok=True)
    conn.execute(f"SET temp_directory='{temp_dir.as_posix()}'")
    started = time.time()
    print(f"Loading {csv_path} ({csv_path.stat().st_size:,} bytes) -> {args.db}", flush=True)
    conn.execute(queries["load_raw"], [str(csv_path)])
    rows, columns = conn.execute("SELECT count(*) FROM ub_raw").fetchone()[0], len(conn.execute("DESCRIBE ub_raw").fetchall())
    print(f"Loaded ub_raw: rows={rows:,}, columns={columns}, seconds={time.time() - started:.1f}", flush=True)
    print("Schema:", conn.execute("DESCRIBE ub_raw").fetchall(), flush=True)
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
