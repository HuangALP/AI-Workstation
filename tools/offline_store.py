"""Bounded transaction log for the synthetic update exercise only."""
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
import sqlite3

import health
import rules


SCHEMA = "CREATE TABLE marks (seq INTEGER PRIMARY KEY, body BLOB NOT NULL, checksum TEXT NOT NULL)"
MAX_ROWS = 64


@dataclass(frozen=True)
class Store:
    path: Path
    binding: str

    def _connect(self, create=False):
        path = health._path(self.path)
        # SQLite may replay a hot rollback journal. Never follow a linked sidecar.
        for suffix in ("-journal", "-wal", "-shm"):
            sidecar = health._path(path.with_name(path.name + suffix))
            if sidecar.exists() and (create or suffix != "-journal" or sidecar.stat().st_size > 1048576):
                raise ValueError("unexpected sidecar")
        if create:
            path.touch(exist_ok=False)
        elif not 0 < path.stat().st_size <= 1048576:
            raise ValueError("missing or oversized store")
        # mode=rw never creates a missing authority during recovery.
        return sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=1, isolation_level=None)

    def _append(self, db, index, previous, body):
        if index > MAX_ROWS or not 0 < len(body) <= 2048:
            raise ValueError("record limit")
        checksum = rules.digest(previous.encode("ascii") + body)
        db.execute("INSERT INTO marks VALUES (?, ?, ?)", (index, body, checksum))

    def create(self, initial):
        with closing(self._connect(create=True)) as db:
            db.execute("PRAGMA journal_mode=DELETE")
            db.execute("PRAGMA synchronous=FULL")
            with db:
                db.execute("BEGIN IMMEDIATE")
                db.execute(SCHEMA)
                self._append(db, 1, self.binding, initial)

    def transact(self, validate, append=None, before_commit=None):
        with closing(self._connect()) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA synchronous=FULL")
            with db:
                db.execute("BEGIN" if append is None else "BEGIN IMMEDIATE")
                if (db.execute("PRAGMA journal_mode").fetchone() != ("delete",)
                        or db.execute("SELECT sql FROM sqlite_schema").fetchall() != [(SCHEMA,)]
                        or db.execute("PRAGMA quick_check(1)").fetchone() != ("ok",)):
                    raise ValueError("invalid store")
                records = []
                previous = self.binding
                for seq, body, checksum in db.execute("SELECT seq,body,checksum FROM marks ORDER BY seq"):
                    if (seq != len(records) + 1 or seq > MAX_ROWS or not isinstance(body, bytes)
                            or not 0 < len(body) <= 2048
                            or rules.digest(previous.encode("ascii") + body) != checksum):
                        raise ValueError("invalid record")
                    previous = checksum
                    records.append(body)
                validate(records)
                if append is not None:
                    self._append(db, len(records) + 1, previous, append)
                    if before_commit:
                        before_commit()
