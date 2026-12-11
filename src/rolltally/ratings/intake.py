"""Retain the accepted audit packet's distribution across receipt files."""
from dataclasses import dataclass

from .records import Pair, code, digest, number, required, shelf


@dataclass(frozen=True)
class Study:
    revision: str
    start: int
    end: int
    files: tuple
    repeat: int

    @classmethod
    def load(cls, body):
        rev = code(required(body, 'revision'), 'audit revision')
        start = number(required(body, 'start'), 'first day')
        end = number(required(body, 'end'), 'last day', start)
        by_file, seen, names, repeat = [], {}, set(), 0
        for upload in shelf(required(body, 'packets'), 'audit packets', 96):
            key = code(required(upload, 'key'), 'file key')
            if key in names:
                raise ValueError(f'duplicate file key {key}')
            names.add(key)
            records = []
            for body_row in shelf(required(upload, 'rows'), 'audit file rows', 4096):
                pair = Pair.parse(body_row)
                if pair.uid in seen:
                    if seen[pair.uid] != pair:
                        raise ValueError(f'conflicting audit identity {pair.uid}')
                    repeat += 1
                else:
                    seen[pair.uid] = pair
                    records.append(pair)
            by_file.append((key, tuple(records)))
        return cls(rev, start, end, tuple(by_file), repeat)

    def current(self, row):
        return row.revision == self.revision and self.start <= row.day <= self.end and row.state == 'blind'

    def roster(self):
        return tuple(sorted((row for _, rows in self.files for row in rows), key=lambda row: row.uid))

    def stamp(self):
        return digest({'revision': self.revision, 'start': self.start, 'end': self.end,
                       'rows': [row.wire() for row in self.roster()]})
