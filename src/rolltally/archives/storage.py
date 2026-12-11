"""Order and proof store shared by all operations on the receiving desk."""
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3

from ..ratings import encode


class Missing(ValueError):
    """Object is absent from the station's ledger."""


class Clash(ValueError):
    """Existing immutable object conflicts with a retry."""


class Ledger:
    def __init__(self, filename):
        self.filename = Path(filename)

    @contextmanager
    def open(self, modify=False):
        self.filename.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.filename, timeout=2)
        try:
            db.execute('CREATE TABLE IF NOT EXISTS entry(bucket TEXT, scope TEXT, name TEXT, body TEXT NOT NULL,'
                       ' PRIMARY KEY(bucket,scope,name)) WITHOUT ROWID')
            db.execute('BEGIN IMMEDIATE' if modify else 'BEGIN')
            with db:
                yield Journal(db)
        finally:
            db.close()


class Journal:
    def __init__(self, conn):
        self.conn = conn

    def find(self, bucket, scope, name):
        value = self.conn.execute('SELECT body FROM entry WHERE bucket=? AND scope=? AND name=?',
                                  (bucket, scope, name)).fetchone()
        return json.loads(value[0]) if value is not None else None

    def read(self, bucket, scope, name):
        value = self.find(bucket, scope, name)
        if value is None:
            raise Missing(f'{bucket} {name} is not on the ledger')
        return value

    def put(self, bucket, scope, name, value):
        previous = self.find(bucket, scope, name)
        if previous is None:
            self.conn.execute('INSERT INTO entry VALUES(?,?,?,?)', (bucket, scope, name, encode(value)))
        elif previous != value:
            raise Clash(f'{bucket} {name} already exists with different data')
        return value

    def entries(self, bucket, scope):
        ordered = self.conn.execute('SELECT body FROM entry WHERE bucket=? AND scope=? ORDER BY name', (bucket, scope))
        return [json.loads(value[0]) for value in ordered]

    def page(self, bucket, scope, after, limit):
        cursor = self.conn.execute('SELECT body FROM entry WHERE bucket=? AND scope=? AND name>? ORDER BY name LIMIT ?',
                                   (bucket, scope, after, limit))
        return [json.loads(record[0]) for record in cursor]

    def count_buckets(self):
        return self.conn.execute('SELECT bucket, COUNT(*) FROM entry GROUP BY bucket ORDER BY bucket').fetchall()

    def integrity(self):
        return [check[0] for check in self.conn.execute('PRAGMA quick_check')]
