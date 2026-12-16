"""One cancellable collection job per workspace."""
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock, Thread
from uuid import uuid4


class JobStopped(Exception):
    pass


class JobBusy(Exception):
    pass


class Cancellation:
    def __init__(self):
        self.event = Event()

    def check(self):
        if self.event.is_set():
            raise JobStopped()

    def wrap(self, function):
        def checked(*args, **kwargs):
            self.check()
            value = function(*args, **kwargs)
            self.check()
            return value
        return checked

    def map(self, function, items, workers):
        with ThreadPoolExecutor(max_workers=workers) as pool:
            yield from pool.map(self.wrap(function), items)


class JobSlot:
    def __init__(self):
        self.lock = Lock()
        self.cancel = Cancellation()
        self.state: dict = {"id": "", "state": "idle"}

    def status(self):
        with self.lock:
            return dict(self.state)

    def start(self, work: Callable):
        with self.lock:
            if self.state["state"] in {"running", "stopping"}:
                raise JobBusy("本模式已有采集任务")
            self.cancel = Cancellation()
            self.state = {"id": uuid4().hex, "state": "running"}
            thread = Thread(target=self._run, args=(work,), daemon=True, name="monitor-collection")
            thread.start()
            return dict(self.state)

    def stop(self):
        with self.lock:
            if self.state["state"] == "running":
                self.cancel.event.set()
                self.state["state"] = "stopping"
            return dict(self.state)

    def _run(self, work):
        try:
            result = work(self.cancel)
            outcome = {"state": "done", "result": result}
        except JobStopped:
            outcome = {"state": "stopped"}
        except Exception as exc:
            outcome = {"state": "error", "message": str(exc)}
        with self.lock:
            self.state.update(outcome)
