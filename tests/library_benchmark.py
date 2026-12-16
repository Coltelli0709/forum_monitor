"""Use an isolated synthetic data set to measure search and grouping throughput."""

from argparse import ArgumentParser
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
import json

from backend.core.io_utils import write_json
from backend.core.jobs import Cancellation
from backend.core.models import Post, ThreadRecord
from backend.output.exporter import export_thread
from backend.research.analysis import analyze
from backend.research.query import Query, Watch
from backend.storage.library import ThreadLibrary
from backend.storage.manager import StorageManager


def benchmark(folder, threads, floors):
    storage = StorageManager(folder)
    library = ThreadLibrary(storage, "nga")
    watches = [Watch(name="样本公司" + str(i).zfill(2)) for i in range(20)]
    started = perf_counter()
    today = date.today()
    for tid in range(1, threads + 1):
        name = watches[tid % len(watches)].name
        day = (today - timedelta(days=tid % 14)).isoformat()
        posts = [
            Post(
                pid=tid * 10000 + i,
                lou=i,
                captured_at=day + "T11:22:33",
                content=name
                + (" 新品发布，期待。" if i % 2 == 0 else " 学习笔记 " + str(tid) + "-" + str(i)),
            )
            for i in range(floors)
        ]
        record = ThreadRecord("nga", "7", tid, "文档 " + str(tid), posts=posts)
        export_thread(record, storage)
        write_json(storage.ocr_thread_path("nga", tid), record.to_dict())
    seeded = perf_counter()
    hits = library.search(query="学习笔记", limit=25)
    searched = perf_counter()
    report = analyze(folder, Query(watches=watches, days=14), Cancellation())
    finished = perf_counter()
    total = sum(r["metrics"]["mentions"] for r in report["rows"])
    unique = sum(r["metrics"]["unique"] for r in report["rows"])
    assert total == threads * floors
    assert hits["total"] == threads and len(hits["threads"]) == min(25, threads)
    assert unique == threads * (1 + floors // 2) + (min(threads, 20) if floors > 2 else 0)
    print(
        json.dumps(
            dict(
                threads=threads,
                floors=total,
                targets=len(watches),
                unique=unique,
                seed_seconds=round(seeded - started, 3),
                search_seconds=round(searched - seeded, 3),
                analyze_seconds=round(finished - searched, 3),
            )
        ),
        flush=True,
    )


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("--threads", type=int, default=1000)
    parser.add_argument("--floors", type=int, default=20)
    args = parser.parse_args()
    assert args.threads >= 1 and 2 <= args.floors <= 200
    with TemporaryDirectory() as temp:
        benchmark(Path(temp).resolve(), args.threads, args.floors)
