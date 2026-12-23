"""Shared plumbing for background threads."""
from __future__ import annotations

import logging
import threading

log = logging.getLogger(__name__)

LONGEST_WAIT = 24 * 3600.0


class PeriodicWorker:
    """Calls step() in a loop. step() returns how many seconds to wait.

    An exception in step() is logged and retried. The thread never dies.
    """

    name = "worker"
    error_wait = 15.0

    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name=self.name, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def step(self) -> float:
        raise NotImplementedError

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                wait = min(max(self.step(), 0.05), LONGEST_WAIT)
            except Exception:
                log.exception("worker_step_failed", extra={"worker": self.name})
                wait = self.error_wait
            self._stop.wait(wait)
