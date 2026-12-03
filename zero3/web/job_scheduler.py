"""Dispatch the oldest runnable task without blocking a worker behind a conversion."""

import logging
from threading import Condition, Event, Thread


class JobScheduler:
    def __init__(self, maintenance):
        self._ready = Condition()
        self._pending = []
        self._converting = False
        self._closed = Event()
        self._workers = [
            Thread(target=self._work, name=f"zero-job-{n}", daemon=True) for n in (1, 2)
        ]
        self._maintenance = Thread(
            target=self._maintain, args=(maintenance,), name="zero-job-cleanup", daemon=True
        )
        for thread in [*self._workers, self._maintenance]:
            thread.start()

    def submit(self, kind, work):
        with self._ready:
            if self._closed.is_set():
                raise RuntimeError("任务调度已关闭。")
            self._pending.append((kind, work))
            self._ready.notify_all()

    def _take(self):
        with self._ready:
            while True:
                for index, (kind, work) in enumerate(self._pending):
                    conversion = kind != "dataset"
                    if conversion and self._converting:
                        continue
                    self._pending.pop(index)
                    if conversion:
                        self._converting = True
                    return conversion, work
                if self._closed.is_set() and not self._pending:
                    return None
                self._ready.wait()

    def _work(self):
        while item := self._take():
            conversion, work = item
            try:
                work()
            except Exception:
                logging.exception("后台任务未正常结束")
            finally:
                if conversion:
                    with self._ready:
                        self._converting = False
                        self._ready.notify_all()

    def _maintain(self, maintenance):
        while not self._closed.wait(60):
            try:
                maintenance()
            except Exception:
                logging.exception("任务文件维护失败，将在下一周期重试")

    def shutdown(self):
        with self._ready:
            self._closed.set()
            self._ready.notify_all()
        for thread in [*self._workers, self._maintenance]:
            thread.join()
