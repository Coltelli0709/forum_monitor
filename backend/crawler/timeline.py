"""Bounded, cumulative samples for one monitoring run."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Sample:
    at: float
    kept: int
    pruned: int


class CrawlTimeline:
    MAX_SAMPLES = 180

    def __init__(self, started_at: float):
        self.origin = Sample(started_at, 0, 0)
        self.bucket_seconds = 1
        self.samples: list[Sample] = []

    def _bucket(self, timestamp: float) -> int:
        return int((timestamp - self.origin.at) // self.bucket_seconds)

    def _append(self, point: Sample) -> None:
        if self.samples and self._bucket(self.samples[-1].at) == self._bucket(point.at):
            self.samples[-1] = point
        else:
            self.samples.append(point)

    def record(self, at: float, kept: int, pruned: int) -> None:
        prior = self.samples[-1] if self.samples else self.origin
        self._append(Sample(max(at, prior.at), kept, pruned))
        while len(self.samples) >= self.MAX_SAMPLES:
            previous, self.samples = self.samples, []
            self.bucket_seconds *= 2
            for point in previous:
                self._append(point)

    def snapshot(self) -> dict:
        return {
            "bucket_seconds": self.bucket_seconds,
            "points": [[point.at, point.kept, point.pruned] for point in (self.origin, *self.samples)],
        }
