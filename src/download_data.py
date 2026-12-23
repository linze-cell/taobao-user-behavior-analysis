"""Download the public Kaggle mirror archive and extract UserBehavior.csv.

Only Python's standard library is required. Downloads are split into byte
ranges, run concurrently, and can be resumed after interruption. The raw
archive and CSV stay under data/raw/ and are ignored by Git.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import http.client
import os
import shutil
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path


DATASET_URL = "https://www.kaggle.com/api/v1/datasets/download/marwa80/userbehavior"
USER_AGENT = "Mozilla/5.0 (taobao-portfolio reproducible download)"
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ARCHIVE = ROOT / "data" / "raw" / "UserBehavior.csv.zip"
DEFAULT_CSV = ROOT / "data" / "raw" / "UserBehavior.csv"


def probe_size(url: str) -> int:
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Range": "bytes=0-0"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        content_range = response.headers.get("Content-Range", "")
        if response.status != 206 or "/" not in content_range:
            raise RuntimeError(f"Expected a ranged response, got HTTP {response.status}: {content_range}")
        return int(content_range.rsplit("/", 1)[1])


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def download_parts(url: str, archive: Path, workers: int, chunk_bytes: int) -> None:
    total = probe_size(url)
    archive.parent.mkdir(parents=True, exist_ok=True)
    parts_dir = archive.parent / (archive.name + ".parts")
    parts_dir.mkdir(exist_ok=True)
    print(f"archive_bytes={total:,}; workers={workers}; parts={parts_dir}", flush=True)

    ranges = []
    for index in range(workers):
        start = total * index // workers
        end = total * (index + 1) // workers - 1
        ranges.append((index, start, end))
    progress = {"done": 0}
    lock = threading.Lock()
    initial = 0
    for index, start, end in ranges:
        size = end - start + 1
        path = parts_dir / f"{index:03d}.part"
        if path.exists() and path.stat().st_size > size:
            path.unlink()
        initial += min(path.stat().st_size if path.exists() else 0, size)
    progress["done"] = initial

    def worker(index: int, start: int, end: int) -> None:
        path = parts_dir / f"{index:03d}.part"
        expected = end - start + 1
        failures = 0
        while True:
            existing = path.stat().st_size if path.exists() else 0
            if existing >= expected:
                return
            offset = start + existing
            request_end = min(end, offset + chunk_bytes - 1)
            request = urllib.request.Request(
                url,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "application/zip, application/octet-stream, */*",
                    "Range": f"bytes={offset}-{request_end}",
                },
            )
            try:
                with urllib.request.urlopen(request, timeout=40) as response:
                    content_range = response.headers.get("Content-Range", "")
                    wanted_prefix = f"bytes {offset}-"
                    if response.status != 206 or not content_range.startswith(wanted_prefix):
                        raise RuntimeError(
                            f"Unexpected range response for part {index}: "
                            f"HTTP {response.status}, {content_range!r}"
                        )
                    got = 0
                    with path.open("ab") as handle:
                        while True:
                            block = response.read(65536)
                            if not block:
                                break
                            handle.write(block)
                            handle.flush()
                            got += len(block)
                            with lock:
                                progress["done"] += len(block)
                if got == 0:
                    raise RuntimeError(f"Empty response for part {index}")
                failures = 0
            except (
                urllib.error.URLError,
                http.client.HTTPException,
                TimeoutError,
                ConnectionError,
                OSError,
                RuntimeError,
            ) as exc:
                failures += 1
                if failures > 30:
                    raise RuntimeError(f"Part {index} failed after {failures} attempts: {type(exc).__name__}") from exc
                time.sleep(min(2 * failures, 20))

    last = time.time()
    started = last
    last_done = progress["done"]
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(worker, index, start, end) for index, start, end in ranges]
        while True:
            pending = [future for future in futures if not future.done()]
            if not pending:
                break
            concurrent.futures.wait(futures, timeout=15)
            now = time.time()
            if now - last >= 15 or not pending:
                done = progress["done"]
                speed = (done - last_done) / (now - last) / 1024
                elapsed = now - started
                average = (done - initial) / elapsed / 1024 if elapsed > 0 else 0
                print(
                    f"{done / 2**20:8.1f}/{total / 2**20:.1f} MiB "
                    f"({done / total:6.2%}) recent={speed:.0f} KiB/s average={average:.0f} KiB/s",
                    flush=True,
                )
                last, last_done = now, done
        for future in futures:
            future.result()

    for index, start, end in ranges:
        size = (parts_dir / f"{index:03d}.part").stat().st_size
        if size != end - start + 1:
            raise RuntimeError(f"Part {index} size mismatch: {size} != {end - start + 1}")

    assembling = archive.with_name(archive.name + ".assembling")
    with assembling.open("wb") as output:
        for index in range(workers):
            with (parts_dir / f"{index:03d}.part").open("rb") as handle:
                shutil.copyfileobj(handle, output, length=1024 * 1024)
        output.flush()
        os.fsync(output.fileno())
    if assembling.stat().st_size != total:
        raise RuntimeError("Assembled archive size mismatch")
    os.replace(assembling, archive)
    print(
        f"ARCHIVE_OK bytes={archive.stat().st_size} sha256={sha256_file(archive)} elapsed={time.time() - started:.0f}s",
        flush=True,
    )


def extract_csv(archive: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as bundle:
        files = [info for info in bundle.infolist() if not info.is_dir()]
        print(
            "archive_members=" + repr([(info.filename, info.file_size, info.compress_size) for info in files]),
            flush=True,
        )
        members = [info for info in files if Path(info.filename).name.lower() == "userbehavior.csv"]
        if len(members) != 1:
            raise RuntimeError("Expected exactly one UserBehavior.csv in archive")
        member = members[0]
        if target.exists() and target.stat().st_size == member.file_size:
            print(f"CSV_EXISTS bytes={target.stat().st_size}", flush=True)
            return
        partial = target.with_name(target.name + ".extracting")
        digest = hashlib.sha256()
        written = 0
        with bundle.open(member) as source, partial.open("wb") as output:
            while True:
                block = source.read(1024 * 1024)
                if not block:
                    break
                output.write(block)
                digest.update(block)
                written += len(block)
        if written != member.file_size:
            raise RuntimeError("Extracted CSV size mismatch")
        os.replace(partial, target)
        print(
            f"CSV_OK bytes={written} sha256={digest.hexdigest()} target={target}",
            flush=True,
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--output", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--workers", type=int, default=32)
    parser.add_argument("--chunk-mib", type=int, default=4)
    parser.add_argument("--skip-download", action="store_true")
    args = parser.parse_args()

    if args.skip_download:
        if not args.archive.exists():
            raise FileNotFoundError(args.archive)
        print(f"USING_ARCHIVE bytes={args.archive.stat().st_size} sha256={sha256_file(args.archive)}", flush=True)
    else:
        download_parts(DATASET_URL, args.archive, args.workers, args.chunk_mib * 1024 * 1024)
    extract_csv(args.archive, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
