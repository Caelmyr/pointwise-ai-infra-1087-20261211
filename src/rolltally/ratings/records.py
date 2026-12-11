"""Canonical blind audit events and physical paper grading vocabulary."""
from dataclasses import dataclass
import hashlib
import json
import re

GRADES = (0, 1, 2)
IDENTITY = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}\Z')


def code(value, name):
    if not isinstance(value, str) or IDENTITY.fullmatch(value) is None:
        raise ValueError(f'invalid {name}')
    return value


def number(value, name, minimum=0, maximum=10**9):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f'invalid {name}')
    return value


def shelf(values, name, limit=256):
    if not isinstance(values, list) or len(values) > limit:
        raise ValueError(f'invalid {name}')
    return values


def required(body, key):
    if not isinstance(body, dict) or key not in body:
        raise ValueError(f'missing {key}')
    return body[key]


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)


def digest(value):
    return hashlib.sha256(encode(value).encode('ascii')).hexdigest()


@dataclass(frozen=True)
class Pair:
    uid: str
    station: str
    revision: str
    day: int
    reference: int | None
    predicted: int | None
    weight: int
    state: str

    @classmethod
    def parse(cls, body):
        state = required(body, 'state')
        if state not in ('blind', 'practice', 'padding'):
            raise ValueError('invalid audit state')
        reference, predicted = required(body, 'reference'), required(body, 'predicted')
        weight = number(required(body, 'weight'), 'review weight', 0, 10**7)
        if state == 'padding':
            if reference is not None or predicted is not None or weight:
                raise ValueError('padding must have no grade and zero weight')
        else:
            number(reference, 'reference grade', 0, 2)
            number(predicted, 'predicted grade', 0, 2)
            if not weight:
                raise ValueError('missing review weight')
        return cls(code(required(body, 'uid'), 'audit identity'), code(required(body, 'station'), 'station'),
                   code(required(body, 'revision'), 'revision'), number(required(body, 'day'), 'review day'),
                   reference, predicted, weight, state)

    def wire(self):
        return {'uid': self.uid, 'station': self.station, 'revision': self.revision, 'day': self.day,
                'reference': self.reference, 'predicted': self.predicted, 'weight': self.weight, 'state': self.state}
