"""Build the raw table, cleaned DuckDB table and analysis Parquet from UserBehavior.csv."""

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
    clean_queries = load_named_queries(ROOT / "sql" / "02_clean.sql")
    for name in ("build_clean_table", "export_parquet"):
        if name not in clean_queries:
            raise RuntimeError(f"sql/02_clean.sql must define the {name} query")

    # Build into a fresh sibling file, then replace the published DB only after success.
    # This makes reruns a clean rebuild instead of accumulating freed blocks in one DuckDB file.
    work_db = args.db.with_name(args.db.stem + ".building" + args.db.suffix)
    if work_db.exists():
        work_db.unlink()
    conn = duckdb.connect(str(work_db))
    configure(conn, args.threads, args.memory_limit)
    temp_dir = args.db.parent / "tmp"
    temp_dir.mkdir(parents=True, exist_ok=True)
    conn.execute(f"SET temp_directory='{temp_dir.as_posix()}'")
    started = time.time()
    print(f"Loading {csv_path} ({csv_path.stat().st_size:,} bytes) -> {work_db}", flush=True)
    conn.execute(queries["load_raw"], [str(csv_path)])
    rows, columns = conn.execute("SELECT count(*) FROM ub_raw").fetchone()[0], len(conn.execute("DESCRIBE ub_raw").fetchall())
    print(f"Loaded ub_raw: rows={rows:,}, columns={columns}, seconds={time.time() - started:.1f}", flush=True)
    print("Schema:", conn.execute("DESCRIBE ub_raw").fetchall(), flush=True)

    clean_started = time.time()
    print("Cleaning: full-row DISTINCT -> Asia/Shanghai window -> valid behavior types", flush=True)
    conn.execute(clean_queries["build_clean_table"])
    clean_rows = conn.execute("SELECT count(*) FROM ub").fetchone()[0]
    print(f"Built ub: rows={clean_rows:,}, seconds={time.time() - clean_started:.1f}", flush=True)
    print("Schema:", conn.execute("DESCRIBE ub").fetchall(), flush=True)

    parquet = ROOT / "data" / "clean" / "ub.parquet"
    if parquet.exists():
        parquet.unlink()
    export_started = time.time()
    conn.execute(clean_queries["export_parquet"])
    parquet_rows = conn.execute("SELECT count(*) FROM read_parquet('data/clean/ub.parquet')").fetchone()[0]
    if parquet_rows != clean_rows:
        raise RuntimeError(f"Parquet row count {parquet_rows:,} != ub row count {clean_rows:,}")
    print(
        f"Wrote {parquet} ({parquet.stat().st_size:,} bytes): rows={parquet_rows:,}, seconds={time.time() - export_started:.1f}",
        flush=True,
    )
    print(f"Done: raw={rows:,}, cleaned={clean_rows:,}, removed={rows - clean_rows:,}, total_seconds={time.time() - started:.1f}", flush=True)
    conn.close()
    os.replace(work_db, args.db)
    print(f"Published clean database: {args.db} ({args.db.stat().st_size:,} bytes)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
