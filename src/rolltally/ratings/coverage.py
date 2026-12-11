"""Cross-check rostered inspection sessions against actual blind audit arrivals."""
from collections import defaultdict

from .intake import Study
from .records import code, number, required, shelf


def load_calendar(items):
    expected = {}
    for booking in shelf(items, 'calendar bookings'):
        station = code(required(booking, 'station'), 'station')
        day = number(required(booking, 'day'), 'review day')
        need = number(required(booking, 'minimum'), 'minimum pair count', 1)
        key = (station, day)
        if key in expected and expected[key] != need:
            raise ValueError('conflicting requirements for an inspection session')
        expected[key] = need
    return expected


def calendar_check(body):
    expected = load_calendar(required(body, 'calendar'))
    study = Study.load(required(body, 'study'))
    actual = defaultdict(list)
    for row in study.roster():
        if study.current(row):
            actual[row.station, row.day].append(row.uid)
    work = []
    for station, day in sorted(expected.keys() | actual.keys()):
        key = (station, day)
        scheduled, present = expected.get(key), actual.get(key, [])
        if scheduled is None:
            state = 'unscheduled'
        elif len(present) < scheduled:
            state = 'underfilled'
        else:
            state = 'complete'
        work.append({'station': station, 'day': day, 'required': scheduled, 'observations': present, 'state': state})
    return {'sessions': work, 'ready': all(row['state'] != 'underfilled' for row in work)}
