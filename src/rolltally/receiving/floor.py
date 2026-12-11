"""Inspect the physical stage of every roll without submitting another settlement."""
from collections import defaultdict

from ..ratings import code, required, shelf
from .dock import bill, inspection


def roll_status(arrival, checks, statements):
    inspected = {row['roll']: row for row in checks}
    released = defaultdict(list)
    for slip in statements:
        for row in slip['rolls']:
            released[row['roll']].append(slip['slip'])
    bays = []
    for key, units in sorted(arrival['rolls'].items()):
        seen = inspected.get(key)
        claims = released[key]
        state = 'released' if claims else 'ready' if seen else 'awaiting-check'
        bays.append({'roll': key, 'units': units, 'state': state, 'slips': sorted(claims),
                     'grade': seen['grade'] if seen else None, 'check': seen['independent'] if seen else None})
    return {'order': arrival['order'], 'revision': arrival['revision'], 'rolls': bays,
            'released_units': sum(row['units'] for row in bays if row['state'] == 'released'),
            'waiting_units': sum(row['units'] for row in bays if row['state'] != 'released')}


def compare_arrivals(body):
    earlier = bill(required(body, 'earlier'))
    later = bill(required(body, 'later'))
    old, new = earlier['rolls'], later['rolls']
    revised = [{'roll': key, 'old_units': old[key], 'new_units': new[key]} for key in sorted(old.keys() & new.keys())
               if old[key] != new[key]]
    return {'new_rolls': sorted(new.keys() - old.keys()), 'missing_rolls': sorted(old.keys() - new.keys()),
            'reweighed': revised, 'same_rate_card': earlier['revision'] == later['revision']}


def bench_docket(body):
    arrival = bill(required(body, 'arrival'))
    gathered = {}
    resources = {}
    for raw in shelf(required(body, 'checks'), 'bench slips'):
        slip = inspection(raw)
        if slip['order'] != arrival['order'] or slip['revision'] != arrival['revision']:
            raise ValueError('bench slip does not identify this docket')
        key = slip['roll']
        if key not in arrival['rolls']:
            raise ValueError('bench slip names an absent roll')
        if resources.setdefault(slip['independent'], key) != key:
            raise ValueError('bench reference belongs to multiple rolls')
        if gathered.setdefault(key, slip) != slip:
            raise ValueError('multiple inspection results for a roll')
    return {'order': arrival['order'], 'ready': sorted(gathered),
            'missing': sorted(arrival['rolls'].keys() - gathered.keys()),
            'reviewed_units': sum(arrival['rolls'][key] for key in gathered)}


def crate_queue(body):
    orders = shelf(required(body, 'orders'), 'arrivals')
    canonical = {}
    for raw in orders:
        draft = bill(raw)
        identity = draft['order']
        if canonical.setdefault(identity, draft) != draft:
            raise ValueError('bill of arrival was resent with different contents')
    requested = [code(value, 'requested order') for value in shelf(required(body, 'docket'), 'order docket')]
    return {'found': [canonical[value] for value in requested if value in canonical],
            'unmatched': [value for value in requested if value not in canonical]}


def crane_check(order, floor, body):
    """Reconcile observed outbound crane picks with released rolls and their weights."""
    released = {slot['roll']: slot['units'] for slot in floor['rolls'] if slot['state'] == 'released'}
    picks = {}
    for row in shelf(required(body, 'picks'), 'observed crane picks', limit=1024):
        note = code(required(row, 'transfer'), 'crane transfer identity')
        grab = code(required(row, 'roll'), 'roll identity')
        mass = required(row, 'units')
        if type(mass) is not int or not 0 < mass <= 10**6:
            raise ValueError('invalid crane pick units')
        if picks.setdefault(note, (grab, mass)) != (grab, mass):
            raise ValueError('conflicting crane transfer evidence')
    seen = defaultdict(int)
    for roll, units in picks.values():
        seen[roll] += units
    matched = []
    problems = []
    for roll in sorted(seen.keys() | released.keys()):
        observed, expected = seen[roll], released.get(roll)
        if expected == observed:
            matched.append(roll)
            continue
        if expected is None:
            state = 'unreleased' if roll in order['rolls'] else 'not-in-order'
        elif observed == 0:
            state = 'not-picked'
        else:
            state = 'wrong-units'
        problems.append({'roll': roll, 'reason': state, 'expected': expected, 'observed': observed})
    return {'order': order['order'], 'matched': matched, 'problems': problems}
