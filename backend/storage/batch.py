"""Local read-only scans. Keep filesystem I/O bounded, ordered and cancellable."""

from concurrent.futures import ThreadPoolExecutor
from itertools import islice
from threading import BoundedSemaphore


_READS = BoundedSemaphore(8)


def ordered_reads(items, load, token=None):
    def read(item):
        if token:
            token.check()
        with _READS:
            return load(item)

    source = iter(items)
    with ThreadPoolExecutor(max_workers=6, thread_name_prefix="library-read") as pool:
        while batch := list(islice(source, 48)):
            if token:
                token.check()
            if len(batch) < 4:
                yield from map(read, batch)
            else:
                yield from pool.map(read, batch)
