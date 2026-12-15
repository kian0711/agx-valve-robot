"""Bounded best-effort operational events, separate from durable control receipts."""
from contextlib import closing
from pathlib import Path
import queue
import sqlite3
import threading


class Events:
    def __init__(self, path):
        self.path = Path(path).resolve()
        self.mailbox = queue.Queue(1024)
        self.dropped = 0
        self.failed = 0
        self.closed = False
        self.worker = threading.Thread(target=self._run, name="fleet-events", daemon=True)
        self.worker.start()

    def submit(self, at, kind, message):
        try:
            self.mailbox.put_nowait((at, kind, message))
        except queue.Full:
            self.dropped += 1

    def _write(self, db, item):
        with db:
            db.execute("INSERT INTO logs(at,kind,message) VALUES(?,?,?)", item)

    def _run(self):
        with closing(sqlite3.connect(self.path, timeout=.5)) as db:
            while True:
                item = self.mailbox.get()
                try:
                    if item is None:
                        return
                    try:
                        self._write(db, item)
                    except sqlite3.Error:
                        self.failed += 1
                finally:
                    self.mailbox.task_done()

    def reader(self):
        db = sqlite3.connect(self.path.as_uri()+'?mode=ro', uri=True)
        db.execute('BEGIN')
        return closing(db)

    def close(self):
        if self.closed:
            return
        self.closed = True
        if self.worker.is_alive():
            self.mailbox.put(None)
            self.worker.join()

    def health(self):
        return dict(pending=self.mailbox.qsize(), dropped=self.dropped,
                    failed=self.failed, running=self.worker.is_alive())
